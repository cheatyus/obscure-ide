"""Synthetic MSBuild evidence and GUI children; never execute a user project."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import threading
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from game_sequence import _pin_image
from msbuild_game import GameConfiguration, game_configurations, _snapshot
from sessions import LocalSessions
from test_compiled_run import Child
from test_desktop_services import Service
import test_msbuild_game


PROJECT = """<Project>
<ItemGroup Label="ProjectConfigurations">
 <ProjectConfiguration Include="Debug|x64"/>
 <ProjectConfiguration Include="Release|x64"/>
 <ProjectConfiguration Include="Release|Win32"/>
</ItemGroup>
<PropertyGroup Condition="'$(Configuration)|$(Platform)'=='Release|Win32'">
 <ConfigurationType>StaticLibrary</ConfigurationType>
</PropertyGroup>
</Project>"""


class GameSequenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace, self.settings = self.root / "Jogo teste", self.root / "App preferences"
        self.workspace.mkdir()
        self.settings.mkdir()
        self.engine = self.root / "MSBuild.exe"
        self.engine.write_text("fixture identity only", encoding="utf-8")
        self.project = self.workspace / "Game fixture.vcxproj"
        self.project.write_text(PROJECT, encoding="utf-8")
        self.selection = GameConfiguration("Debug", "x64")
        self.allow_source = True
        self.calls = []
        self.build_behavior = "compile"
        self.probe_available = True
        self.game_waits = False
        self.building, self.launched = threading.Event(), threading.Event()
        self.other = Child(None)
        self.addCleanup(self.other.terminate)
        self.host = LocalSessions(spawn=self.spawn)
        self.addCleanup(self.host.close_all)

    @property
    def target(self):
        return self.workspace / (self.selection.configuration + " x64") / "Game fixture.exe"

    def spawn(self, argv, **options):
        self.calls.append((tuple(argv), options))
        if argv[0] != str(self.engine):
            self.assertEqual((argv, options["cwd"]), ([str(self.target)], str(self.target.parent)))
            options["stdout"].write(b"synthetic game lifecycle marker\n")
            self.launched.set()
            return Child(None if self.game_waits else 0)
        result = Path(argv[-1].removeprefix("-getResultOutputFile:"))
        if result.name == "probe.json":
            self.assertIn("ObscureProbe.proj", argv[1])
            if not self.probe_available:
                return Child(4)
            data = {"ObscureProbe":"ObscureTargetProperties", "MSBuildProjectName":"ObscureProbe"}
        else:
            self.assertEqual(argv[1], str(self.project))
            self.assertIn("-property:Configuration=" + self.selection.configuration, argv)
            self.assertIn("-property:Platform=x64", argv)
            data = {"Configuration": self.selection.configuration, "Platform": "x64",
                    "ConfigurationType": "Application", "TargetPath": str(self.target),
                    "TargetDir": str(self.target.parent), "TargetFileName": self.target.name}
            if "-target:Build" in argv:
                self.building.set()
                if self.build_behavior == "wait":
                    return Child(None)
                if self.build_behavior == "fail":
                    options["stdout"].write(b"main.cpp(3): error C2143: synthetic compiler issue\n")
                    return Child(17)
                if self.build_behavior == "bad-report":
                    data["TargetPath"] = str(self.root / "external.exe")
                if self.build_behavior in ("compile", "bad-report"):
                    test_msbuild_game.MSBuildGameTests.image(self.target, variant=self.selection.configuration.encode())
                options["stdout"].write(b"MSBuild synthetic output\n")
        result.write_text(json.dumps({"Properties":data}), encoding="utf-8")
        return Child()

    def start(self, checksum=None):
        return self.host.start_game_build(self.project, self.workspace, self.selection, self.engine,
                                          private_root=self.settings, source_checksum=checksum or b"grant",
                                          source_is_current=lambda:self.allow_source)

    def finished(self, session):
        chunks, cursor, limit = [], 0, monotonic() + 5
        while monotonic() < limit:
            result = self.host.poll(session["id"], cursor)
            cursor = result["next_cursor"]
            chunks.extend(part["text"] for part in result["chunks"])
            if not result["running"] and not result["has_more"]:
                return result["exit_code"], "".join(chunks)
            sleep(.015)
        self.fail("Managed game session did not finish.")

    def test_debug_and_release_are_one_owned_session_with_native_output(self):
        self.assertEqual(game_configurations(self.project, self.workspace), (
            GameConfiguration("Debug","x64"),GameConfiguration("Release","x64")))
        for config in ("Debug","Release"):
            with self.subTest(config=config):
                self.selection = GameConfiguration(config,"x64")
                start = len(self.calls)
                result = self.start()
                status, text = self.finished(result)
                self.assertEqual(status,0)
                self.assertEqual((result["profile"],result["kind"]),("msbuild","run"))
                self.assertIn("MSBuild synthetic output",text)
                self.assertIn("Jogo iniciado: Game fixture.exe",text)
                self.assertIn(config+"|x64",text)
                self.assertEqual(len(self.calls)-start,4)
                self.assertTrue(all(not options["shell"] for _,options in self.calls[start:]))
                self.assertTrue(self.target.is_file())
                self.assertFalse(list(self.settings.iterdir()))
        self.assertNotEqual(*[f.read_bytes() for f in self.workspace.glob("* x64/*.exe")])

    def test_build_failure_with_preexisting_game_streams_diagnostic_and_never_runs(self):
        test_msbuild_game.MSBuildGameTests.image(self.target)
        original = self.target.read_bytes()
        self.build_behavior = "fail"
        status,text = self.finished(self.start())
        self.assertEqual(status,17)
        self.assertIn("main.cpp(3): error C2143:",text)
        self.assertFalse(self.launched.is_set())
        self.assertEqual(self.target.read_bytes(),original)
        self.assertFalse(list(self.settings.iterdir()))

    def test_first_unchanged_target_fails_closed_and_actual_prior_launch_can_repeat(self):
        test_msbuild_game.MSBuildGameTests.image(self.target)
        self.build_behavior = "noop"
        status,text = self.finished(self.start())
        self.assertEqual(status,1)
        self.assertIn("não pôde ser confirmado",text)
        self.assertFalse(self.launched.is_set())
        self.build_behavior = "compile"
        self.assertEqual(self.finished(self.start())[0],0)
        self.build_behavior = "noop"
        self.assertEqual(self.finished(self.start())[0],0, "same approved artifact after an up-to-date Build")
        self.launched.clear()
        self.assertEqual(self.finished(self.start(b"different manifest fingerprint"))[0],1)
        self.assertFalse(self.launched.is_set(), "a changed project can't reuse prior image")
        self.assertTrue(self.target.is_file())

    def test_stop_build_cancels_launch_and_removes_only_private_scratch(self):
        self.build_behavior = "wait"
        result = self.start()
        self.assertTrue(self.building.wait(3))
        self.host.stop(result["id"])
        self.assertEqual(self.finished(result)[0],130)
        self.assertFalse(self.launched.is_set())
        self.assertFalse(list(self.settings.iterdir()))
        self.assertIsNone(self.other.returncode)

    def test_stop_while_verifying_image_cannot_advance_to_launch(self):
        entered, finish = threading.Event(), threading.Event()
        self.addCleanup(finish.set)
        def verifying(*_):
            entered.set()
            return finish.wait(4)
        with patch("game_sequence.same_verified_game", side_effect=verifying):
            result = self.start()
            self.assertTrue(entered.wait(3))
            self.host.stop(result["id"])
            finish.set()
            self.assertEqual(self.finished(result)[0],130)
        self.assertFalse(self.launched.is_set())
        self.assertTrue(self.target.is_file())

    def test_stop_owned_running_game_does_not_touch_unrelated_process_or_exe(self):
        self.game_waits = True
        result = self.start()
        self.assertTrue(self.launched.wait(3))
        with self.assertRaises(ValueError):
            self.host.input(result["id"],"not an interactive shell")
        self.host.stop(result["id"])
        self.assertEqual(self.finished(result)[0],130)
        self.assertIsNone(self.other.returncode)
        self.assertTrue(self.target.is_file())

    def test_bad_report_or_unavailable_probe_never_starts_gui(self):
        self.probe_available = False
        self.assertEqual(self.finished(self.start())[0],1)
        self.assertEqual(len(self.calls),1)  # no user project evaluation without compatible engine
        self.probe_available = True
        self.build_behavior = "bad-report"
        self.assertEqual(self.finished(self.start())[0],1)
        self.assertFalse(self.launched.is_set())
        self.assertTrue(self.target.is_file())  # no cleanup of build outputs

    @unittest.skipUnless(os.name == "nt", "Windows read sharing requires native filesystem")
    def test_real_windows_held_image_denies_replacement_until_release(self):
        test_msbuild_game.MSBuildGameTests.image(self.target)
        artifact = _snapshot(self.target,"x64")
        game = SimpleNamespace(path=self.target, artifact=artifact)
        with _pin_image(game):
            with self.assertRaises(OSError):
                self.target.write_bytes(b"cannot write while opening game")
        self.target.write_bytes(b"normal owner write after launch window")

    def test_native_consent_rejects_other_pairs_and_uses_exact_grant(self):
        service = Service(self.settings)
        native = service._native
        native.entry.return_value = SimpleNamespace(path=self.project, root=self.workspace,
                                                    workspace=self.workspace, original_hash=None)
        native.bytes_of.side_effect = lambda path:path.read_bytes()
        self.assertEqual(service.session_game_configurations("fixture opaque"),[
            {"configuration":"Debug","platform":"x64"},{"configuration":"Release","platform":"x64"}])
        with self.assertRaises(ValueError):
            service.session_game_build_and_run("fixture opaque","Debug;other","x64")
        native.dialogs.confirm.assert_not_called()
        with patch("desktop_services.find_visual_studio_msbuild", return_value=self.engine):
            native.dialogs.confirm.return_value = False
            self.assertIsNone(service.session_game_build_and_run("fixture opaque","Debug","x64"))
            service._sessions.start_game_build.assert_not_called()
            native.dialogs.confirm.return_value = True
            service._sessions.start_game_build.return_value = {"id":"owned","kind":"run","profile":"msbuild"}
            session = service.session_game_build_and_run("fixture opaque","Release","x64")
            self.assertEqual(session["sourceId"],"fixture opaque")
            self.assertEqual(session["configuration"],"Release")
            args,kwargs = service._sessions.start_game_build.call_args
            self.assertEqual(args,(self.project,self.workspace,GameConfiguration("Release","x64"),self.engine))
            self.assertEqual(kwargs["source_checksum"],sha256(self.project.read_bytes()).digest())
            self.assertTrue(kwargs["source_is_current"]())
            self.project.write_text(PROJECT+"\n",encoding="utf-8")
            self.assertFalse(kwargs["source_is_current"]())
