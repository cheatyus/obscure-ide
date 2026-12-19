"""Compile/run planning stays in an approved workspace and never launches source."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from run_plans import Tool, compiler_argv, prepare_run
from sessions import LocalSessions
from test_sessions import ScriptedProcess


class RunPlanTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.workspace = self.root / "repo com espaços"
        self.workspace.mkdir()
        self.installed = self.root / "instalados"
        self.installed.mkdir()
        self.lookups = []

    def file(self, relative, text="// synthetic fixture"):
        result = self.workspace / relative
        result.parent.mkdir(exist_ok=True, parents=True)
        result.write_text(text, encoding="utf-8")
        return result

    def resolve(self, key):
        self.lookups.append(key)
        return Tool(self.installed / (key + ".exe"), "msvc" if key == "cpp" else "")

    def plan(self, file):
        return prepare_run(file, self.workspace, lambda key:self.installed / (key + ".exe"), self.resolve)

    def test_single_source_case_insensitive_arguments_and_compilation(self):
        for name, key, flavor in (("árvore.JAVA", "java", ""), ("área LUA.LUA", "lua", ""),
                                   ("tempo.CPP", "cpp", "msvc"), ("tempo.RS", "rustc", "")):
            with self.subTest(name=name):
                fixture = self.file(name)
                plan = self.plan(fixture)
                self.assertEqual(plan.tool, Tool(self.installed / (key + ".exe"), flavor))
                self.assertEqual((plan.cwd, plan.action), (self.workspace, "run"))
                if plan.compiler:
                    output = self.root / "private build" / "program.exe"
                    argv = compiler_argv(plan, output)
                    self.assertIn(str(fixture), argv)
                    self.assertIn(("/Fe" if key == "cpp" else "") + str(output), argv)
                else:
                    self.assertEqual(plan.flags, (str(fixture),))
        self.assertEqual(self.lookups, ["java","lua","cpp","rustc"])

    def test_project_discovery_stays_in_grant_and_selects_cargo_binary(self):
        outside = self.root / "Cargo.toml"
        outside.write_text("outer workspace must not be selected", encoding="utf-8")
        source = self.file("nested/src/bin/demo one/main.rs")
        self.assertEqual(self.plan(source).compiler, "rustc")
        manifest = self.file("nested/Cargo.toml", "[package]\nname='demo'\n")
        cargo = self.plan(source)
        self.assertEqual(cargo.manifest, manifest)
        self.assertEqual(cargo.cwd, manifest.parent)
        self.assertEqual(cargo.flags, ("run", "--offline", "--manifest-path", str(manifest),
                                       "--bin", "demo one"))
        with self.assertRaisesRegex(ValueError, "autorizada"):
            self.plan(self.root / "outer.rs")

    def test_csharp_requires_unique_project_and_no_implicit_restore(self):
        source = self.file("project/subdir/Programa.cs")
        with self.assertRaisesRegex(ValueError, r"\.csproj"):
            self.plan(source)
        project = self.file("project/tooling test.csproj")
        net = self.plan(source)
        self.assertEqual(net.manifest, project)
        self.assertEqual(net.flags, ("run", "--project", str(project), "--no-restore", "--no-launch-profile"))
        self.file("project/other.csproj")
        with self.assertRaisesRegex(ValueError, "vários"):
            self.plan(source)

    def test_supported_missing_runtime_and_unknown_source(self):
        fixture = self.file("sample.lua")
        with self.assertRaisesRegex(ValueError, "Lua"):
            prepare_run(fixture, self.workspace, lambda _:None, lambda _:None)
        with self.assertRaisesRegex(ValueError, "tipo"):
            self.plan(self.file("foo.md"))
        self.assertEqual(self.lookups, [])

    def test_direct_plan_yields_existing_bounded_no_input_session(self):
        source = self.file("π Java.java")
        launches = []
        def spawn(argv, **props):
            launches.append((argv,props))
            return ScriptedProcess()
        sessions = LocalSessions(spawn=spawn, spawn_conpty=lambda *_: self.fail("not a shell"))
        self.addCleanup(sessions.close_all)
        plan = self.plan(source)
        with patch("sessions._WindowsJob", return_value=None):
            result = sessions.start_prepared_file(plan)
        self.assertEqual((result["kind"], result["label"], result["profile"]), ("run", source.name, "java"))
        self.assertEqual(launches[0][0], [str(plan.tool.path), str(source)])
        self.assertEqual(launches[0][1]["cwd"], str(self.workspace))
        self.assertFalse(launches[0][1]["shell"])
        with self.assertRaises(ValueError):
            sessions.input(result["id"], "not an interactive session")

    def test_msbuild_plan_distinguishes_build_from_run(self):
        source = self.file("Visual Example.vcxproj")
        with patch("msbuild_run.msbuild_command", return_value=(
                str(self.installed / "MSBuild.exe"), str(source), "-t:Build", "-nr:false")) as mocked:
            plan = self.plan(source)
        self.assertEqual((plan.action, plan.tool_label), ("build","MSBuild"))
        self.assertIn(str(source), plan.flags)
        mocked.assert_called_once_with(source,dotnet=self.installed / "dotnet.exe")
