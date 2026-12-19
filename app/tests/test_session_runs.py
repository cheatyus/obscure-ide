from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
import subprocess
import tempfile
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from sessions import LocalSessions, MAX_TASK_MANIFEST, _command_for_batch
from test_sessions import ScriptedProcess


class RunTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.workspace = root / "workspace"
        self.workspace.mkdir()
        self.bin = root / "installed"
        self.bin.mkdir()
        self.calls = []

        def fake_spawn(argv, **options):
            self.calls.append((argv, options))
            return ScriptedProcess()

        self.manager = LocalSessions(resolve_executable=lambda profile: self.bin / (profile + ".exe"),
                                     spawn=fake_spawn, spawn_conpty=lambda *_: self.fail("not a terminal"))
        self.addCleanup(self.manager.close_all)
        jobs = patch("sessions._WindowsJob", return_value=None)
        jobs.start()
        self.addCleanup(jobs.stop)

    def file(self, name):
        path = self.workspace / name
        path.write_text("case fixture, not executed", encoding="utf-8")
        return path

    def test_run_file_profile_exact_argv_and_scope(self):
        for profile, name, expected in (
            ("node", "app with spaces.mjs", ("--",)),
            ("node", "entry.cjs", ("--",)),
            ("python", "main.py", ("-E", "-s", "-X", "utf8", "-u")),
            ("powershell", "main.ps1", ("-NoLogo", "-NoProfile", "-NonInteractive", "-File")),
        ):
            with self.subTest(name=name):
                path = self.file(name)
                session = self.manager.start_file(profile, path)
                argv, props = self.calls[-1]
                self.assertEqual(argv, [str(self.bin / (profile + ".exe")), *expected,
                                        str(self.workspace.resolve() / name)])
                self.assertEqual((props["shell"], props["stdin"], props["cwd"]),
                                 (False, subprocess.DEVNULL, str(self.workspace.resolve())))
                self.assertEqual((session["kind"], session["profile"], session["label"]),
                                 ("run", profile, name))
                with self.assertRaises(ValueError):
                    self.manager.input(session["id"], "no standard input")
                self.manager.stop(session["id"])
        count = len(self.calls)
        for name, profile in (("README.md", "cmd"), ("shared.html", "node"), ("main.py", "node")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.manager.start_file(profile, self.file(name))
        with self.assertRaises(ValueError):
            self.manager.start_file("python", self.workspace / "missing.py")
        self.assertEqual(len(self.calls), count)

    def test_auto_profile_and_explicit_working_directory(self):
        cwd = self.workspace / "project subdirectory"
        cwd.mkdir()
        reply = self.manager.start_file(None, self.file("entry.JS"), cwd)
        self.assertEqual(reply["profile"], "node")
        self.assertEqual(self.calls[0][1]["cwd"], str(cwd.resolve()))
        self.assertEqual(self.manager.file_profile(self.workspace / "batch.CMD"), "cmd")
        with self.assertRaises(ValueError):
            self.manager.start_file("node", self.workspace / "entry.JS", "../untrusted")

    def test_cmd_strict_path_and_precise_commandline(self):
        exe = PureWindowsPath(r'C:\Windows\System32\cmd.exe')
        sample = PureWindowsPath(r'C:\Projects\A folder\run.cmd')
        self.assertEqual(_command_for_batch(exe, sample),
                         r'C:\Windows\System32\cmd.exe /D /Q /V:OFF /S /C ""C:\Projects\A folder\run.cmd""')
        for bad in (r'..\launch.cmd', r'\\server\share\run.cmd', r'C:\folder with&sign\run.cmd',
                    r'C:\%PATH%\run.cmd', 'C:\\directory\\multiline\nname.bat',
                    r'C:\dir\file.cmd:stream', r'C:\path\test!expansion!.cmd'):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                _command_for_batch(exe, PureWindowsPath(bad))
        # The subprocess branch is mocked; no command string is ever executed by this test.
        with patch("sessions._command_for_batch", return_value="fixture cmdline") as make:
            script = self.file("run.bat")
            item = self.manager.start_file("cmd", script)
            make.assert_called_once_with(self.bin / "cmd.exe", self.workspace.resolve() / script.name)
            argv, props = self.calls[-1]
            self.assertEqual(argv, "fixture cmdline")
            self.assertFalse(props["shell"])
            self.assertEqual(props["executable"], str(self.bin / "cmd.exe"))
            self.assertEqual(props["stdin"], subprocess.DEVNULL)
            self.assertEqual(item["kind"], "run")

    def test_npm_declared_task_only_and_fixed_parameters(self):
        manifest = self.workspace / "package.json"
        manifest.write_text(json.dumps({"scripts": {
            "test": "node fixture.js", "pretest": "node something-else.js",
            "type:check": "tsc --noEmit", "": "nothing", "--ignored": "nothing",
            "empty": "   ", "not_a_string": False,
        }}), encoding="utf-8")
        cli = self.bin / "node_modules" / "npm" / "bin" / "npm-cli.js"
        cli.parent.mkdir(parents=True)
        cli.write_text("fixture only", encoding="utf-8")
        tasks = self.manager.list_tasks(self.workspace)
        self.assertEqual([t["id"] for t in tasks], ["pretest", "test", "type:check"])
        self.assertFalse(self.calls)
        for script in ("--ignored", "missing", "test --other", "empty", "not_a_string"):
            with self.subTest(script=script), self.assertRaises(ValueError):
                self.manager.start_task(self.workspace, script)
        self.assertFalse(self.calls)
        result = self.manager.start_task(self.workspace, "test")
        argv, props = self.calls[0]
        self.assertEqual(argv[:2], [str(self.bin / "node.exe"), str(cli)])
        self.assertIn("--ignore-scripts", argv)
        self.assertIn("--workspaces=false", argv)
        self.assertIn(str(self.bin / "cmd.exe"), argv)
        self.assertEqual(argv[-2:], ["run", "test"])
        self.assertFalse(props["shell"])
        self.assertEqual(props["cwd"], str(self.workspace.resolve()))
        self.assertEqual(result["kind"], "task")
        manifest.write_text('{"scripts": {"other": "fixture"}}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.manager.start_task(self.workspace, "test")

    def test_task_manifest_validation_is_bounded_and_no_implicit_launch(self):
        manifest = self.workspace / "package.json"
        self.assertEqual(self.manager.list_tasks(self.workspace), [])
        manifest.write_bytes(b" " * (MAX_TASK_MANIFEST + 1))
        with self.assertRaises(ValueError):
            self.manager.list_tasks(self.workspace)
        manifest.write_text('{"scripts": {no}}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.manager.list_tasks(self.workspace)
        manifest.write_text('{"scripts": {"test": "node fixture.js"}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "npm"):
            self.manager.start_task(self.workspace, "test")
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()


    def test_named_tasks_keep_one_task_slot_with_fresh_ids_and_bounded_predecessor(self):
        (self.workspace / "package.json").write_text('{"scripts":{"first":"node one","second":"node two"}}')
        cli = self.bin / "node_modules" / "npm" / "bin" / "npm-cli.js"
        cli.parent.mkdir(parents=True)
        cli.write_text("fixture only")

        def stop_and_drain(session):
            self.assertTrue(self.manager.stop(session["id"])["stopped"])
            deadline = monotonic() + 2
            while monotonic() < deadline:
                if not self.manager.poll(session["id"])["running"]:
                    return
                sleep(.005)
            self.fail("Task did not drain")

        first = self.manager.start_task(self.workspace, "first")
        self.assertEqual(first["slot"], "task")
        with self.assertRaisesRegex(ValueError, "Use Parar"):
            self.manager.start_task(self.workspace, "second")
        self.assertEqual(len(self.calls), 1)
        stop_and_drain(first)
        second = self.manager.start_task(self.workspace, "second")
        self.assertEqual(second["replacesId"], first["id"])
        self.assertNotEqual(second["id"], first["id"])
        self.assertFalse(self.manager.poll(first["id"])["running"])
        stop_and_drain(second)
        third = self.manager.start_task(self.workspace, "first")
        self.assertEqual(third["replacesId"], second["id"])
        with self.assertRaises(ValueError):
            self.manager.poll(first["id"])
        self.assertTrue(self.manager.poll(third["id"])["running"])
        stop_and_drain(third)
