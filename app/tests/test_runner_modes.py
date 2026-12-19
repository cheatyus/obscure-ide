"""Desktop run modes differ in tool, output, confirmation and real session type."""
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from build_artifacts import reserve_build_directory
from run_plans import RunPlan, Tool, compiler_argv, prepare_run, supported_actions
from sessions import LocalSessions
from test_compiled_run import Child
from test_desktop_services import Service


class FileActions(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root / "workspace"
        self.src.mkdir()
        self.settings = self.root / "settings"
        self.settings.mkdir()

    def source(self, name, contents="this file is a fixture"):
        file = self.src / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(contents, encoding="utf-8")
        return file

    def plan(self, name, action):
        file = self.src / name
        return prepare_run(file, self.src, lambda _:Path(sys.executable),
                           lambda profile:Tool(self.root/(profile + ".exe"), "msvc" if profile == "cpp" else ""),
                           action=action)

    def test_semantic_matrix_and_project_modes(self):
        for suffix, expected in {
            "PY": ("run","debug"),"cjs": ("run","debug"),"lua":("run",),"java":("run","build"),
            "cpp":("run","build","release"),"rs":("run","build","release"),
            "cs":("run","build","release"),"sln":("build","release"),"json":(),
        }.items():
            self.assertEqual(supported_actions(Path("sample."+suffix)), expected)
        self.source("Cargo.toml", "[package]\nname='sample'\n")
        self.source("src/main.rs")
        self.assertEqual(self.plan("src/main.rs","build").flags[:2], ("build","--offline"))
        rust = self.plan("src/main.rs","release")
        self.assertEqual((rust.action, rust.flags[-1]), ("release","--release"))
        self.source("net/Program.cs")
        self.source("net/Example.csproj")
        net = self.plan("net/Program.cs","release")
        self.assertEqual(net.flags[0], "build")
        self.assertEqual(net.flags[net.flags.index("--configuration")+1],"Release")
        self.assertIn("--no-restore",net.flags)
        self.source("layout.sln")
        with patch("msbuild_run.msbuild_command",return_value=(str(self.root/"MSBuild.exe"),"-target:Build")) as cmd:
            self.plan("layout.sln","release")
        self.assertEqual(cmd.call_args.kwargs["configuration"], "Release")
        self.source("script.lua")
        with self.assertRaises(ValueError):
            self.plan("script.lua","debug")

    def test_standalone_different_arguments_and_javac(self):
        self.source("demo.cpp")
        output = self.settings/"new session"/"program.exe"
        debug_args = compiler_argv(self.plan("demo.cpp","build"),output)
        release_args = compiler_argv(self.plan("demo.cpp","release"),output)
        self.assertIn("/Od",debug_args);self.assertIn("/DEBUG",debug_args)
        self.assertIn("/O2",release_args);self.assertNotIn("/DEBUG",release_args)
        self.assertIn("/Fe" + str(output),release_args)
        self.source("Demo.java")
        javac = self.root / "javac.exe"
        javac.touch()
        java = self.plan("Demo.java","build")
        self.assertEqual((java.tool.path,java.tool_label),(javac,"javac"))
        self.assertIn("-proc:none",compiler_argv(java,output.parent/"classes"))
        with self.assertRaises(ValueError):
            self.plan("Demo.java","release")

    def test_native_modes_are_opaque_validated_and_confirmed(self):
        file = self.source("demo.cpp")
        plan = replace(self.plan("demo.cpp","build"), action="release")
        service = Service(self.settings)
        service._native.entry.return_value = type("GrantedFile",(),{
            "path":file,"root":self.src,"workspace":self.src,"original_hash":None,
        })()
        service._native.bytes_of.side_effect = lambda path: path.read_bytes()
        service._sessions.prepare_file.return_value = plan
        with self.assertRaisesRegex(ValueError, "inválida"):
            service.session_file_action("release & run", "opaque")
        service._native.entry.assert_not_called()
        service._native.dialogs.confirm.return_value = False
        self.assertIsNone(service.session_file_action("release","opaque"))
        service._sessions.start_prepared_file.assert_not_called()
        service._native.dialogs.confirm.return_value = True
        result = {"id":"mock","kind":"run"}
        service._sessions.start_prepared_file.return_value = result
        self.assertEqual(service.session_file_action("release","opaque"),
                         {**result,"action":"release","sourceId":"opaque"})
        service._native.entry.assert_called_with("opaque","file")
        self.assertIn("O Obscure não vai iniciar nem publicar o resultado.",service._native.dialogs.confirm.call_args.args[1])

    def test_build_keeps_unique_artifact_and_never_starts_it(self):
        file = self.source("hello.cpp")
        plan = RunPlan("cpp",file,self.src,Tool(self.root/"gnu.exe","gnu"),action="build",compiler="cpp")
        calls = []
        def fake(argv, **props):
            calls.append((argv,props))
            artifact = Path(argv[argv.index("-o")+1])
            artifact.write_text("synthetic artifact, never execute this",encoding="utf-8")
            return Child()
        sessions = LocalSessions(spawn=fake)
        self.addCleanup(sessions.close_all)
        first=sessions.start_prepared_file(plan,output_root=self.settings)
        text,code=self.until_done(sessions,first["id"])
        self.assertEqual(code,0)
        self.assertIn("Resultado da compilação:",text)
        self.assertEqual(len(calls),1)
        self.assertFalse(calls[0][1]["shell"])
        self.assertTrue(Path(calls[0][0][-1]).is_file())
        second=sessions.start_prepared_file(plan,output_root=self.settings)
        self.assertEqual(self.until_done(sessions,second["id"])[1],0)
        self.assertNotEqual(calls[0][0][-1],calls[1][0][-1])
        self.assertEqual(len(list((self.settings/"Builds").glob("build-*/program.exe"))),2)

    def test_failed_build_cleans_only_new_private_dir(self):
        file = self.source("bad.cpp")
        plan = RunPlan("cpp",file,self.src,Tool(self.root/"gnu.exe","gnu"),action="release",compiler="cpp")
        previous = reserve_build_directory(self.settings)
        retained = previous/"program.exe"
        retained.touch()
        def fake(argv, **props):
            Path(argv[-1]).touch()
            return Child(2)
        sessions = LocalSessions(spawn=fake)
        self.addCleanup(sessions.close_all)
        r=sessions.start_prepared_file(plan,output_root=self.settings)
        self.assertEqual(self.until_done(sessions,r["id"])[1],2)
        self.assertTrue(retained.exists())
        self.assertEqual(list((self.settings/"Builds").iterdir()),[previous])

    def test_real_pdb_uses_interactive_existing_terminal(self):
        self.source("demo.py","value = 41\nprint(value + 1)\n")
        sessions = LocalSessions(resolve_executable=lambda _:Path(sys.executable),
                                 spawn_conpty=lambda *_:None)
        self.addCleanup(sessions.close_all)
        r=sessions.start_prepared_file(self.plan("demo.py","debug"))
        self.assertEqual((r["kind"],r["profile"]),("terminal","python-debug"))
        self.assertNotIn("python-debug",[p["id"] for p in sessions.profiles()])
        pending = sessions.poll(r["id"])
        end = monotonic()+7
        while monotonic()<end and "(Pdb)" not in "".join(x["text"] for x in pending["chunks"]):
            sleep(.02);pending=sessions.poll(r["id"])
        self.assertIn("(Pdb)","".join(x["text"] for x in pending["chunks"]))
        sessions.input(r["id"],"continue")
        text,code=self.until_done(sessions,r["id"])
        self.assertEqual(code,0)
        self.assertIn("42",text)

    def until_done(self, manager, key):
        cursor, chunks, end = 0,[],monotonic()+8
        while monotonic()<end:
            row = manager.poll(key,cursor)
            cursor = row["next_cursor"]
            chunks.extend(chunk["text"] for chunk in row["chunks"])
            if not row["running"] and not row["has_more"]:
                return "".join(chunks),row["exit_code"]
            sleep(.02)
        self.fail("The session did not finish.")
