"""Real stdlib debugger interaction, without a GUI, network listener or mock Pdb."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from python_debugger import debug_arguments


class PythonDebuggerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.home = root / "isolated-home"
        self.workspace = root / "code & spaces (100%)"
        self.home.mkdir()
        self.workspace.mkdir()
        self.script = self.workspace / "amostra & código.py"

    @contextmanager
    def debug(self):
        env = {
            **os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home),
            "PYTHONPATH": str(self.workspace),
        }
        argv = [sys.executable, *debug_arguments(self.script)]
        with subprocess.Popen(argv, cwd=self.workspace, env=env, shell=False,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, bufsize=0) as proc:
            output = Queue()
            tail = bytearray()

            def drain():
                while chunk := proc.stdout.read(4096):
                    output.put(chunk)
                output.put(None)

            reader = threading.Thread(target=drain, daemon=True)
            reader.start()

            def until(token):
                deadline = time.monotonic() + 7
                while token not in tail:
                    try:
                        more = output.get(timeout=max(0, deadline - time.monotonic()))
                    except Empty:
                        self.fail(f"Did not see {token!r}; output was {bytes(tail)!r}")
                    if more is None:
                        self.fail(f"Exited before {token!r}; output was {bytes(tail)!r}")
                    tail.extend(more)
                match = tail.index(token) + len(token)
                result = tail[:match]
                del tail[:match]
                return result.decode("utf-8").replace("\r\n", "\n")

            def send(command):
                proc.stdin.write(command.encode("utf-8") + b"\n")
                proc.stdin.flush()

            try:
                yield proc, until, send
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=7)
                reader.join(timeout=2)

    def test_real_pause_next_inspect_breakpoint_and_continue(self):
        source = (
            b"# coding: latin-1\nvalue = 40\nvalue += 2\n"
            b'print("fixture-debug:", value, "\xe9", flush=True)\n'
        )
        self.script.write_bytes(source)
        # With Pdb CLI defaults these files would continue before a first prompt.
        (self.home / ".pdbrc").write_text("continue\n", encoding="utf-8")
        (self.workspace / ".pdbrc").write_text("continue\n", encoding="utf-8")
        # The local file must not replace the installed debugger at interpreter startup.
        (self.workspace / "pdb.py").write_text("raise RuntimeError('shadowed debugger')\n", encoding="utf-8")
        with self.debug() as (proc, until, send):
            first = until(b"(Pdb) ")
            self.assertIn(self.script.name + "(2)", first)
            self.assertIsNone(proc.poll())
            send("next")
            self.assertIn(self.script.name + "(3)", until(b"(Pdb) "))
            send("p value")
            self.assertIn("40\n", until(b"(Pdb) "))
            send("break 4")
            self.assertIn("Breakpoint 1", until(b"(Pdb) "))
            send("continue")
            self.assertIn(self.script.name + "(4)", until(b"(Pdb) "))
            send("p value")
            self.assertIn("42\n", until(b"(Pdb) "))
            send("continue")
            until("fixture-debug: 42 é".encode())
            self.assertEqual(proc.wait(timeout=7), 0)
        self.assertEqual(self.script.read_bytes(), source)
        self.assertFalse((self.workspace / "__pycache__").exists())

    def test_debugged_script_has_normal_main_and_sibling_imports_without_cache(self):
        (self.workspace / "fixture_local.py").write_text("ANSWER = 13\n", encoding="utf-8")
        self.script.write_text(
            "import sys, __main__, fixture_local\n"
            "assert __main__.__file__ == __file__ == sys.argv[0]\n"
            "print('fixture-main:', fixture_local.ANSWER)\n",
            encoding="utf-8",
        )
        with self.debug() as (proc, until, send):
            until(b"(Pdb) ")
            send("c")
            until(b"fixture-main: 13")
            self.assertEqual(proc.wait(timeout=7), 0)
        self.assertFalse((self.workspace / "__pycache__").exists())

    def test_quit_before_first_line_does_not_run_it(self):
        marker = self.workspace / "ran-marker.txt"
        self.script.write_text(
            "from pathlib import Path; Path('ran-marker.txt').write_text('executed')\n",
            encoding="utf-8",
        )
        with self.debug() as (proc, until, send):
            until(b"(Pdb) ")
            send("quit")
            proc.wait(timeout=7)
        self.assertFalse(marker.exists())

    def test_path_stays_one_native_argument(self):
        args = debug_arguments(self.script)
        self.assertEqual(args[:6], ("-I", "-B", "-X", "utf8", "-u", "-c"))
        self.assertEqual(args[-1], str(self.script))
        self.assertNotIn(self.script.name, args[-2])
        for unsafe in [Path("relative.py"), self.workspace / "file.js", str(self.script)]:
            with self.assertRaises(ValueError):
                debug_arguments(unsafe)
