"""Only a verified app's own Job outlives a launcher; related processes remain stoppable."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from compiled_run import _start_suspended_windows
from executable_run import _OwnedExecutable, inspect_executable
from game_sequence import GameSequence
from msbuild_game import GameConfiguration, VerifiedGame
from sessions import LocalSessions, _WindowsJob
from test_executable_run import make_pe


class FakePrivateJob:
    def __init__(self):
        self.active = 1
        self.queried = threading.Event()
        self.was_closed = threading.Event()

    def active_processes(self):
        self.queried.set()
        return self.active

    def close(self):
        self.active = 0
        self.was_closed.set()


class LauncherTreeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.exe = self.root / "launcher.exe"
        make_pe(self.exe)
        self.approved = inspect_executable(self.exe, self.root)
        self.job = FakePrivateJob()
        self.other = FakePrivateJob()

    def reader(self):
        descriptor, writer = os.pipe()
        os.close(writer)
        reader = os.fdopen(descriptor, "rb", buffering=0)
        self.addCleanup(reader.close)
        return reader

    def until(self, message, predicate):
        deadline = monotonic() + 4
        while monotonic() < deadline:
            if predicate():
                return
            sleep(.015)
        self.fail(message)

    def test_direct_launcher_stays_in_own_run_slot_until_exact_stop(self):
        child = Mock()
        child.wait.return_value = 0  # The launcher itself has already exited.
        manager = LocalSessions()
        self.addCleanup(manager.close_all)
        process = _OwnedExecutable(child, self.job, self.reader(), self.reader())
        with patch("executable_run.start_verified_executable", return_value=process):
            session = manager.start_existing_executable(self.approved, still_granted=lambda: True)
        self.assertTrue(self.job.queried.wait(2))
        child.close.assert_called_once()
        self.assertIsNone(process.child, "release the ended primary handle before reading accounting")
        self.assertTrue(manager.poll(session["id"])["running"])
        self.assertFalse(self.job.was_closed.is_set())
        self.assertTrue(manager.stop(session["id"])["stopped"])
        self.until("terminal must stop after its own job closes", lambda: not manager.poll(session["id"])["running"])
        self.assertEqual(manager.poll(session["id"])["exit_code"], 130)
        self.assertTrue(self.job.was_closed.is_set())
        self.assertFalse(self.other.was_closed.is_set())
        child.terminate.assert_not_called()

    def test_project_final_image_waits_for_child_but_natural_exit_closes_job(self):
        child = Mock()
        child.wait.return_value = 0
        seq = GameSequence(project=self.exe, workspace=self.root, selection=GameConfiguration("Debug", "x64"),
            engine=self.exe, scratch=self.root, private_root=self.root, source_is_current=lambda:True,
            approved_existing=None, record_launch=lambda _:None, cleanup=lambda:None,
            env={}, creationflags=0, spawn=Mock(), job_factory=Mock())
        for pipe in (seq.stdout, seq.stderr, seq._output, seq._errors):
            self.addCleanup(pipe.close)
        seq.plan = SimpleNamespace(workspace=self.root, selection=GameConfiguration("Debug", "x64"))
        seq.native = True  # Exercise the Windows-owned route with injected Win32 factory.
        game = VerifiedGame(self.exe, self.approved.artifact, False)
        finished = []

        def suspended(argv, cwd, env, flags, out, err, factory, before_resume):
            self.assertEqual(argv, (str(self.exe),))
            before_resume(child)
            return child, self.job

        def invoke():
            try:
                finished.append(seq._stage((str(self.exe),), self.root, launch_image=game))
            except Exception as error:
                finished.append(error)

        with (patch("game_sequence._start_suspended_windows", side_effect=suspended),
              patch("game_sequence._process_image", return_value=self.exe)):
            runner = threading.Thread(target=invoke, daemon=True)
            runner.start()
            try:
                self.assertTrue(self.job.queried.wait(2), finished)
                self.assertTrue(runner.is_alive())
                child.close.assert_called_once()
                self.assertIsNone(seq.child)
                self.assertFalse(self.job.was_closed.is_set())
                self.job.active = 0
                runner.join(2)
                self.assertEqual(finished, [0])
                self.assertTrue(self.job.was_closed.is_set())
                self.assertFalse(self.other.was_closed.is_set())
            finally:
                seq.terminate()
                runner.join(2)

    @unittest.skipUnless(os.name == "nt", "Actual suspended Windows launcher/Job fixture")
    def test_real_windows_tree_survives_parent_exit_then_exits_naturally_or_on_stop(self):
        for controlled_stop in (False, True):
            with self.subTest(stop=controlled_stop):
                started, end = self.root / ("started-" + str(controlled_stop)), self.root / ("end-" + str(controlled_stop))
                child_code = (
                    "from pathlib import Path; import time\n"
                    f"Path({str(started)!r}).touch()\n"
                    "deadline=time.monotonic()+10\n"
                    f"while not Path({str(end)!r}).exists() and time.monotonic()<deadline: time.sleep(.03)\n"
                )
                parent_code = "import subprocess,sys; subprocess.Popen([sys.executable,'-I','-c'," + repr(child_code) + "])"
                out_fd, out_wr = os.pipe()
                err_fd, err_wr = os.pipe()
                with (os.fdopen(out_fd, "rb", buffering=0) as stdout,
                      os.fdopen(err_fd, "rb", buffering=0) as stderr,
                      os.fdopen(out_wr, "wb", buffering=0) as output,
                      os.fdopen(err_wr, "wb", buffering=0) as errors):
                    parent, job = _start_suspended_windows((sys.executable, "-I", "-c", parent_code),
                        self.root, dict(os.environ), subprocess.CREATE_NO_WINDOW, output, errors, _WindowsJob)
                    process = _OwnedExecutable(parent, job, stdout, stderr)
                    worker = threading.Thread(target=process.wait, daemon=True)
                    worker.start()
                    try:
                        self.until("exact Windows Job retains its running descendant after parent exit",
                                   lambda: started.exists() and process.child is None)
                        self.assertIsNone(process.poll())
                        self.assertGreater(job.active_processes(), 0)
                        if controlled_stop:
                            process.terminate()
                        else:
                            end.touch()
                        worker.join(4)
                        self.assertFalse(worker.is_alive())
                        self.assertEqual(process.poll(), 130 if controlled_stop else 0)
                    finally:
                        process.terminate()
                        worker.join(2)
