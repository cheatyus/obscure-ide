from pathlib import Path
import tempfile
import unittest

from msbuild_game import GameConfiguration
from solution_startup import (StartupConfiguration, solution_build_configurations, solution_cxx_projects,
                              startup_projects)


_VC = "8BC9CEB8-8B4A-11D0-8D11-00A0C91BC942"
_APP = "11111111-1111-1111-1111-111111111111"
_LIB = "22222222-2222-2222-2222-222222222222"
_OTHER = "33333333-3333-3333-3333-333333333333"
_PAIR = StartupConfiguration("Debug", "x64", GameConfiguration("Debug", "x64"))


class StartupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "workspace"
        self.root.mkdir()
        self.app = self.vc("Jogo local/Jogo local.vcxproj")
        self.library = self.vc("lib/Lib.vcxproj", kind="StaticLibrary")

    def vc(self, name, kind="Application", pairs=(("Debug", "x64"), ("Release", "x64"))):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        manifest = ['<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003">']
        manifest.append('<ItemGroup Label="ProjectConfigurations">')
        manifest.extend(f'<ProjectConfiguration Include="{config}|{platform}"/>' for config,platform in pairs)
        manifest.append("</ItemGroup>")
        if kind:
            for config, platform in pairs:
                condition = f"'$(Configuration)|$(Platform)'=='{config}|{platform}'"
                manifest.append(f'<PropertyGroup Condition="{condition}"><ConfigurationType>{kind}</ConfigurationType></PropertyGroup>')
        manifest.append("</Project>")
        path.write_text("\n".join(manifest), encoding="utf-8")
        return path

    def classic(self, projects, pairs=("Debug|x64",), path="Game.sln", extras=()):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        paths, mappings = [], []
        for file, identifier, translations in projects:
            paths.extend((f'Project("{{{_VC}}}") = "Test", "{file}", "{{{identifier}}}"', "EndProject"))
            for solution, active, build in translations:
                mappings.append(f'{{{identifier}}}.{solution}.ActiveCfg = {active}')
                if build is not None:
                    mappings.append(f'{{{identifier}}}.{solution}.Build.0 = {build}')
        target.write_text("\n".join((
            "Microsoft Visual Studio Solution File, Format Version 12.00",
            *paths, "Global", " GlobalSection(SolutionConfigurationPlatforms) = preSolution",
            *(f"{pair} = {pair}" for pair in pairs), " EndGlobalSection",
            " GlobalSection(ProjectConfigurationPlatforms) = postSolution",
            *mappings, " EndGlobalSection", *extras, "EndGlobal",
        )), encoding="utf-8-sig")
        return target

    def slnx(self, text):
        path = self.root / "Game.slnx"
        path.write_text(text, encoding="utf-8")
        return path

    def test_classic_app_is_unique_when_library_precedes_it(self):
        pair = (("Debug|x64", "Debug|x64", "Debug|x64"),)
        path = self.classic([(r"lib\Lib.vcxproj", _LIB, pair), (r"Jogo local\Jogo local.vcxproj", _APP, pair)])
        candidates = startup_projects(path, self.root)
        self.assertEqual(solution_cxx_projects(path, self.root), (self.app,))
        self.assertEqual(candidates[0].configurations, (_PAIR,))
        self.assertFalse(candidates[0].preferred)

    def test_classic_uses_config_mapping_and_checks_build_participation(self):
        self.vc("Jogo local/Jogo local.vcxproj", pairs=(("Debug", "Win32"), ("Release", "x64")))
        path = self.classic([("Jogo local/Jogo local.vcxproj", _APP, (
            ("Debug|x86", "Debug|Win32", "Debug|Win32"),
            ("Release|x86", "Release|x64", None),
            ("Debug|x64", "Debug|Win32", "Release|x64"),
        ))], pairs=("Debug|x86", "Release|x86", "Debug|x64"))
        options = startup_projects(path, self.root)
        self.assertEqual(options[0].configurations, (
            StartupConfiguration("Debug", "x86", GameConfiguration("Debug", "Win32")),))

    def test_ambiguous_classic_returns_all_eligible_projects(self):
        other = self.vc("tools/Other.vcxproj")
        rows = (("Debug|x64", "Debug|x64", "Debug|x64"),)
        path = self.classic([("tools/Other.vcxproj", _OTHER, rows), ("Jogo local/Jogo local.vcxproj", _APP, rows)])
        candidates = startup_projects(path, self.root)
        self.assertEqual(tuple(p.project for p in candidates), (other, self.app))
        self.assertFalse(any(p.preferred for p in candidates))

    def test_slnx_shared_marker_and_logical_folder_are_honored(self):
        other = self.vc("tools/Other.vcxproj")
        path = self.slnx('''<Solution>
            <Configurations><Platform Name="x64"/></Configurations>
            <Folder Name="/Exemplos/"><Project Path="tools/Other.vcxproj"/></Folder>
            <Project Path="Jogo local/Jogo local.vcxproj" DefaultStartup="true"/>
            <Project Path="lib/Lib.vcxproj"/>
        </Solution>''')
        candidates = startup_projects(path, self.root)
        self.assertEqual({p.project for p in candidates}, {other, self.app})
        self.assertEqual([p.project for p in candidates if p.preferred], [self.app])
        self.assertEqual(candidates[0].configurations[0], _PAIR)

    def test_slnx_defaults_and_platform_overrides(self):
        simplest = self.slnx('<Solution><Project Path="Jogo local/Jogo local.vcxproj"/></Solution>')
        self.assertEqual(startup_projects(simplest, self.root)[0].configurations, (
            StartupConfiguration("Debug", "Any CPU", GameConfiguration("Debug", "x64")),
            StartupConfiguration("Release", "Any CPU", GameConfiguration("Release", "x64"))))
        self.vc("Jogo local/Jogo local.vcxproj", pairs=(("Debug", "Win32"), ("Release", "x64")))
        path = self.slnx('''<Solution>
            <Configurations><Platform Name="x86"/><Platform Name="x64"/></Configurations>
            <Project Path="Jogo local/Jogo local.vcxproj">
              <Platform Solution="Release|x86" Project="x64"/>
              <Build Solution="Release|x64" Project="false"/>
            </Project>
        </Solution>''')
        self.assertEqual(startup_projects(path, self.root)[0].configurations, (
            StartupConfiguration("Debug", "x86", GameConfiguration("Debug", "Win32")),
            StartupConfiguration("Release", "x86", GameConfiguration("Release", "x64"))))

    def test_slnx_does_not_substitute_a_different_project_for_preferred(self):
        for name, extra in (
            ("lib/Lib.vcxproj", ""),
            ("other/out.csproj", ""),
            ("../../outside.vcxproj", ""),
            ("tools/Other.vcxproj", ' DefaultStartup="true"'),
        ):
            with self.subTest(name=name):
                path = self.slnx(f'''<Solution><Project Path="{name}" DefaultStartup="true"/>
                     <Project Path="Jogo local/Jogo local.vcxproj"{extra}/></Solution>''')
                self.assertEqual(startup_projects(path, self.root), ())

    def test_slnx_shared_overrides_or_conflicting_rules_do_not_guess(self):
        for xml in ('''<Configurations><ProjectType Extension=".vcxproj">
                     <Platform Project="ARM64"/></ProjectType></Configurations>
                     <Project Path="Jogo local/Jogo local.vcxproj"/>''',
                    '''<Configurations><ProjectType><Build Project="false"/></ProjectType></Configurations>
                     <Project Path="Jogo local/Jogo local.vcxproj"/>''',
                    '''<Project Path="Jogo local/Jogo local.vcxproj">
                     <Platform Project="ARM64"/><Platform Project="x64"/></Project>'''):
            path = self.slnx("<Solution>"+xml+"</Solution>")
            self.assertEqual(startup_projects(path, self.root), ())

    def test_grant_limits_nested_relative_paths_and_ignores_user_startup(self):
        rows = (("Debug|x64", "Debug|x64", "Debug|x64"),)
        path = self.classic([(r"..\Jogo local\Jogo local.vcxproj", _APP, rows)],
                            path="solution/Game.sln")
        (path.parent / "Game.suo").write_bytes(b"fake unrelated personal settings")
        (path.parent / "Game.slnLaunch").write_text('[{"Path":"Outside.exe"}]')
        self.assertEqual(solution_cxx_projects(path, self.root), (self.app,))
        for escaped in (
            str(self.app), r"..\..\outside.vcxproj", r"C:relative.vcxproj",
            r"\\server\share\fake.vcxproj", r"..\Jogo local\Jogo local.vcxproj:extra",
        ):
            with self.subTest(escaped=escaped):
                path = self.classic([(escaped, _APP, rows)], path="solution/Game.sln")
                self.assertEqual(startup_projects(path, self.root), ())

    def test_refuses_symlink_members_and_solutions(self):
        folder = self.root/"link"
        try:
            folder.symlink_to(self.app.parent, target_is_directory=True)
        except OSError:
            self.skipTest("Directory links require permission.")
        path = self.slnx('<Solution><Project Path="link/Jogo local.vcxproj"/></Solution>')
        self.assertEqual(startup_projects(path, self.root), ())
        doc = self.root/"link/different.slnx"
        (self.app.parent/"different.slnx").write_text('<Solution><Project Path="Jogo local.vcxproj"/></Solution>')
        self.assertEqual(startup_projects(doc, self.root), ())

    def test_unknown_type_is_not_proven_application(self):
        self.vc("Jogo local/Jogo local.vcxproj", kind=None)
        path = self.slnx('<Solution><Project Path="Jogo local/Jogo local.vcxproj"/></Solution>')
        self.assertEqual(startup_projects(path, self.root), ())

    def test_solution_build_pairs_without_runnable_project_or_mapping_section(self):
        path = self.classic([], pairs=("Debug|x64", "Shipping QA|Any CPU", "Release|ARM64"))
        payload = path.read_text(encoding="utf-8-sig")
        payload = payload.replace(" GlobalSection(ProjectConfigurationPlatforms) = postSolution\n EndGlobalSection\n", "")
        path.write_text(payload, encoding="utf-8")
        self.assertEqual(solution_build_configurations(path, self.root), (
            ("Debug", "x64"), ("Shipping QA", "Any CPU"), ("Release", "ARM64")))
        self.assertEqual(startup_projects(path, self.root), ())

    def test_slnx_build_pairs_ignore_startup_and_member_type_rules(self):
        path = self.slnx('''<Solution>
            <Configurations>
              <BuildType Name="Debug"/><BuildType Name="Retail QA"/>
              <Platform Name="Win32"/><Platform Name="ARM64"/>
              <ProjectType><Build Project="false"/></ProjectType>
            </Configurations>
            <Project Path="../Other/Unsafe.vcxproj" DefaultStartup="true" />
        </Solution>''')
        self.assertEqual(solution_build_configurations(path, self.root), (
            ("Debug","Win32"), ("Debug","ARM64"), ("Retail QA","Win32"), ("Retail QA","ARM64")))
        self.assertEqual(startup_projects(path, self.root), ())
        simple = self.slnx('<Solution><Project Path="lib/Lib.vcxproj"/></Solution>')
        self.assertEqual(solution_build_configurations(simple, self.root), (
            ("Debug","Any CPU"), ("Release","Any CPU")))

    def test_invalid_or_unauthorized_solution_cannot_offer_build_pairs(self):
        path = self.slnx('<Solution><Configurations><Platform Name="x64"/><Platform Name="X64"/></Configurations></Solution>')
        self.assertEqual(solution_build_configurations(path, self.root), ())
        path = self.classic([], pairs=("Debug|x64","Debug|x64"))
        self.assertEqual(solution_build_configurations(path, self.root), ())
        outside = self.home/"Solution.slnx"
        outside.write_text("<Solution/>")
        self.assertEqual(solution_build_configurations(outside, self.root), ())

    def test_malformed_or_oversized_input_has_no_startup_choices(self):
        path = self.slnx('<!DOCTYPE x [<!ENTITY a "guess">]><Solution/>')
        self.assertEqual(startup_projects(path, self.root), ())
        path.write_bytes(b"x" * (1024 * 1024 + 1))
        self.assertEqual(startup_projects(path, self.root), ())
        path = self.root/"Invalid.sln"
        path.write_text(f'Project("{{{_VC}}}") = "Test", "Jogo local/Jogo local.vcxproj", "{{{_APP}}}"')
        self.assertEqual(startup_projects(path, self.root), ())
        rows = (("Debug|x64", "Debug|x64", "Debug|x64"),)
        dupe = self.classic([(r"Jogo local\Jogo local.vcxproj", _APP, rows), (r"lib\Lib.vcxproj", _APP, rows)])
        self.assertEqual(startup_projects(dupe, self.root), ())


if __name__ == "__main__":
    unittest.main()
