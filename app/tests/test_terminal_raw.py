"""Real PTY contract, with deterministic fixtures for platforms without ConPTY."""
from __future__ import annotations

from collections import deque
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from sessions import LocalSessions, _Session
from test_sessions import ScriptedProcess


class _Pty(ScriptedProcess):
    failure = RuntimeError

    def __init__(self, *output):
        super().__init__()
        self.output = deque(output)
        self.writes = []
        self.size = (96, 28)

    def read(self):
        return self.output.popleft() if self.output else ""

    def write(self, data):
        self.writes.append(data)

    def resize(self, cols, rows):
        self.size = (cols, rows)


class RawTerminalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.cwd = Path(temporary.name).resolve()

    def until(self, app, target, check):
        end = time.monotonic() + 5
        current = None
        while time.monotonic() < end:
            current = app.poll(target)
            if check(current):
                return current
            time.sleep(.02)
        self.fail(f"PTY timed out: {current}")

    def test_raw_and_plain_payloads_preserve_cursor_without_unneeded_duplicate(self):
        output = ["Olá\r\n", "\x1b[", "31mVermelho\r\n", "\x1b[0m"]
        fake = _Pty(*output)
        app = LocalSessions(resolve_executable=lambda _: Path(sys.executable),
                            spawn_conpty=lambda *_: fake)
        self.addCleanup(app.close_all)
        with patch("sessions._WindowsJob", return_value=None):
            launch = app.start("cmd", self.cwd)
        self.assertEqual(launch["transport"], "conpty")
        self.assertTrue(launch["interactive"])
        rows = self.until(app, launch["id"], lambda page: len(page["chunks"]) == len(output))["chunks"]
        self.assertEqual([x.get("raw", x["text"]) for x in rows], output)
        self.assertEqual("".join(x["text"] for x in rows), "Olá\r\nVermelho\r\n")
        self.assertNotIn("raw", rows[0])
        page = app.poll(launch["id"], rows[1]["seq"])
        self.assertEqual([x["seq"] for x in page["chunks"]], [3, 4])
        self.assertEqual(page["next_cursor"], 4)
        self.assertFalse(app.poll(launch["id"], 4)["chunks"])

    def test_raw_input_and_resize_are_real_pty_events_only(self):
        fake = _Pty()
        app = LocalSessions(resolve_executable=lambda _: Path(sys.executable),
                            spawn_conpty=lambda *_: fake)
        self.addCleanup(app.close_all)
        with patch("sessions._WindowsJob", return_value=None):
            session = app.start("powershell", self.cwd)
            pdb = app._start("python-debug", self.cwd, exe=Path(sys.executable),
                             flags=("--fixture",), label="pdb")
        id = session["id"]
        for event in ("\x1b[D", "ação 🎯", "\x7f", "\r", "\x03"):
            with self.subTest(event=event):
                self.assertEqual(app.terminal_write(id,event), {"written": len(event.encode("utf-8"))})
        self.until(app, id, lambda _: len(fake.writes) == 5)
        self.assertEqual(fake.writes, [x.encode("utf-8") for x in ("\x1b[D", "ação 🎯", "\x7f", "\r", "\x03")])
        self.assertEqual(app.resize(id, 120, 35), {"resized": True})
        self.assertEqual(fake.size, (120, 35))
        self.assertFalse(pdb["interactive"], "debugger input stays on the original command bridge")
        with self.assertRaises(ValueError):
            app.terminal_write(pdb["id"],"should not enqueue")
        with self.assertRaises(ValueError):
            app.terminal_write("not a session id", "denied")
        app.stop(id)
        with self.assertRaises(ValueError):
            app.terminal_write(id,"after stop")

    def test_validation_and_bounded_back_pressure_never_enqueue_unaccepted_data(self):
        fake = _Pty()
        sess = _Session(fake, None, "node", "terminal", self.cwd, "terminal", "utf-8", True)
        for invalid in (None, False, "", "\x00", "a"*4097, "🌱"*1025, "\ud800"):
            with self.subTest(value=repr(invalid)[:30]), self.assertRaises(ValueError):
                sess.terminal_write(invalid)
        self.assertTrue(sess.pending.empty())
        self.assertEqual(sess.terminal_write("🌱"*1024), {"written": 4096})
        self.assertEqual(len(sess.pending.get_nowait()), 4096)
        for i in range(16):
            self.assertEqual(sess.terminal_write(str(i)), {"written": len(str(i))})
        with self.assertRaises(RuntimeError):
            sess.terminal_write("overflow")
        self.assertEqual([sess.pending.get_nowait() for _ in range(16)], [str(i).encode() for i in range(16)])

    def test_only_manual_conpty_gets_terminal_environment(self):
        pty_calls, pipe_calls = [], []
        def no_pty(argv, cwd, env):
            pty_calls.append(tuple([argv,cwd,env]))
            return None
        def piped(argv, **kwargs):
            pipe_calls.append((argv,kwargs))
            return ScriptedProcess()
        app = LocalSessions(resolve_executable=lambda _: Path(sys.executable), spawn=piped, spawn_conpty=no_pty)
        self.addCleanup(app.close_all)
        with patch("sessions._WindowsJob", return_value=None), patch.dict(os.environ, {
                "NODE_OPTIONS": "must not inherit", "PYTHONSTARTUP": "must not inherit"}):
            manual = app.start("node", self.cwd)
            app._start("python-debug", self.cwd, exe=Path(sys.executable), flags=("--fixture",), label="pdb")
            build = app._start("node", self.cwd, kind="run", exe=Path(sys.executable), flags=("--fixture",))
        self.assertEqual(len(pty_calls), 2)
        self.assertEqual(pty_calls[0][2]["TERM"], "xterm-256color")
        self.assertEqual(pty_calls[0][2]["COLORTERM"], "truecolor")
        self.assertFalse({"NO_COLOR","FORCE_COLOR","NODE_NO_READLINE","NODE_OPTIONS","PYTHONSTARTUP"}
                         .intersection(pty_calls[0][2]))
        self.assertEqual(pty_calls[0][2]["NODE_REPL_HISTORY"], "")
        self.assertEqual(pty_calls[1][2]["TERM"], "dumb")
        self.assertTrue(all(call[1]["env"]["TERM"] == "dumb" for call in pipe_calls))
        self.assertFalse(manual["interactive"])
        self.assertFalse(build["interactive"])
        for session in (manual,build):
            with self.assertRaises(ValueError):
                app.terminal_write(session["id"],"should not enqueue")

    def test_stop_conpty_job_does_not_signal_process_twice(self):
        child = Mock()
        # Windows can advertise the PTY as live until job termination drains.
        child.poll.return_value = None
        child.terminate.side_effect = OSError("TerminateProcess reports Win32 access denied")
        job = Mock()
        session = _Session(child, job, "cmd", "terminal", self.cwd, "terminal", "utf-8", True)
        self.assertEqual(session.stop(), {"stopped": True})
        self.assertTrue(session.stop_event.is_set())
        job.close.assert_called_once_with()
        child.terminate.assert_not_called()

    def test_stop_conpty_without_job_uses_provider_handle_and_keeps_errors(self):
        child = Mock()
        child.poll.return_value = None
        session = _Session(child, None, "cmd", "terminal", self.cwd, "terminal", "utf-8", True)
        self.assertEqual(session.stop(), {"stopped": True})
        child.terminate.assert_called_once_with()

        child.terminate.side_effect = OSError("provider could not terminate")
        with self.assertRaisesRegex(OSError, "provider could not terminate"):
            session.stop()
        self.assertEqual(child.terminate.call_count, 2)

    @unittest.skipUnless(os.name == "nt", "Real Windows ConPTY required")
    def test_native_cmd_uses_raw_enter_and_supports_resize(self):
        app = LocalSessions()
        self.addCleanup(app.close_all)
        session = app.start("cmd", self.cwd)
        if not session["interactive"]:
            self.skipTest("This Windows environment has no active ConPTY transport")
        id = session["id"]
        self.assertEqual(app.terminal_write(id,"set /a 31415+9"), {"written": 14})
        before = "".join(block["text"] for block in app.poll(id)["chunks"])
        self.assertNotIn("31424",before)
        self.assertEqual(app.terminal_write(id,"\r"), {"written": 1})
        self.until(app,id,lambda p: "31424" in "".join(x["text"] for x in p["chunks"]))
        self.assertEqual(app.resize(id,132,40), {"resized": True})
        app.stop(id)
        self.until(app,id,lambda p: not p["running"])


if __name__ == "__main__":
    unittest.main()
