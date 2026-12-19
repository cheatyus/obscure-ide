import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import msbuild_run as runner


class MSBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.dotnet = self.file("Program Files/dotnet/dotnet.exe")
        self.instance = self.root / "VS2022"
        self.native = self.file("VS2022/MSBuild/Current/Bin/amd64/MSBuild.exe")

    def file(self, name, content=""):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def test_visual_studio_uses_build_only_for_every_supported_suffix(self):
        with patch.object(runner, "find_visual_studio_msbuild", return_value=self.native):
            for suffix in runner.MSBUILD_SUFFIXES:
                p = self.file("Meu projeto & exemplo" + suffix.upper())
                argv = runner.msbuild_command(p, dotnet=self.dotnet)
                self.assertEqual(argv, (str(self.native), str(p), "-target:Build", "-nologo",
                                        "-noAutoResponse", "-nodeReuse:false"))
                self.assertFalse(any("restore" in arg.lower() for arg in argv))
            self.assertIsNone(runner.msbuild_command(self.file("Client.exe")))

    def test_explicit_configuration_selects_only_a_build_for_each_host(self):
        project = self.file("Subdirectory/Projeto Espaço.csproj", '<Project Sdk="Microsoft.NET.Sdk"/>')
        for engine, prefix in ((self.native, (str(self.native),)), (None, (str(self.dotnet), "msbuild"))):
            with patch.object(runner, "find_visual_studio_msbuild", return_value=engine):
                for config in (None, "Debug", "Release"):
                    with self.subTest(engine=engine, configuration=config):
                        expected = prefix + (str(project), "-target:Build", "-nologo",
                                             "-noAutoResponse", "-nodeReuse:false")
                        if config is not None:
                            expected += ("-property:Configuration=" + config,)
                        self.assertEqual(runner.msbuild_command(project, dotnet=self.dotnet,
                                                                configuration=config), expected)

    def test_configuration_rejects_unknown_values_before_discovery(self):
        project = self.file("Project.sln")
        with patch.object(runner, "find_visual_studio_msbuild", side_effect=AssertionError("unexpected probe")):
            for config in ("Custom", "debug", "", "Release;AppendRuntimeIdentifierToOutputPath=false",
                           "Release -restore", "-target:Run", "Release\n-target:Restore", 0, ["Release"]):
                with self.subTest(config=config), self.assertRaises(ValueError):
                    runner.msbuild_command(project, configuration=config)

    def test_release_keeps_sdk_and_project_applicability(self):
        with patch.object(runner, "find_visual_studio_msbuild", return_value=None):
            manifest = self.file("Native.vcxproj", '<Project Sdk="Microsoft.NET.Sdk"/>')
            self.assertIsNone(runner.msbuild_command(manifest, dotnet=self.dotnet, configuration="Release"))
            valid = self.file("Program.csproj", '<Project Sdk="Microsoft.NET.Sdk"/>')
            self.assertIsNone(runner.msbuild_command(valid, configuration="Release"))

    def test_dotnet_requires_sdk_managed_project(self):
        with patch.object(runner, "find_visual_studio_msbuild", return_value=None):
            for suffix in runner.MANAGED:
                p = self.file("src/Code"+suffix, '<Project Sdk="Microsoft.NET.Sdk"/>')
                argv = runner.msbuild_command(p, dotnet=self.dotnet)
                self.assertEqual(argv[:3], (str(self.dotnet), "msbuild", str(p)))
                self.assertIsNone(runner.msbuild_command(p))
            self.assertIsNotNone(runner.msbuild_command(self.file("F.fsproj",
                '<Project><Sdk Name="Microsoft.NET.Sdk"/></Project>'), dotnet=self.dotnet))
            for p in (self.file("VC.vcxproj", '<Project Sdk="Microsoft.NET.Sdk"/>'),
                      self.file("Old.csproj", '<Project ToolsVersion="4.0"/>'),
                      self.file("Large.csproj", "a" * (runner._MAX_MANIFEST + 1)),
                      self.file("Invalid.csproj", "<!-broken>"),
                      self.file("Other.csproj", '<!DOCTYPE x><Project Sdk="test"/>')):
                self.assertIsNone(runner.msbuild_command(p, dotnet=self.dotnet))

    def test_only_managed_members_use_dotnet_fallback_without_reading_referenced_projects(self):
        folder = 'Project("{2150E333-8FDC-42A3-9474-1A3956D46DE8}") = "Grouping", "Grouping", "{A}"'
        def line(name):
            return f'Project("{{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}}") = "p", "{name}", "{{B}}"'
        with patch.object(runner, "find_visual_studio_msbuild", return_value=None):
            for file, content, ok in (
                ("managed.sln", folder+"\n"+line(r"proj\p.csproj"), True),
                ("mixed.sln", line("p.csproj")+"\n"+line("n.vcxproj"), False),
                ("empty.sln", folder, False),
                ("invalid.sln", "Project(oops)", False),
                ("managed.slnx", '<Solution><Folder><Project Path="X.fsproj"/></Folder></Solution>', True),
                ("mixed.slnx", '<Solution><Project Path="p.csproj"/><Project Path="x.vcxproj"/></Solution>', False)):
                with self.subTest(file=file):
                    p = self.file(file, content)
                    self.assertEqual(bool(runner.msbuild_command(p, dotnet=self.dotnet)), ok)

    def test_vswhere_only_installed_locator_or_standard_layout_no_path_or_cwd(self):
        roots = (self.root / "Program Files",)
        fake = self.file("workspace/vswhere.exe")
        with patch.dict("os.environ", {"PATH": str(fake.parent)}):
            no_query = MagicMock(side_effect=AssertionError("unexpected query"))
            self.assertIsNone(runner._find_installation(runner.MSBUILD_COMPONENT, roots, no_query))
        installed = self.file("Program Files/Microsoft Visual Studio/Installer/vswhere.exe")
        query = MagicMock(return_value=self.instance)
        self.assertEqual(runner._find_installation(runner.MSBUILD_COMPONENT, roots, query), self.instance)
        query.assert_called_once_with(installed, runner.MSBUILD_COMPONENT)
        self.assertIsNone(runner._find_installation(runner.VC_COMPONENT, roots, query))
        self.file("VS2022/Common7/Tools/VsDevCmd.bat")
        self.file("VS2022/VC/Auxiliary/Build/Microsoft.VCToolsVersion.default.txt")
        self.assertEqual(runner._find_installation(runner.VC_COMPONENT, roots, query), self.instance)
        rel = "Program Files/Microsoft Visual Studio/2022/BuildTools"
        self.file(rel + "/MSBuild/Current/Bin/MSBuild.exe")
        self.assertEqual(runner._find_installation(runner.MSBUILD_COMPONENT, roots, lambda *_: None), self.root / rel)

    def test_locator_bounds_and_single_absolute_output(self):
        locator = self.file("Installer/vswhere.exe")
        command = [str(locator), "-latest", "-products", "*", "-requires", runner.MSBUILD_COMPONENT,
                   "-property", "installationPath", "-utf8"]
        for raw, expected in ((str(self.instance).encode()+b"\r\n", self.instance),
                              (b"." , None), (b"\x00\xff", None), (b"x" * 5000, None),
                              ((str(self.instance)+"\nother").encode(), None)):
            with self.subTest(raw=raw[:15]), patch.object(runner.subprocess, "Popen") as spawn:
                proc = spawn.return_value.__enter__.return_value
                proc.wait.return_value, proc.stdout = 0, io.BytesIO(raw)
                self.assertEqual(runner._vswhere(locator, runner.MSBUILD_COMPONENT), expected)
                self.assertEqual(spawn.call_args.args[0], command)
                self.assertEqual(spawn.call_args.kwargs["cwd"], locator.parent)
                self.assertIs(spawn.call_args.kwargs["shell"], False)
                self.assertNotIn("PATH", spawn.call_args.kwargs["env"])
        with patch.object(runner.subprocess, "Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            proc.wait.side_effect = (subprocess.TimeoutExpired(command, 1.5), 0)
            self.assertIsNone(runner._vswhere(locator, runner.MSBUILD_COMPONENT))
            proc.kill.assert_called_once()

    def test_linked_toolchain_or_project_is_rejected(self):
        bad = self.root / "via-link"
        try:
            bad.symlink_to(self.instance, target_is_directory=True)
        except OSError:
            self.skipTest("directory links require permission here")
        self.assertFalse(runner._has_component(bad, runner.MSBUILD_COMPONENT))
        self.file("VS2022/Hello.csproj", '<Project Sdk="Microsoft.NET.Sdk"/>')
        with patch.object(runner, "find_visual_studio_msbuild", return_value=self.native):
            self.assertIsNone(runner.msbuild_command(bad / "Hello.csproj"))

    def test_relative_project_or_non_dotnet_host_rejected(self):
        with patch.object(runner, "find_visual_studio_msbuild", return_value=None):
            self.assertIsNone(runner.msbuild_command(Path("app.csproj"), dotnet=self.dotnet))
            p = self.file("Local.csproj", '<Project Sdk="Microsoft.NET.Sdk"/>')
            self.assertIsNone(runner.msbuild_command(p, dotnet=self.file("workspace/local.exe")))


if __name__ == "__main__":
    unittest.main()
