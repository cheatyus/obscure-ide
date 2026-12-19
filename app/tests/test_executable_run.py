"""The existing-image runner is natively authorized and never invokes a compiler."""
from __future__ import annotations

import os
from pathlib import Path
from struct import pack_into
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from bridge import Api, NativeFiles
from desktop_services import WorkbenchServices
from executable_run import inspect_executable, start_verified_executable
from main import Dialogs
from sessions import LocalSessions


def make_pe(path, *, machine=0x8664, magic=0x020b, flags=0x0002, subsystem=2, marker=b"one"):
    """Non-runnable minimal PE metadata; native integration uses an actual MSVC fixture."""
    offset, optional = 64, 240
    data = bytearray(offset + 24 + optional + 40)
    data[:2] = b"MZ"
    pack_into("<I", data, 60, offset)
    data[offset:offset + 4] = b"PE\x00\x00"
    pack_into("<HH", data, offset + 4, machine, 1)
    pack_into("<HHH", data, offset + 20, optional, flags, magic)
    pack_into("<H", data, offset + 24 + 68, subsystem)
    data[-len(marker):] = marker
    path.write_bytes(data)


class ImageVerification(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.exe = self.root / "Editor Test Ç.exe"
        make_pe(self.exe)

    def test_verifies_gui_and_console_for_standard_machine_types(self):
        for machine, magic in ((0x8664, 0x020b), (0x014c, 0x010b), (0xaa64, 0x020b)):
            for subsystem in (2, 3):
                with self.subTest(machine=machine, subsystem=subsystem):
                    make_pe(self.exe, machine=machine, magic=magic, subsystem=subsystem)
                    stamp = inspect_executable(self.exe, self.root).artifact
                    self.assertEqual(stamp.path, self.exe)
                    self.assertEqual(stamp.size, self.exe.stat().st_size)
                    self.assertEqual(len(stamp.digest), 64)

    def test_direct_runner_rejects_dll_native_nonimage_and_unicode_direction_marker(self):
        for flags, subsystem in ((0x2002, 2), (0x1002, 2), (0x0002, 1), (0x0002, 11), (0x0000, 3)):
            with self.subTest(flags=flags, subsystem=subsystem):
                make_pe(self.exe, flags=flags, subsystem=subsystem)
                with self.assertRaisesRegex(ValueError, "válido"):
                    inspect_executable(self.exe, self.root)
        self.exe.write_text("not an image")
        with self.assertRaisesRegex(ValueError, "válido"):
            inspect_executable(self.exe, self.root)
        deceptive = self.root / "x\u202ename.exe"
        make_pe(deceptive)
        with self.assertRaisesRegex(ValueError, "válido"):
            inspect_executable(deceptive, self.root)

    def test_rejects_link_and_paths_outside_grant_or_with_download_origin(self):
        denied_root = self.root / "other"
        denied_root.mkdir()
        with self.assertRaisesRegex(ValueError, "válido"):
            inspect_executable(self.exe, denied_root)
        with patch("executable_run._has_download_origin", return_value=True):
            with self.assertRaisesRegex(ValueError, "baixado"):
                inspect_executable(self.exe, self.root)
        try:
            alias = self.root / "link.exe"
            alias.symlink_to(self.exe)
        except OSError:
            self.skipTest("Symbolic link creation unavailable")
        with self.assertRaisesRegex(ValueError, "válido"):
            inspect_executable(alias, self.root)

    def test_start_is_exact_once_is_not_a_shell_or_build_and_owns_stop(self):
        expected = inspect_executable(self.exe, self.root)
        child = Mock()
        child.wait.return_value = 0
        job_factory, job = Mock(), Mock()

        def suspended(argv, cwd, env, flags, out, err, maker, before_resume):
            self.assertEqual(argv, (str(self.exe),))
            self.assertEqual(cwd, self.root)
            self.assertEqual(env, {"PATH": "trusted"})
            self.assertIs(maker, job_factory)
            before_resume(child)
            out.write(b"fixture stdout")
            err.write(b"fixture stderr")
            return child, job

        with (patch("executable_run.require_windows"),
              patch("executable_run._process_image", return_value=self.exe),
              patch("executable_run._start_suspended_windows", side_effect=suspended) as invoke):
            process = start_verified_executable(expected, still_granted=lambda: True,
                env={"PATH": "trusted"}, creationflags=0, job_factory=job_factory)
        invoke.assert_called_once()
        with process.stdout, process.stderr:
            self.assertEqual(process.stdout.read(), b"fixture stdout")
            self.assertEqual(process.stderr.read(), b"fixture stderr")
        self.assertIsNone(process.poll())
        process.terminate()
        self.assertTrue(job.close.called)
        self.assertEqual(process.wait(), 130)
        self.assertEqual(process.wait(), 130)
        self.assertEqual(process.poll(), 130)
        child.terminate.assert_not_called()
        child.close.assert_called_once()

    def test_no_process_after_contents_change_under_same_path_or_grant_is_revoked(self):
        expected = inspect_executable(self.exe, self.root)
        with (patch("executable_run.require_windows"),
              patch("executable_run._start_suspended_windows") as start):
            args = {"env": {}, "creationflags": 0, "job_factory": Mock()}
            with self.assertRaisesRegex(ValueError, "mudou"):
                start_verified_executable(expected, still_granted=lambda: False, **args)
            self.exe.write_bytes(self.exe.read_bytes()[:-3] + b"two")
            os.utime(self.exe, ns=(self.exe.stat().st_atime_ns, expected.artifact.mtime))
            with self.assertRaisesRegex(ValueError, "mudou"):
                start_verified_executable(expected, still_granted=lambda: True, **args)
        start.assert_not_called()

    def test_before_resume_rejects_different_loaded_image_and_new_download_marker(self):
        expected = inspect_executable(self.exe, self.root)
        reached_control = []

        def suspended(argv, cwd, env, flags, out, err, maker, before_resume):
            before_resume(Mock())
            reached_control.append(True)
            self.fail("An unapproved image would have been resumed")

        for changed_image, zone in ((True, [False, False]), (False, [False, True])):
            with (patch("executable_run.require_windows"),
                  patch("executable_run._process_image", return_value=self.root / "another.exe" if changed_image else self.exe),
                  patch("executable_run._has_download_origin", side_effect=zone),
                  patch("executable_run._start_suspended_windows", side_effect=suspended)):
                with self.assertRaisesRegex(ValueError, "mudou|baixado"):
                    start_verified_executable(expected, still_granted=lambda: True,
                        env={}, creationflags=0, job_factory=Mock())
        self.assertEqual(reached_control, [])


class HostBridgeTests(unittest.TestCase):
    class Bridge(WorkbenchServices, Api):
        pass

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name).resolve()
        self.project, self.outside = directory / "project", directory / "outside"
        self.project.mkdir()
        self.outside.mkdir()
        self.exe, self.picked = self.project / "game.exe", self.outside / "picked.exe"
        self.project_file = self.project / "fixture.sln"
        self.project_file.write_text("Deliberately not a buildable solution.")
        make_pe(self.exe)
        make_pe(self.picked)
        self.dialogs = SimpleNamespace(locale="en", pick_executable=Mock(return_value=(str(self.picked),)),
                                       confirm=Mock(return_value=True))
        self.native = NativeFiles(self.dialogs, directory / "prefs")
        self.native.grant_workspace(self.project)
        self.token = self.native.grant(self.exe, self.project, workspace=self.project)["id"]
        self.bridge = self.Bridge(self.native)
        self.bridge._sessions = Mock(spec=LocalSessions)

        def start(approval, *, still_granted):
            self.assertTrue(still_granted())
            self.assertIn(approval.artifact.path, (self.exe, self.picked))
            return {"id":"own-session", "profile":"executable", "kind":"run"}
        self.bridge._sessions.start_existing_executable.side_effect = start
        allow = patch("executable_run.require_windows")
        self.addCleanup(allow.stop)
        allow.start()

    def test_opaque_selection_confirms_exact_path_no_picker_and_no_compile(self):
        result = self.bridge.session_launch_executable(self.token)
        self.assertEqual(result, {"ok": True, "data": {"id":"own-session", "kind":"run",
                        "profile":"executable", "sourceId":self.token, "action":"run"}})
        self.dialogs.pick_executable.assert_not_called()
        title, body = self.dialogs.confirm.call_args.args
        self.assertEqual(title, "Launch executable")
        self.assertIn("Launch without building?", body)
        self.assertTrue(body.endswith("\n\n" + str(self.exe)))
        self.bridge._sessions.start_existing_executable.assert_called_once()
        self.bridge._sessions.prepare_file.assert_not_called()
        self.bridge._sessions.start_game_build.assert_not_called()
        self.assertEqual(self.project_file.read_text(), "Deliberately not a buildable solution.")

    def test_picker_may_choose_one_exact_file_outside_workspace_without_granting_it(self):
        before = set(self.native.entries)
        result = self.bridge.session_launch_executable()
        self.assertTrue(result["ok"])
        self.assertNotIn("sourceId", result["data"])
        self.dialogs.pick_executable.assert_called_once_with()
        self.assertTrue(self.dialogs.confirm.call_args.args[1].endswith(str(self.picked)))
        self.assertEqual(set(self.native.entries), before)
        self.assertEqual(self.native.root_order, [self.project])

    def test_cancel_decline_invalid_id_and_same_origin_gate_never_start(self):
        self.dialogs.pick_executable.return_value = ()
        self.assertEqual(self.bridge.session_launch_executable(), {"ok": True, "data": None})
        self.dialogs.confirm.return_value = False
        self.assertEqual(self.bridge.session_launch_executable(self.token), {"ok": True, "data": None})
        self.assertFalse(self.bridge.session_launch_executable(str(self.exe))["ok"])
        self.bridge._gate = lambda: False
        self.assertFalse(self.bridge.session_launch_executable(self.token)["ok"])
        self.dialogs.confirm.assert_called_once()
        self.bridge._sessions.start_existing_executable.assert_not_called()

    def test_loose_cpp_has_no_public_file_action_but_manifests_still_do(self):
        for suffix in (".CPP", ".CC", ".cxx", ".c++", ".cp"):
            source = self.project / ("fixture" + suffix)
            source.write_text("int main() { return 0; }")
            handle = self.native.grant(source, self.project, workspace=self.project)["id"]
            self.assertEqual(self.bridge.session_run_capability(handle),
                            {"ok": True, "data": {"supported": False, "available": False}})
            for action in ("run", "build", "release", "debug"):
                call = self.bridge.session_file_action(action, handle)
                self.assertEqual(call, {"ok": False, "error": "Open the project or solution to build C++."})
            self.assertFalse(self.bridge.session_run_file("cpp", handle)["ok"])
        self.dialogs.confirm.assert_not_called()
        self.bridge._sessions.prepare_file.assert_not_called()
        handle = self.native.grant(self.project_file, self.project, workspace=self.project)["id"]
        self.bridge._sessions.prepare_file.return_value = SimpleNamespace(tool_label="MSBuild", manifest=self.project_file)
        self.assertEqual(self.bridge.session_run_capability(handle)["data"]["action"], "build")

    def test_actual_dialog_adapter_has_single_exe_filter(self):
        window = Mock()
        window.create_file_dialog.return_value = (str(self.picked),)
        dialogs = Dialogs(SimpleNamespace(FileDialog=SimpleNamespace(OPEN="native-open")))
        dialogs.window, dialogs.locale = window, "en"
        self.assertEqual(dialogs.pick_executable(), (str(self.picked),))
        window.create_file_dialog.assert_called_once_with(
            "native-open", allow_multiple=False, file_types=("Windows executables (*.exe)",))


if __name__ == "__main__":
    unittest.main()
