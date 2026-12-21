"""Synthetic local chat catalog tests. No user catalog or remote reads."""
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from chat_catalog import ChatCatalog, ChatCatalogError, MAX_ITEMS, MAX_TEXT_BYTES


class ChatCatalogTests(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory(prefix="obscure-catalog-fixture-")
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name)
        self.root = self.home / ".obscurecode"
        self.catalog = ChatCatalog(self.root)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode() if isinstance(text, str) else text)
        return path

    def assert_code(self, code, callback, *args):
        with self.assertRaises(ChatCatalogError) as raised:
            callback(*args)
        self.assertEqual(raised.exception.code, code)
        self.assertNotIn(str(self.home), str(raised.exception))

    def symlink(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError):
            self.skipTest("No symlink privilege available.")

    def test_default_location_and_empty_dont_write_or_scan_old_config(self):
        (self.home / ".config" / "obscure" / "skills").mkdir(parents=True)
        with patch("chat_catalog.Path.home", return_value=self.home):
            chat = ChatCatalog()
            self.assertEqual(chat.directory, self.root)
            self.assertEqual(chat.items("skills"), [])
            self.assertEqual(chat.items("agents"), [])
        self.assertFalse(self.root.exists())
        self.assert_code("invalid_kind", self.catalog.items, "../../other")

    def test_discover_more_than_200_nested_skills_with_stable_opaque_ids(self):
        self.write("skills/SKILL.md", "---\nname: Entry point\n---\nLocal content")
        for index in range(232):
            self.write(f"skills/pack-{index:03d}/SKILL.md",
                       f"---\nname: Skill {index:03d}\ndescription: Category\n---\nDO NOT EXPOSE FULL BODY {index}")
        entries = self.catalog.items("skills")
        self.assertEqual(len(entries), 233)
        self.assertEqual(len({entry["id"] for entry in entries}), 233)
        self.assertTrue(all(re.fullmatch(r"skill-local-[a-f0-9]{24}", item["id"]) for item in entries))
        self.assertTrue(all(set(item) == {"id", "label", "description"} for item in entries))
        self.assertNotIn("EXPOSE FULL BODY", repr(entries))
        self.assertEqual(entries, ChatCatalog(self.root).items("skills"))
        selected = next(item for item in entries if item["label"] == "Skill 220")
        loaded = self.catalog.load("skills", selected["id"])
        self.assertEqual(loaded["description"], "Category")
        self.assertIn("FULL BODY 220", loaded["text"])

    def test_agent_manifest_direct_markdown_and_metadata_rules(self):
        self.write("agents/front.md", "\ufeff---\nname: 'Revisão d''obra'\ndescription: >-\n  First part\n  second part\nmodel: admin-only\n---\nAgent instructions")
        self.write("agents/packs/sub/AGENT.md", "# Package Runner\nExample")
        self.write("agents/no-header.md", "Plain prompt")
        self.write("agents/GEMINI.md", "# AGENTS.md — Projeto\nRules")
        self.write("agents/V.md", "Agent body " + ("x" * (80 * 1024)))
        self.write("agents/README.md", "# No")
        self.write("agents/packs/sub/references/AGENT.md", "# Ignore nested references")
        self.write("agents/packs/sub/run.cmd", "do not run")
        self.write("skills/tool/references/README.md", "do not read")
        self.write("skills/tool/SKILL.md", "# Tool\nExample")
        rows = self.catalog.items("agents")
        self.assertEqual({r["label"] for r in rows}, {"Package Runner", "Revisão d'obra", "no-header", "GEMINI", "V"})
        self.assertTrue(all(re.fullmatch(r"agent-local-[a-f0-9]{24}", item["id"]) for item in rows))
        selected = next(x for x in rows if x["label"] == "Revisão d'obra")
        self.assertEqual(selected["description"], "First part second part")
        self.assertNotIn("model", selected)
        self.assertTrue(self.catalog.load("agents", selected["id"])["text"].endswith("Agent instructions"))
        self.assert_code("not_found", self.catalog.load, "skills", selected["id"])
        self.assertEqual([row["label"] for row in self.catalog.items("skills")], ["Tool"])

    def test_body_is_strict_utf8_at_selection_only_and_max_size_is_bounded(self):
        self.write("skills/valid/SKILL.md", "# Good\r\n" + "x" * (MAX_TEXT_BYTES - 8))
        self.write("skills/with-nul-byte/SKILL.md", b"\x00a")
        self.write("skills/big/SKILL.md", b"x" * (MAX_TEXT_BYTES + 1))
        invalid_later = self.write("skills/invalid/SKILL.md", b"# Invalid\n" + b"x" * 4200 + b"\xff")
        rows = self.catalog.items("skills")
        self.assertEqual({row["label"] for row in rows}, {"Good", "Invalid"})
        row = next(r for r in rows if r["label"] == "Invalid")
        self.assert_code("invalid_text", self.catalog.load, "skills", row["id"])
        invalid_later.write_bytes(b"# Fixed\nThis is now valid")
        self.assertEqual(self.catalog.load("skills", row["id"])["label"], "Fixed")
        invalid_later.write_bytes(b" " * 100)
        self.assert_code("invalid_text", self.catalog.load, "skills", row["id"])

    def test_item_id_cannot_select_paths_and_renamed_files_are_not_read(self):
        existing = self.write("agents/chosen.md", "# Approved")
        self.write("agents/unrelated.md", "# Other")
        self.assert_code("not_found", self.catalog.load, "agents", "../private.md")
        self.assert_code("not_found", self.catalog.load, "agents", str(existing))
        row = next(r for r in self.catalog.items("agents") if r["label"] == "chosen")
        existing.rename(existing.with_name("renamed.md"))
        self.assert_code("not_found", self.catalog.load, "agents", row["id"])
        self.assertNotIn(row["id"], [r["id"] for r in self.catalog.items("agents")])

    def test_reparse_or_symlink_dir_and_file_are_never_included(self):
        original = self.write("skills/valid/SKILL.md", "Approved")
        external = self.home / "external"
        external.mkdir()
        foreign = external / "SKILL.md"
        foreign.write_text("not approved")
        (self.root / "skills" / "filelink").mkdir()
        self.symlink(self.root / "skills" / "filelink" / "SKILL.md", foreign)
        self.symlink(self.root / "skills" / "dirlink", external, True)
        rows = self.catalog.items("skills")
        self.assertEqual([r["label"] for r in rows], ["valid"])
        original.unlink()
        self.symlink(original, foreign)
        self.assert_code("not_found", self.catalog.load, "skills", rows[0]["id"])

    def test_symlink_ancestor_of_configured_root_not_followed(self):
        self.write("skills/valid/SKILL.md", "Approved")
        alias = self.home / "alias"
        self.symlink(alias, self.root, True)
        self.assertEqual(ChatCatalog(alias).items("skills"), [])

    @unittest.skipUnless(os.name == "nt", "Windows junction fixture")
    def test_windows_junction_is_not_listed_and_cannot_replace_selected_package(self):
        import _winapi

        external = self.home / "outside"
        external.mkdir()
        (external / "SKILL.md").write_text("Outside data.", encoding="utf-8")
        original = self.write("skills/selected/SKILL.md", "Original.")
        ordinary_link = original.parent.with_name("junction")
        _winapi.CreateJunction(str(external), str(ordinary_link))
        self.addCleanup(ordinary_link.rmdir)
        row, = self.catalog.items("skills")
        self.assertEqual(row["label"], "selected")
        original.parent.rename(original.parent.with_name("former"))
        _winapi.CreateJunction(str(external), str(original.parent))
        self.addCleanup(original.parent.rmdir)
        self.assert_code("not_found", self.catalog.load, "skills", row["id"])

    def test_hardlinked_file_is_not_read(self):
        original = self.write("skills/valid/SKILL.md", "Approved")
        target = self.home / "another-name.md"
        try:
            os.link(original, target)
        except (OSError, NotImplementedError):
            self.skipTest("The fixture filesystem does not support hard links.")
        self.assertEqual(self.catalog.items("skills"), [])

    def test_sort_budget_and_previews_never_open_nonmanifest_files(self):
        with patch("chat_catalog.MAX_ITEMS", 4), patch("chat_catalog._MAX_DEPTH", 2):
            self.write("skills/two/deep/SKILL.md", "# Deep")
            self.write("skills/too/deep/pack/SKILL.md", "# Too deep")
            self.write("skills/01/SKILL.md", "# Alpha")
            self.write("skills/01/references/SKILL.md", "# Secondary inside a package")
            self.write("skills/02/SKILL.md", "# Beta")
            self.write("skills/03/SKILL.md", "# Gamma")
            self.write("skills/04/SKILL.md", "# Omitted due to budget")
            self.write("skills/script.py", "do not read")
            self.assertEqual(len(self.catalog.items("skills")), 4)
        choices = [row["label"] for row in self.catalog.items("skills")]
        self.assertNotIn("Secondary inside a package", choices)
        self.assertNotIn("script", choices)
        self.assertGreaterEqual(MAX_ITEMS, 200)

    def test_invalid_metadata_cannot_inject_display_controls_or_services(self):
        self.write("agents/odd.md", "---\nname: 'Name\x1b\u202e tail'\ndescription: Good\nhooks: evil\n---\nTry this.")
        row, = self.catalog.items("agents")
        self.assertEqual(row["label"], "Name tail")
        self.assertEqual(row["description"], "Good")
        self.assertEqual(set(row), {"id", "label", "description"})


if __name__ == "__main__":
    unittest.main()
