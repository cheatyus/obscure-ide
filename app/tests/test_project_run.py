"""Real native bridge with controlled no-target evaluation and fixture EXEs only."""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from bridge import Api, NativeFiles
from msbuild_run import configured_msbuild_command
from desktop_services import WorkbenchServices
from sessions import LocalSessions
from test_compiled_run import Child
from test_executable_run import make_pe


VC = "8BC9CEB8-8B4A-11D0-8D11-00A0C91BC942"
GAME_ID = "11111111-1111-1111-1111-111111111111"
OTHER_ID = "22222222-2222-2222-2222-222222222222"
PROJECT = """<Project>
<ItemGroup Label="ProjectConfigurations">
 <ProjectConfiguration Include="Debug|x64"/>
 <ProjectConfiguration Include="Release|x64"/>
</ItemGroup>
<PropertyGroup Label="Configuration"><ConfigurationType>Application</ConfigurationType></PropertyGroup>
</Project>"""


def solution_text(*members, sol_configuration="Debug", actual_configuration="Release"):
    all_projects = "\n".join(f'Project("{{{VC}}}") = "Label", "{path}", "{{{guid}}}"\nEndProject'
                             for path, guid in members)
    key = sol_configuration + "|x64"
    mappings = "\n".join(f"{{{guid}}}.{key}.{kind} = {actual_configuration}|x64"
                         for _, guid in members for kind in ("ActiveCfg", "Build.0"))
    return (
        "Microsoft Visual Studio Solution File, Format Version 12.00\n"
        f"{all_projects}\nGlobal\nGlobalSection(SolutionConfigurationPlatforms) = preSolution\n"
        f"{key} = {key}\nEndGlobalSection\nGlobalSection(ProjectConfigurationPlatforms) = postSolution\n"
        f"{mappings}\nEndGlobalSection\nEndGlobal\n"
    )


class RunBridge(WorkbenchServices, Api):
    pass


