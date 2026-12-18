from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from sessions import LocalSessions, _InspectorBanner, _PlainOutput


class ScriptedProcess:
    """A fake direct child only; no listener is opened in unit tests."""
    def __init__(self, stdout=(), stderr=()):
        self.stdout = BlockStream(stdout)
        self.stderr = BlockStream(stderr)
        self.stdin = io.BytesIO()
        self.status = None
        import threading
        self.done = threading.Event()

    def poll(self):
        return self.status

    def wait(self):
        self.done.wait(4)
        return self.status

    def terminate(self):
        self.status = 0
        self.done.set()


class BlockStream(io.BytesIO):
    def __init__(self, chunks):
        super().__init__()
        self.chunks = iter(chunks)

    def read(self, size=-1):
        return next(self.chunks, b"")


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.python = Path(sys.executable)

    def until(self, manager, key, callback):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            data = manager.poll(key)
            if callback(data):
                return data
            time.sleep(.015)
        self.fail(f"terminal did not reach requested state: {manager.poll(key)}")

    def manager(self, **kwargs):
        kwargs.setdefault("spawn_conpty", lambda *_: None)
        app = LocalSessions(resolve_executable=lambda name: self.python, **kwargs)
        self.addCleanup(app.close_all)
        return app

    def test_fixed_profiles_explicit_launch_and_allowlisted_environment(self):
        proc = ScriptedProcess()
        calls = []
        def spawn(argv, **kwargs):
            calls.append((argv, kwargs))
            return proc
        app = self.manager(spawn=spawn)
        with patch("sessions._WindowsJob", return_value=None), patch.dict(os.environ, {
            "PYTHONSTARTUP": "not-loaded.py", "NODE_OPTIONS": "--require not-loaded.js",
            "GENERIC_SERVICE_TOKEN": "synthetic-key",
        }):
            self.assertEqual(len(app.profiles()), 4)
            self.assertFalse(calls)
            with self.assertRaises(ValueError):
                app.start("python --unexpected", self.workspace)
            with self.assertRaises(ValueError):
                app.start("python", str(self.workspace))
            self.assertFalse(calls)
            terminal = app.start("python", self.workspace)
        args, kw = calls[0]
        self.assertEqual(args,[str(self.python),"-I","-X","utf8","-u","-i"])
        self.assertEqual(kw["cwd"],str(self.workspace.resolve()))
        self.assertEqual((kw["shell"],kw["stdin"],kw["stdout"],kw["stderr"]),
                         (False,subprocess.PIPE,subprocess.PIPE,subprocess.PIPE))
        self.assertTrue(set(("PYTHONSTARTUP","NODE_OPTIONS","GENERIC_SERVICE_TOKEN")).isdisjoint(kw["env"]))
        self.assertEqual(terminal["kind"], "terminal")
        self.assertFalse(terminal["id"].isdigit())
        with self.assertRaises(ValueError):
            app.input("not-a-handle", "example")
        with self.assertRaises(ValueError):
            app.poll(terminal["id"], True)
        for value in ("line1\nline2","line\0","x"*4097,False,"🛰" * 1025):
            with self.assertRaises(ValueError):
                app.input(terminal["id"],value)

    def test_real_python_round_trip_workdir_and_stop(self):
        app = self.manager()
        key = app.start("python", self.workspace)["id"]
        command = "print('fixture ' + 'Olá ' + str(9 * 6)); print(__import__('pathlib').Path.cwd().name)"
        self.assertEqual(app.input(key, command)["written"], len(command.encode())+1)
        # The Windows banner can occupy a full page before command output.
        # Exercise pagination even if this interpreter coalesces its writes.
        deadline = time.monotonic() + 5
        cursor, output = 0, ""
        with patch("sessions.POLL_CHUNKS", 2):
            while True:
                response = app.poll(key, cursor)
                cursor = response["next_cursor"]
                output += "".join(row["text"] for row in response["chunks"] if row["stream"] == "stdout")
                if "fixture Olá 54" in output and self.workspace.name in output:
                    break
                if time.monotonic() >= deadline or not (response["running"] or response["has_more"]):
                    break
                if not response["has_more"]:
                    time.sleep(.015)
        self.assertIn("fixture Olá 54", output)
        self.assertIn(self.workspace.name, output)
        self.assertFalse(response["ports"])
        self.assertEqual(app.stop(key), {"stopped": True})
        ended = self.until(app, key, lambda page: not page["running"])
        self.assertIsInstance(ended["exit_code"],int)
        with self.assertRaises(ValueError):
            app.input(key,"print('not run')")
        app.close_all()
        with self.assertRaises(RuntimeError):
            app.start("python",self.workspace)

    def test_rolling_log_cursor_and_fixed_limits(self):
        fake = ScriptedProcess(stdout=[str(i).encode()+b"\n" for i in range(12)])
        app = self.manager(spawn=lambda *args,**kw: fake)
        with patch("sessions._WindowsJob", return_value=None), patch("sessions.MAX_CHUNKS", 5), patch("sessions.POLL_CHUNKS", 2):
            key = app.start("python", self.workspace)["id"]
            fake.terminate()
            a = self.until(app,key,lambda page: not page["running"])
            self.assertTrue(a["dropped"] and a["has_more"])
            b = app.poll(key,a["next_cursor"])
            c = app.poll(key,b["next_cursor"])
            self.assertFalse(b["dropped"])
            self.assertTrue(b["has_more"])
            self.assertFalse(c["has_more"])
            self.assertEqual("".join(r["text"] for p in (a,b,c) for r in p["chunks"]), "7\n8\n9\n10\n11\n")

    def test_debug_scoped_args_port_only_no_terminal_input(self):
        file = self.workspace / "chosen script.mjs"
        file.write_text("console.log('fixture')",encoding="utf-8")
        forbidden = self.workspace / "other.txt"
        forbidden.touch()
        launch = []
        announce=(b"Debugger listening on ws://127.0.0.1:58342/"
                  b"12345678-1234-1234-1234-123456789abc\n")
        fake = ScriptedProcess((b"fixture\n",),(announce[:34],announce[34:]))
        def spawn(argv,**options):
            launch.append((argv,options))
            return fake
        app = self.manager(spawn=spawn)
        with patch("sessions._WindowsJob", return_value=None):
            with self.assertRaises(ValueError):
                app.start_debug(forbidden)
            self.assertFalse(launch)
            descriptor = app.start_debug(file)
        key = descriptor["id"]
        self.assertEqual(descriptor["kind"],"debug")
        self.assertEqual(launch[0][0],
                         [str(self.python),"--inspect-brk=127.0.0.1:0","--",str(self.workspace.resolve()/file.name)])
        self.assertEqual(launch[0][1]["stdin"],subprocess.DEVNULL)
        with self.assertRaises(ValueError):
            app.input(key, "fixture")
        res = self.until(app,key,lambda page: bool(page["ports"]))
        self.assertEqual(res["ports"],[{"host":"127.0.0.1","port":58342,"kind":"node-inspector"}])
        self.assertNotIn("12345678", "".join(r["text"] for r in res["chunks"]))
        self.assertEqual(app.inspector_endpoint(key), announce.decode().strip().removeprefix("Debugger listening on "))
        app.stop(key)
        self.assertFalse(self.until(app,key,lambda page:not page["running"])["ports"])
        self.assertIsNone(app.inspector_endpoint(key))

    def test_conpty_transport_resize_input_interrupt_and_close(self):
        class FakeConPty(ScriptedProcess):
            failure = RuntimeError
            size = (96, 28)
            def __init__(self):
                super().__init__()
                self.terminal = ["\x1b[31mfixture\x1b[0m\r\n"]
                self.inputs = []
            def resize(self, cols, rows):
                self.size = cols, rows
            def read(self):
                return self.terminal.pop() if self.terminal else ""
            def write(self, data):
                self.inputs.append(data)
        fake = FakeConPty()
        app = self.manager(spawn_conpty=lambda *_: fake)
        with patch("sessions._WindowsJob", return_value=None):
            descriptor = app.start("powershell",self.workspace)
        key = descriptor["id"]
        self.assertEqual(descriptor["transport"], "conpty")
        self.assertEqual(app.resize(key,111,29),{"resized":True})
        self.assertEqual(fake.size,(111,29))
        with self.assertRaises(ValueError):
            app.resize(key,True,29)
        self.assertEqual(app.input(key,"Olá")["written"],5)
        self.assertEqual(app.interrupt(key),{"interrupted":True})
        data = self.until(app,key,lambda page: len(fake.inputs) == 2 and page["chunks"])
        self.assertEqual(fake.inputs,[b"Ol\xc3\xa1\r", b"\x03"])
        self.assertEqual(data["chunks"][0]["text"],"fixture\r\n")
        app.stop(key)
        self.until(app,key,lambda page:not page["running"])

    def test_inspector_tracks_natural_termination_across_chunks(self):
        detector = _InspectorBanner()
        self.assertEqual(detector.feed(
            "Debugger listening on ws://127.0.0.1:4444/12345678-1234-1234-1234-123456789abc\n"),
            "Node Inspector local em 127.0.0.1:4444\n")
        detector.feed("Debugger attached.\r\nWaiting for the debug")
        self.assertFalse(detector.ending)
        detector.feed("ger to disconnect...\r\n")
        self.assertTrue(detector.ending)

    def test_ansi_and_ignoring_late_or_nonloopback_port_lines(self):
        output = _PlainOutput()
        self.assertEqual(output.feed("a\x1b[3"),"a")
        self.assertEqual(output.feed("1mB\x1b]52;"),"B")
        self.assertEqual(output.feed("untrusted clipboard\aC\x00\n"),"C\n")
        inspector = _InspectorBanner()
        inspector.feed("Debugger listening on ws://0.0.0.0:4444/12345678-1234-1234-1234-123456789abc\n")
        inspector.feed("Debugger listening on ws://127.0.0.1:4444/12345678-1234-1234-1234-123456789abc\n")
        self.assertIsNone(inspector.port)


if __name__ == "__main__":
    unittest.main()
