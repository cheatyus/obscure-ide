from __future__ import annotations

import errno
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bridge import Api, NativeFiles
from file_actions import recoverable_move, validate_filename


class Pickers:
    folder = ()
    files = ()
    def pick_folder(self): return self.folder
    def pick_files(self): return self.files


class ScopedActionsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.workspace = self.base/"workspace"
        self.workspace.mkdir()
        self.pickers = Pickers()
        self.pickers.folder = (self.workspace,)
        self.native = NativeFiles(self.pickers, self.base/"settings")
        self.api = Api(self.native)
        self.root = self.api.choose_folder()["data"]["id"]

    def children(self, handle):
        return {v["name"]: v for v in self.api.list_folder(handle)["data"]["items"]}

    def fixture(self):
        parent = self.workspace/"parent"
        nested = parent/"sub"
        nested.mkdir(parents=True)
        file = nested/"file.txt"
        file.write_text("fixture")
        a = self.children(self.root)["parent"]
        b = self.children(a["id"])["sub"]
        c = self.children(b["id"])["file.txt"]
        return a,b,c,file

    def test_workspace_breadcrumbs_and_direct_paths_are_separate(self):
        a,b,c,f = self.fixture()
        self.assertEqual(c["ancestors"], [{k:a[k] for k in ("id","kind","name")},
                                          {k:b[k] for k in ("id","kind","name")}])
        self.assertEqual(b["ancestors"], [{k:a[k] for k in ("id","kind","name")}])
        self.pickers.files = (f,)
        direct = self.api.choose_files()["data"][0]
        self.assertNotIn("ancestors", direct)
        self.assertEqual(direct["id"], c["id"])

    def test_renaming_folder_rebases_subtree_grants(self):
        a,b,c,f = self.fixture()
        doc = self.api.read_file(c["id"])["data"]
        self.assertEqual(doc["text"], "fixture")
        moved = self.api.rename_entry(a["id"], "pasta nova")["data"]
        self.assertEqual(moved["id"], a["id"])
        self.assertFalse(f.exists())
        fresh = self.children(b["id"])["file.txt"]
        self.assertEqual(fresh["id"], c["id"])
        self.assertEqual(fresh["ancestors"][0]["name"], "pasta nova")
        self.assertTrue(self.api.save_file(c["id"], "new")["ok"])
        self.assertEqual((self.workspace/"pasta nova"/"sub"/"file.txt").read_text(), "new")

    def test_target_exists_and_invalid_names_fail_closed(self):
        pa=self.workspace/"A.txt"
        pb=self.workspace/"B.txt"
        pa.write_text("a")
        pb.write_text("b")
        ident=self.children(self.root)["A.txt"]["id"]
        self.assertFalse(self.api.rename_entry(ident,"B.txt")["ok"])
        for name in ("..","../bad","CON.txt","aux","lpt³","com1   .cfg",
                     "tail. ","x:y","a\n.txt","X/","nice\\sub"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_filename(name)
        self.assertEqual((pa.read_text(),pb.read_text()),("a","b"))

    def test_root_not_renamed_or_trashed(self):
        self.assertFalse(self.api.rename_entry(self.root,"moved")["ok"])
        self.assertFalse(self.api.trash_entry(self.root)["ok"])
        self.assertTrue(self.workspace.exists())

    def test_deleted_directory_is_intact_and_recoverable(self):
        a,b,c,f = self.fixture()
        self.assertEqual(self.api.trash_entry(a["id"]),{"ok":True,"data":{"trashed":True}})
        self.assertFalse(f.exists())
        for token in (a["id"],b["id"]):
            self.assertFalse(self.api.list_folder(token)["ok"])
        self.assertFalse(self.api.read_file(c["id"])["ok"])
        record = next((self.base/"settings"/"Recovery").iterdir())
        manifest = json.loads((record/"restore.json").read_text("utf-8"))
        self.assertEqual(Path(manifest["original_path"]),self.workspace/"parent")
        self.assertEqual((record/manifest["stored_path"]/"sub"/"file.txt").read_text(),"fixture")

    def test_move_error_keeps_original_intact(self):
        a,b,c,f = self.fixture()
        with patch("file_actions.rename_no_replace",side_effect=OSError(errno.EXDEV,"cross volume")):
            with self.assertRaisesRegex(ValueError,"outro disco"):
                recoverable_move(f,self.base/"recovery","file")
        self.assertTrue(f.exists())
        self.assertTrue(self.api.read_file(c["id"])["ok"])

    def test_existing_directory_collision_leaves_both_unchanged(self):
        a,b,c,f = self.fixture()
        (self.workspace/"existing").mkdir()
        self.assertFalse(self.api.rename_entry(a["id"],"existing")["ok"])
        self.assertTrue(f.exists())
        self.assertTrue((self.workspace/"existing").is_dir())
