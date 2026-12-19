"""A compiled editor run is one stoppable session with shared output."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from compiled_run import spawn_build, spawn_sequence


class Child:
    def __init__(self, returncode=0):
        self.returncode = returncode
        self.done = threading.Event()
        if returncode is not None:
            self.done.set()

    def wait(self):
        if not self.done.wait(3):
            raise AssertionError("The sequence failed to stop a pending stage")
        return self.returncode

    def terminate(self):
        if self.returncode is None:
            self.returncode = 9
            self.done.set()


class Job:
    def __init__(self, child):
        self.child = child
        self.closed = 0

    def close(self):
        self.closed += 1
        self.child.terminate()


class CompiledRunTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.workspace = Path(workspace.name)
        self.source = self.workspace / "spaces & % ! name.cpp"
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.cleanup = scratch.cleanup
        self.artifact = self.scratch / "entry.exe"
        self.compiler = str(self.workspace / "trusted compiler.exe")
        self.args = [self.compiler, "-o", str(self.artifact), str(self.source)]
        self.calls, self.jobs = [], []

    def job(self, child):
        item = Job(child)
        self.jobs.append(item)
        return item

    def sequence(self, behavior, *, build=None, run=None, compiler_encoding=None):
        def spy(argv, **options):
            self.calls.append((argv, options))
            return behavior(len(self.calls), options)
        proc = spawn_sequence(build or self.args, run or [str(self.artifact)],
                              artifact=self.artifact, cwd=self.workspace, build_cwd=self.scratch,
                              env={"TEST": "fixture"}, creationflags=0, spawn=spy,
                              job_factory=self.job, cleanup=self.cleanup, compiler_encoding=compiler_encoding)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stderr.close)
        return proc

    def test_success_reads_two_stages_without_shell_and_cleanup(self):
        def behavior(stage, options):
            options["stdout"].write(f"output {stage}\n".encode())
            options["stderr"].write(f"error stream {stage}\n".encode())
            if stage == 1:
                self.artifact.write_bytes(b"compiled fixture")
            return Child(stage - 1)
        proc = self.sequence(behavior)
        self.assertIsNone(proc.poll())
        self.assertEqual(proc.wait(), 1)
        self.assertEqual(proc.poll(), 1)
        self.assertEqual(proc.wait(), 1)
        self.assertEqual(proc.stdout.read(), b"output 1\noutput 2\n")
        self.assertEqual(proc.stderr.read(), b"error stream 1\nerror stream 2\n")
        self.assertEqual([args for args, _ in self.calls], [self.args, [str(self.artifact)]])
        for _, options in self.calls:
            self.assertEqual(options["env"], {"TEST": "fixture"})
            self.assertFalse(options["shell"])
            self.assertEqual(options["stdin"], subprocess.DEVNULL)
        self.assertEqual([options["cwd"] for _, options in self.calls], [str(self.scratch), str(self.workspace)])
        self.assertEqual([job.closed for job in self.jobs], [1, 1])
        self.assertFalse(self.scratch.exists())

    def test_compile_failure_prevents_run_even_if_compiler_left_an_artifact(self):
        def behavior(stage, options):
            self.artifact.write_bytes(b"do not run")
            options["stderr"].write(b"compiler diagnostic\n")
            return Child(22)
        proc = self.sequence(behavior)
        self.assertEqual(proc.wait(), 22)
        self.assertEqual(proc.stderr.read(), b"compiler diagnostic\n")
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.scratch.exists())

    def test_oem_only_for_compiler_leaves_runtime_utf8_in_same_session(self):
        warning = b"warning probe \x82.cpp(3): warning C4101: fixture\n"
        compiler_stderr = "erro é separado\n"
        program_stdout, program_stderr = "program 雪\n", "runtime π\n"
        def behavior(stage, options):
            if stage == 1:
                options["stdout"].write(warning)  # cl.exe on this Windows emits é as OEM 0x82.
                options["stderr"].write(compiler_stderr.encode("cp437"))
                self.artifact.touch()
            else:
                options["stdout"].write(program_stdout.encode())
                options["stderr"].write(program_stderr.encode())
            return Child()
        proc = self.sequence(behavior, compiler_encoding="cp437")
        self.assertEqual(proc.wait(), 0)
        self.assertEqual(proc.stdout.read().decode(),
                         "warning probe é.cpp(3): warning C4101: fixture\n" + program_stdout)
        self.assertEqual(proc.stderr.read().decode(), compiler_stderr + program_stderr)

    def test_build_only_transcodes_multibyte_chunk_boundaries_and_keeps_status_utf8(self):
        def spawn(_argv, **options):
            options["stdout"].write("試験.cpp".encode("cp932"))
            self.artifact.touch()
            return Child()
        proc = spawn_build(self.args, artifact=self.artifact, cwd=self.scratch, env={}, creationflags=0,
                           spawn=spawn, job_factory=self.job, success="Compilação pronta: 雪",
                           compiler_encoding="cp932")
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stderr.close)
        self.assertEqual(proc.wait(), 0)
        self.assertEqual(b"".join(iter(lambda: proc.stdout.read(1), b"")).decode(),
                         "試験.cpp\nCompilação pronta: 雪\n")
        self.assertEqual(proc.stderr.read(), b"")

    def test_missing_output_fails_closed(self):
        proc = self.sequence(lambda *_: Child())
        self.assertEqual(proc.wait(), 1)
        self.assertIn(b"entry.exe", proc.stderr.read())
        self.assertEqual(len(self.calls), 1)

    def test_reject_link_artifact(self):
        self.source.touch()
        try:
            self.artifact.symlink_to(self.source)
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.artifact.unlink()
        def behavior(*_):
            self.artifact.symlink_to(self.source)
            return Child()
        proc = self.sequence(behavior)
        self.assertEqual(proc.wait(), 1)
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.source.exists())

    def test_stop_compiler_does_not_start_runtime(self):
        proc = self.sequence(lambda *_: Child(None), compiler_encoding="cp437")
        proc.terminate()
        proc.terminate()
        self.assertEqual(proc.wait(), 9)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual([job.closed for job in self.jobs], [1])
        self.assertEqual(proc.stdout.read(), b"")
        self.assertEqual(proc.stderr.read(), b"")
        self.assertFalse(self.scratch.exists())

    def test_stop_during_runtime_closes_only_its_job_once(self):
        running = threading.Event()
        def behavior(stage, _):
            if stage == 1:
                self.artifact.touch()
                return Child()
            running.set()
            return Child(None)
        proc = self.sequence(behavior)
        statuses = []
        reaper = threading.Thread(target=lambda: statuses.append(proc.wait()), daemon=True)
        reaper.start()
        self.assertTrue(running.wait(2))
        proc.terminate()
        reaper.join(3)
        self.assertEqual(statuses, [9])
        self.assertEqual([job.closed for job in self.jobs], [1, 1])
        self.assertFalse(self.scratch.exists())

    @unittest.skipUnless(os.name == "nt", "Windows process Job fixture")
    def test_windows_job_assigned_before_compiler_can_emit(self):
        from sessions import _WindowsJob
        # Use the system running this test, not a third-party installed compiler.
        # A denied job must never allow even the first instruction to write output.
        ready = self.workspace / "compiler-ran"
        args = [sys.executable, "-I", "-c", "import pathlib,sys;pathlib.Path(sys.argv[1]).touch()", str(ready)]
        denied = []
        def deny_job(child):
            denied.append(child)
            raise OSError("fixture")
        with self.assertRaises(OSError):
            spawn_sequence(args, [str(self.artifact)], artifact=self.artifact,
                           cwd=self.workspace, env=os.environ.copy(), creationflags=0,
                           spawn=subprocess.Popen, job_factory=deny_job)
        self.assertEqual(len(denied), 1)
        self.assertFalse(ready.exists())
        proc = spawn_sequence(args, [str(self.artifact)], artifact=self.artifact,
                              cwd=self.workspace, env=os.environ.copy(), creationflags=0,
                              spawn=subprocess.Popen, job_factory=_WindowsJob, cleanup=self.cleanup)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stderr.close)
        self.assertEqual(proc.wait(), 1)  # No artifact created, so never launch it.
        self.assertTrue(ready.exists())
        self.assertIn(b"entry.exe", proc.stderr.read())

    @unittest.skipUnless(os.name == "nt", "Windows process Job fixture")
    def test_windows_stop_reaches_compiler_descendant(self):
        import _winapi
        import ctypes
        from ctypes import wintypes
        from sessions import _WindowsJob

        alive = self.workspace / "child-pid"
        script = ("import pathlib,subprocess,sys;"
                  "child=subprocess.Popen([sys.executable,'-I','-c','import time;time.sleep(35)']);"
                  "pathlib.Path(sys.argv[1]).write_text(str(child.pid));child.wait()")
        args = [sys.executable, "-I", "-c", script, str(alive)]
        proc = spawn_sequence(args, [str(self.artifact)], artifact=self.artifact,
                              cwd=self.workspace, env=os.environ.copy(), creationflags=0,
                              spawn=subprocess.Popen, job_factory=_WindowsJob, cleanup=self.cleanup)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stderr.close)
        deadline = time.monotonic() + 6
        handle = None
        try:
            pid = ""
            while time.monotonic() < deadline:
                if alive.exists():
                    pid = alive.read_text()
                    if pid:
                        break
                time.sleep(.025)
            self.assertTrue(pid)
            # Observe only the known synthetic child; the Job owns cancellation.
            query = ctypes.WinDLL("kernel32", use_last_error=True).OpenProcess
            query.argtypes, query.restype = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE
            handle = query(0x00100000, False, int(pid))
            self.assertTrue(handle)
            self.assertEqual(_winapi.WaitForSingleObject(handle, 0), _winapi.WAIT_TIMEOUT)
            proc.terminate()
            self.assertNotEqual(proc.wait(), 0)
            self.assertEqual(_winapi.WaitForSingleObject(handle, 3000), _winapi.WAIT_OBJECT_0)
        finally:
            proc.terminate()
            proc.wait()
            if handle:
                _winapi.CloseHandle(handle)

    @unittest.skipUnless(os.name != "nt" and shutil.which("g++"), "local C++ toolchain fixture")
    def test_real_cpp_compiler_with_spaces_and_metacharacters_in_path(self):
        self.source.write_text('#include <iostream>\nint main(){std::cout<<"compiled-fixture-37\\n";}\n',
                               encoding="utf-8")
        proc = spawn_sequence([shutil.which("g++"), "-o", str(self.artifact), str(self.source)],
                              [str(self.artifact)], artifact=self.artifact, cwd=self.workspace,
                              build_cwd=self.scratch, env=os.environ.copy(), creationflags=0,
                              spawn=subprocess.Popen, cleanup=self.cleanup)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stderr.close)
        status = proc.wait()
        errors = proc.stderr.read()
        self.assertEqual(status, 0, errors)
        self.assertEqual(proc.stdout.read(), b"compiled-fixture-37\n")
        self.assertFalse(self.scratch.exists())
