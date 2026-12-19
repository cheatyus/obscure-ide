import json
from pathlib import Path
from struct import pack_into
import tempfile
import unittest

from msbuild_game import (
    PROBE_MANIFEST, GameConfiguration, game_configurations, plan_game_build,
    plan_property_probe, same_verified_game, snapshot_game_target,
    verify_game_build, verify_property_probe,
)


class MSBuildGameTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.engine = self.root / "Visual Studio" / "MSBuild.exe"
        self.engine.parent.mkdir()
        self.engine.write_bytes(b"test identity, never executed")
        self.private = self.root / "App Private"
        self.private.mkdir()
        self.probe_dir = self.private / "probe-9"
        self.probe_dir.mkdir()
        (self.probe_dir / "ObscureProbe.proj").write_bytes(PROBE_MANIFEST)
        self.probe = plan_property_probe(self.engine, scratch=self.probe_dir, private_root=self.private)
        self.probe.report.write_text(json.dumps(dict(Properties={
            "ObscureProbe": "ObscureTargetProperties", "MSBuildProjectName": "ObscureProbe"})))
        self.capability = verify_property_probe(self.probe, exit_code=0)
        self.assertIsNotNone(self.capability)
        self.workspace = self.root / "Jogos"
        self.workspace.mkdir()
        self.project = self.workspace / "Jogo local.vcxproj"
        self.project.write_text('''<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003">
<ItemGroup Label="ProjectConfigurations">
  <ProjectConfiguration Include="Debug|x64" />
  <ProjectConfiguration Include="Release|x64" />
  <ProjectConfiguration Include="Release|Win32" />
  <ProjectConfiguration Include="Release|$(Platform)" />
  <ProjectConfiguration Include="Debug|ARM64" Condition="'$(Exists)'!=''"/>
  <ProjectConfiguration Include="Debug|x64" />
</ItemGroup>
</Project>''', encoding="utf-8")
        self.scratch = self.private / "build-1"
        self.scratch.mkdir()
        self.config = GameConfiguration("Release", "x64")
        self.target = self.workspace / "Release x64" / "Jogo local.exe"

    def plan(self, config=None):
        return plan_game_build(self.project, self.workspace, config or self.config,
                               capability=self.capability, scratch=self.scratch, private_root=self.private)

    def report(self, path, target=None, **overrides):
        t = self.target if target is None else target
        props = dict(Configuration="Release", Platform="x64", ConfigurationType="Application",
                     TargetPath=str(t), TargetDir=str(t.parent), TargetFileName=t.name)
        path.write_text(json.dumps({"Properties": props | overrides}, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def image(path, *, variant=b"build-1", machine=0x8664, dll=False):
        header = bytearray(96)
        header[:2] = b"MZ"
        pack_into("<I", header, 60, 64)
        header[64:68] = b"PE\0\0"
        pack_into("<H", header, 68, machine)
        pack_into("<HHH", header, 84, 8, 0x2002 if dll else 2, 0x10B if machine == 0x14c else 0x20B)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(header) + variant)

    def test_probe_actual_json_only_for_exact_installed_binary(self):
        self.assertEqual(self.probe.argv[:2], (str(self.engine), str(self.probe_dir / "ObscureProbe.proj")))
        self.assertIn("-noAutoResponse", self.probe.argv)
        self.assertNotIn("-target:Build", self.probe.argv)
        self.assertIsNone(verify_property_probe(self.probe, exit_code=1))
        self.probe.report.write_text('{"Properties":{"ObscureProbe":"unexpected"}}')
        self.assertIsNone(verify_property_probe(self.probe, exit_code=0))
        self.engine.write_bytes(b"another engine identity")
        with self.assertRaises(ValueError):
            self.plan()

    def test_probe_refuses_imported_xml_or_preexisting_json(self):
        (self.probe_dir / "ObscureProbe.proj").write_text('<Project Sdk="Other"/>')
        self.probe.report.unlink()
        with self.assertRaises(ValueError):
            plan_property_probe(self.engine, scratch=self.probe_dir, private_root=self.private)
        (self.probe_dir / "ObscureProbe.proj").write_bytes(PROBE_MANIFEST)
        self.probe.report.write_text("{}")
        with self.assertRaises(ValueError):
            plan_property_probe(self.engine, scratch=self.probe_dir, private_root=self.private)

    def test_config_choices_and_fixed_argv_no_implicit_launch_restore_or_clean(self):
        self.assertEqual(game_configurations(self.project, self.workspace), (
            GameConfiguration("Debug", "x64"), GameConfiguration("Release", "Win32"), self.config))
        plan = self.plan()
        self.assertEqual(plan.evaluate[:7], (str(self.engine), str(self.project), "-nologo", "-noAutoResponse",
                                            "-nodeReuse:false", "-property:Configuration=Release",
                                            "-property:Platform=x64"))
        self.assertIn("-target:Build", plan.build)
        self.assertNotIn("-target:Build", plan.evaluate)
        self.assertFalse(any(arg.casefold().startswith(("-restore", "-target:rebuild", "-target:run"))
                             for arg in plan.build))
        self.assertEqual(plan.evaluate[-1], "-getResultOutputFile:" + str(plan.before_report))
        self.assertEqual(plan.build[-1], "-getResultOutputFile:" + str(plan.after_report))
        for bad in (GameConfiguration("Debug;Run=true", "x64"), GameConfiguration("Debug", "ARM64"),
                    GameConfiguration("Release", "Win32 -restore"), GameConfiguration("Other", "x64")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.plan(bad)

    def test_solution_and_external_projects_not_candidates(self):
        for item in (self.workspace / "Example.sln", self.workspace / "Demo.csproj", self.root / "Other.vcxproj"):
            item.write_bytes(self.project.read_bytes())
            self.assertEqual(game_configurations(item, self.workspace), ())
        self.project.write_text('<?xml version="1.0"?><!DOCTYPE Project [<!ENTITY x "X">]><Project/>')
        self.assertEqual(game_configurations(self.project, self.workspace), ())

    def test_managed_private_result_paths_must_be_fresh_and_separate(self):
        plan = self.plan()
        plan.after_report.write_text("{}")
        with self.assertRaises(ValueError):
            self.plan()
        with self.assertRaises(ValueError):
            plan_game_build(self.project, self.workspace, self.config, capability=self.capability,
                            scratch=self.workspace, private_root=self.root)

    def test_successful_new_target_then_fingerprint_change_before_start(self):
        plan = self.plan()
        self.report(plan.before_report)
        baseline = snapshot_game_target(plan)
        self.assertIsNotNone(baseline)
        self.assertIsNone(baseline.artifact)
        self.image(self.target)
        self.report(plan.after_report)
        game = verify_game_build(plan, baseline, exit_code=0)
        self.assertIsNotNone(game)
        self.assertEqual(game.path, self.target)
        self.assertTrue(game.newly_built)
        self.assertTrue(same_verified_game(plan, game))
        self.image(self.target, variant=b"changed before start")
        self.assertFalse(same_verified_game(plan, game))

    def test_incremental_noop_only_for_exact_preapproved_identity(self):
        plan = self.plan()
        self.image(self.target)
        self.report(plan.before_report)
        baseline = snapshot_game_target(plan)
        self.report(plan.after_report)
        self.assertIsNone(verify_game_build(plan, baseline, exit_code=0))
        self.assertIsNone(verify_game_build(plan, baseline, exit_code=1, approved_existing=baseline.artifact))
        game = verify_game_build(plan, baseline, exit_code=0, approved_existing=baseline.artifact)
        self.assertIsNotNone(game)
        self.assertFalse(game.newly_built)
        self.image(self.target, variant=b"new successful build")
        self.assertTrue(verify_game_build(plan, baseline, exit_code=0).newly_built)

    def test_rejects_wrong_config_output_pe_architecture_or_path(self):
        plan = self.plan()
        self.report(plan.before_report)
        baseline = snapshot_game_target(plan)
        self.image(self.target)
        for overrides in (dict(Configuration="Debug"), dict(Platform="Win32"), dict(ConfigurationType="DynamicLibrary"),
                          dict(TargetPath="../Jogo.exe"), dict(TargetDir=str(self.root)),
                          dict(TargetFileName="Jogo local.exe:stream"),
                          dict(TargetPath=r"\\network\share\other.exe"),
                          dict(TargetPath=r"\\?\C:\Other\program.exe")):  # Not local-granted paths.
            with self.subTest(overrides=overrides):
                self.report(plan.after_report, **overrides)
                self.assertIsNone(verify_game_build(plan, baseline, exit_code=0))
        for target in (self.target.with_name("Neighbor.exe"), self.root / "Outside.exe"):
            self.image(target)
            self.report(plan.after_report, target=target)
            self.assertIsNone(verify_game_build(plan, baseline, exit_code=0))
        self.report(plan.after_report)
        self.image(self.target, dll=True)
        self.assertIsNone(verify_game_build(plan, baseline, exit_code=0))
        self.image(self.target, machine=0x14c)
        self.assertIsNone(verify_game_build(plan, baseline, exit_code=0))

    def test_duplicate_and_oversize_or_missing_evidence_never_launch(self):
        plan = self.plan()
        self.report(plan.before_report)
        baseline = snapshot_game_target(plan)
        self.image(self.target)
        self.assertIsNone(verify_game_build(plan, baseline, exit_code=0))
        for invalid in ('{"Properties": {}, "Properties": {}}', "{" * (512 * 1024 + 1), "[]", "plain text"):
            plan.after_report.write_text(invalid)
            self.assertIsNone(verify_game_build(plan, baseline, exit_code=0))

    def test_reparse_point_even_under_grant_is_rejected(self):
        outside = self.root / "Other result"
        outside.mkdir()
        link = self.target.parent
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Directory links require permission.")
        plan = self.plan()
        self.report(plan.before_report)
        self.assertIsNone(snapshot_game_target(plan))


if __name__ == "__main__":
    unittest.main()