class ProjectRun(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name).resolve()
        self.settings, self.root = folder / "Settings", folder / "Code ; % tests"
        self.settings.mkdir()
        self.root.mkdir()
        self.engine = folder / "MSBuild.exe"
        self.engine.write_text("owned stub identity")
        self.project = self.root / "Game.vcxproj"
        self.project.write_text(PROJECT)
        self.solution = self.root / "Gáme.sln"
        self.solution.write_text(solution_text((self.project.name, GAME_ID)), encoding="utf-8")
        self.target = self.root / "selected" / "Real Game.exe"
        self.target.parent.mkdir()
        self.other_executable = self.root / "Different Debug.exe"
        make_pe(self.other_executable)
        self.cpp = self.root / "never compilable.cpp"
        self.cpp.write_text("#error Primary Run must never compile.")
        self.hold, self.evaluate_wait = False, False
        self.running, self.reading = Event(), Event()
        self.calls = []
        self.unrelated = Child(None)
        self.addCleanup(self.unrelated.terminate)
        self.dialogs = SimpleNamespace(locale="en", confirm=Mock(return_value=True),
                                       pick_executable=Mock(side_effect=AssertionError("No .exe picker")))
        self.native = NativeFiles(self.dialogs, self.settings)
        self.native.grant_workspace(self.root)
        self.api = self.new_api()
        self.project_id = self.native.grant(self.project, self.root, workspace=self.root)["id"]
        self.solution_id = self.native.grant(self.solution, self.root, workspace=self.root)["id"]
        mock_engine = patch("desktop_services.find_visual_studio_msbuild", return_value=self.engine)
        mock_engine.start()
        self.addCleanup(mock_engine.stop)

    def new_api(self):
        api = RunBridge(self.native)
        api._configure_services(self.native)
        api._sessions = LocalSessions(spawn=self.spawn)
        self.addCleanup(api._sessions.close_all)
        return api

    def spawn(self, argv, **options):
        self.calls.append(tuple(argv))
        self.assertFalse(options["shell"])
        if argv[0] != str(self.engine):
            self.assertEqual(argv, [str(self.target)], "Never scan for or select a neighboring executable")
            self.assertEqual(options["cwd"], str(self.target.parent))
            options["stdout"].write(b"specific fixture program\n")
            self.running.set()
            return Child(None if self.hold else 0)
        self.assertFalse(any(arg.casefold().startswith(("-target:", "-t:", "-restore")) for arg in argv))
        path = Path(argv[-1].removeprefix("-getResultOutputFile:"))
        if path.name == "probe.json":
            data = {"ObscureProbe":"ObscureTargetProperties", "MSBuildProjectName":"ObscureProbe"}
        else:
            self.assertEqual(path.name, "before.json")
            self.reading.set()
            if self.evaluate_wait:
                return Child(None)
            self.assertEqual(argv[1], str(self.project))
            config, platform = [item.split("=", 1)[1] for prefix in ("-property:Configuration=", "-property:Platform=")
                                for item in argv if item.startswith(prefix)]
            data = {"Configuration":config, "Platform":platform, "ConfigurationType":"Application",
                    "TargetPath":str(self.target), "TargetDir":str(self.target.parent),
                    "TargetFileName":self.target.name}
        path.write_text(json.dumps({"Properties":data}), encoding="utf-8")
        return Child()

    def targets(self, source=None, api=None):
        value = (api or self.api).session_project_run_targets(source or self.solution_id)
        self.assertTrue(value["ok"], value)
        return value["data"]

    def run_target(self, source=None, config=None, api=None):
        source, api = source or self.solution_id, api or self.api
        targets = self.targets(source, api)
        self.assertTrue(targets)
        pair = config or targets[0]["configurations"][0]
        return api.session_project_run(source, targets[0]["id"], pair["configuration"], pair["platform"])

    def finished(self, id, api=None):
        output, cursor, deadline = [], 0, monotonic() + 5
        while monotonic() < deadline:
            row = (api or self.api).session_poll(id, cursor)["data"]
            cursor = row["next_cursor"]
            output.extend(chunk["text"] for chunk in row["chunks"])
            if not row["running"] and not row["has_more"]:
                return row["exit_code"], "".join(output)
            sleep(.01)
        self.fail("Run session did not end")

    def test_solution_resolves_exact_mapped_target_without_building_and_remembers(self):
        make_pe(self.target)
        meta = self.target.stat().st_mtime_ns
        before = self.target.read_bytes()
        rows = self.targets()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["configurations"], [{"configuration":"Debug", "platform":"x64"}])
        self.assertNotIn(str(self.project), json.dumps(rows))
        self.assertNotIn("preferred", rows[0])
        self.assertEqual(self.calls, [])
        result = self.run_target()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["sourceId"], self.solution_id)
        self.assertEqual(result["data"]["configuration"], "Debug")
        self.assertEqual(result["data"]["profile"], "msbuild")
        self.assertEqual(self.finished(result["data"]["id"])[0], 0)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.calls[2], (str(self.target),))
        argv = self.calls[1]
        self.assertIn("-property:Configuration=Release", argv, "the project maps solution Debug to Release")
        self.assertIn("-property:Platform=x64", argv)
        self.assertIn("-property:BuildingSolutionFile=true", argv)
        self.assertIn("-property:SolutionName=Gáme", argv)
        self.assertIn("-property:SolutionDir=" + (str(self.root) + os.sep).replace(";", "%3B").replace("% tests", "%25 tests"), argv)
        self.assertEqual(self.target.read_bytes(), before)
        self.assertEqual(self.target.stat().st_mtime_ns, meta)
        self.dialogs.pick_executable.assert_not_called()
        self.assertEqual(self.dialogs.confirm.call_args.args, (
            "Run C++ project",
            f"Run the existing output of {self.project.name} in Release|x64 without building? "
            f"MSBuild will read the project configuration. Continue only if you trust this project.\n\n{self.project}"))
        persisted = self.targets(api=self.new_api())[0]
        self.assertTrue(persisted["preferred"])
        self.assertEqual(persisted["preferredConfiguration"], {"configuration":"Debug", "platform":"x64"})
        self.assertNotEqual(persisted["id"], rows[0]["id"])
        raw = (self.settings / "project-startup.json").read_text()
        self.assertNotIn(str(self.project), raw)
        self.assertNotIn(str(self.target), raw)

    def test_direct_project_stop_only_own_game_and_does_not_consult_solution(self):
        make_pe(self.target)
        self.hold = True
        result = self.run_target(self.project_id)
        self.assertTrue(result["ok"], result)
        self.assertTrue(self.running.wait(3))
        self.assertTrue(self.api.session_stop(result["data"]["id"])["ok"])
        self.assertEqual(self.finished(result["data"]["id"])[0], 130)
        self.assertIsNone(self.unrelated.returncode)
        self.assertTrue(self.target.is_file())
        self.assertFalse(any("SolutionDir" in prop for prop in self.calls[1]))
        self.assertFalse(list(self.settings.glob("obscure-project-run-*")))

    def test_missing_output_does_not_guess_neighbor_or_offer_build(self):
        before = self.other_executable.read_bytes()
        result = self.run_target()
        code, output = self.finished(result["data"]["id"])
        self.assertEqual(code, 1)
        self.assertIn("No built executable for Release|x64. Build the project first.", output)
        self.assertFalse(self.running.is_set())
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(self.other_executable.is_file())
        self.assertEqual(self.other_executable.read_bytes(), before)
        self.assertFalse(self.target.exists())
        self.dialogs.pick_executable.assert_not_called()
        self.assertEqual(self.dialogs.confirm.call_count, 1)
        self.assertFalse((self.settings / "project-startup.json").exists())

    def test_saved_cpp_changes_still_play_existing_binary_without_writing_it(self):
        make_pe(self.target)
        old = self.target.read_bytes()
        mtime = self.target.stat().st_mtime_ns
        self.cpp.write_text("#error invalid code after last build")
        result = self.run_target()
        self.assertEqual(self.finished(result["data"]["id"])[0], 0)
        self.assertTrue(self.running.is_set())
        self.assertEqual(self.target.read_bytes(), old)
        self.assertEqual(self.target.stat().st_mtime_ns, mtime)
        self.assertEqual(len(self.calls), 3)

    def test_decline_wrong_scope_and_source_change_do_not_evaluate_or_launch(self):
        row = self.targets()[0]
        self.assertFalse(self.api.session_project_run(self.project_id, row["id"], "Debug", "x64")["ok"])
        self.assertFalse(self.api.session_project_run(self.solution_id, str(self.project), "Debug", "x64")["ok"])
        self.assertFalse(self.api.session_project_run(self.solution_id, row["id"], "Release", "x64")["ok"])
        self.dialogs.confirm.assert_not_called()
        self.dialogs.confirm.return_value = False
        self.assertEqual(self.run_target(), {"ok":True,"data":None})
        self.assertEqual(self.calls, [])
        def mutate(*args):
            self.project.write_text(PROJECT + "\n")
            return True
        self.dialogs.confirm.side_effect = mutate
        result = self.run_target()
        self.assertFalse(result["ok"])
        self.assertIn("changed", result["error"])
        self.assertEqual(self.calls, [])

    def test_project_change_or_stop_during_evaluation_cannot_start_game(self):
        make_pe(self.target)
        self.evaluate_wait = True
        result = self.run_target()
        self.assertTrue(self.reading.wait(3))
        self.api.session_stop(result["data"]["id"])
        self.assertEqual(self.finished(result["data"]["id"])[0], 130)
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(self.running.is_set())

    def test_solution_multiple_projects_have_no_default_until_explicitly_chosen(self):
        second = self.root / "Other.vcxproj"
        second.write_text(PROJECT)
        self.solution.write_text(solution_text((self.project.name, GAME_ID), (second.name, OTHER_ID)), encoding="utf-8")
        values = self.targets()
        self.assertEqual(len(values), 2)
        self.assertFalse(any(value.get("preferred") for value in values))
        make_pe(self.target)
        self.api._project_startups.remember(self.solution, self.project, "Debug", "x64")
        self.assertEqual([row["name"] for row in self.targets() if row.get("preferred")], ["Game"])
        self.solution.write_text(solution_text((second.name, OTHER_ID)), encoding="utf-8")
        values = self.targets()
        self.assertEqual(len(values), 1)
        self.assertFalse(values[0].get("preferred", False), "stale remembered project not reused")
        self.assertEqual(values[0]["name"], "Other")


    def test_build_solution_uses_selected_whole_solution_pair_and_does_not_play(self):
        data = solution_text((self.project.name, GAME_ID), sol_configuration="Debug").replace("Debug|x64", "Debug|Any CPU")
        self.solution.write_text(data, encoding="utf-8")
        self.assertEqual(self.api.session_project_build_configurations(self.solution_id),
                         {"ok": True, "data":[{"configuration":"Debug","platform":"Any CPU"}]})
        launch = Mock(return_value={"id":"owned build","kind":"run","profile":"msbuild"})
        self.api._sessions.start_prepared_file = launch
        response = self.api.session_project_build(self.solution_id, "Debug", "Any CPU")
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["data"]["action"], "build")
        argv = launch.call_args.args[0]
        self.assertEqual(argv.source, self.solution)
        self.assertEqual(argv.action, "build")
        self.assertIn("-target:Build", argv.flags)
        self.assertIn("-property:Configuration=Debug", argv.flags)
        self.assertIn("-property:Platform=Any CPU", argv.flags)
        self.assertFalse(any(value.startswith("-getProperty") for value in argv.flags))
        self.assertEqual(self.dialogs.confirm.call_args.args, (
            "Build solution", f"Build {self.solution.name} in Debug|Any CPU? Obscure will not launch the result. "
            f"The project can run its own build steps.\n\n{self.solution}"))
        self.assertFalse(self.running.is_set())
        self.dialogs.pick_executable.assert_not_called()

    def test_build_only_project_shows_real_configuration_even_without_play(self):
        library = self.root / "Library.vcxproj"
        library.write_text(PROJECT.replace("Debug|x64", "Debug|Win32").replace("Application", "StaticLibrary"))
        key = self.native.grant(library, self.root, workspace=self.root)["id"]
        self.assertEqual(self.targets(key), [])
        self.assertEqual(self.api.session_project_build_configurations(key)["data"], [
            {"configuration":"Debug","platform":"Win32"}, {"configuration":"Release","platform":"x64"}])
        start = Mock(return_value={"id":"owned library","kind":"run","profile":"msbuild"})
        self.api._sessions.start_prepared_file = start
        self.assertTrue(self.api.session_project_build(key, "Debug", "Win32")["ok"])
        start.assert_called_once()
        self.assertIn("-property:Platform=Win32", start.call_args.args[0].flags)
        self.assertEqual(start.call_args.args[0].source, library)
        self.assertFalse(self.api.session_project_build(key, "Debug", "Win32;Imported=other")["ok"])
        self.assertEqual(self.dialogs.confirm.call_count, 1)

    def test_build_decline_and_invalid_command_data_never_spawns(self):
        self.api._sessions.start_prepared_file = Mock()
        self.dialogs.confirm.return_value = False
        self.assertEqual(self.api.session_project_build(self.project_id, "Debug", "x64"), {"ok":True,"data":None})
        self.api._sessions.start_prepared_file.assert_not_called()
        for label in ("x64,Other=1", "x64 %40 property", "x64;Another=1", " x64"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                configured_msbuild_command(self.project, self.engine, "Debug", label)

    def test_play_and_build_keep_independent_slots_and_old_stop_is_rejected(self):
        from test_sessions import ScriptedProcess

        make_pe(self.target)
        self.hold = True
        normal_spawn = self.api._sessions._spawn
        builds = []
        manual = []
        self.api._sessions._resolve_executable = lambda profile: self.engine
        self.api._sessions._spawn_conpty = lambda *_: None

        def spawn(argv, **kwargs):
            if "-target:Build" in argv:
                process = ScriptedProcess((b"compiler output",))
                builds.append(process)
                return process
            if "-i" in argv:
                process = ScriptedProcess((b"manual prompt",))
                manual.append(process)
                return process
            return normal_spawn(argv, **kwargs)

        self.api._sessions._spawn = spawn
        with patch("sessions._WindowsJob", return_value=None):
            manual_session = self.api.session_start("node")["data"]
            self.assertNotIn("slot", manual_session)
            first = self.run_target()["data"]
            self.assertTrue(self.running.wait(3))
            self.assertEqual(first["slot"], "run")
            original_confirmations = self.dialogs.confirm.call_count

            repeated = self.run_target()
            self.assertFalse(repeated["ok"])
            self.assertIn("Stop it before starting another", repeated["error"])
            self.assertEqual(self.dialogs.confirm.call_count, original_confirmations)
            self.assertEqual(len(self.calls), 3)

            build = self.api.session_project_build(self.solution_id, "Debug", "x64")["data"]
            self.assertEqual(build["slot"], "build")
            self.assertEqual(len(builds), 1)
            self.assertTrue(self.api.session_poll(first["id"])["data"]["running"])
            self.assertIsNone(manual[0].poll())
            self.assertTrue(self.api.session_stop(build["id"])["ok"])
            self.finished(build["id"])
            self.assertTrue(self.api.session_poll(first["id"])["data"]["running"])

            second_build = self.api.session_project_build(self.solution_id, "Debug", "x64")["data"]
            self.assertEqual(second_build["replacesId"], build["id"])
            self.assertNotEqual(second_build["id"], build["id"])
            self.assertTrue(self.api.session_stop(first["id"])["ok"])
            self.assertEqual(self.finished(first["id"])[0], 130)

            self.running.clear()
            second = self.run_target()["data"]
            self.assertTrue(self.running.wait(3))
            self.assertEqual(second["slot"], "run")
            self.assertEqual(second["replacesId"], first["id"])
            self.assertNotEqual(second["id"], first["id"])
            self.assertFalse(self.api.session_stop(first["id"])["ok"])
            self.assertFalse(self.api.session_poll(first["id"])["data"]["running"])
            self.assertTrue(self.api.session_poll(second["id"])["data"]["running"])
            self.assertTrue(self.api.session_poll(second_build["id"])["data"]["running"])
            self.assertIsNone(manual[0].poll())
            self.assertTrue(self.api.session_stop(second["id"])["ok"])
            self.assertEqual(self.finished(second["id"])[0], 130)
            self.assertTrue(self.api.session_stop(second_build["id"])["ok"])
            self.assertTrue(self.api.session_stop(manual_session["id"])["ok"])
