from __future__ import annotations

import errno
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bridge import Api, NativeFiles
from file_actions import rename_no_replace
from workspaces import WORKSPACE_FORMAT


class Dialogs:
    folders = files = workspace = destination = ()
    approved = True
    def pick_folder(self): return self.folders
    def pick_files(self): return self.files
    def pick_workspace(self): return self.workspace
    def pick_save(self, suggested): return self.destination
    def confirm(self, title, body): return self.approved


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.parent = Path(tmp.name)
        self.one = self.parent / "one"
        self.two = self.parent / "two"
        self.one.mkdir()
        self.two.mkdir()
        self.dialogs = Dialogs()
        self.host = NativeFiles(self.dialogs,self.parent/"settings")
        self.api = Api(self.host)
        self.dialogs.folders = (self.one,)
        self.one_id = self.api.choose_folder()["data"]["id"]

    def add_other(self):
        self.dialogs.folders = (self.two,)
        return self.api.add_workspace_folder()["data"]["id"]

    def root_ids(self):
        return [item["id"] for item in self.api.workspace_roots()["data"]]

    def new(self, parent, name, kind="file"):
        result=self.api.create_entry(parent,name,kind)
        self.assertTrue(result["ok"],result)
        return result["data"]

    def test_new_items_no_overwrite_or_escape(self):
        folder=self.new(self.one_id,"demo","dir")
        first=self.new(folder["id"],".env")
        self.assertTrue((self.one/"demo"/".env").is_file())
        (self.one/"demo"/".env").write_text("keep bytes")
        self.assertFalse(self.api.create_entry(folder["id"],".env","file")["ok"])
        self.assertFalse(self.api.create_entry(folder["id"],"../out","file")["ok"])
        self.assertFalse(self.api.create_entry(str(self.one),"bad","file")["ok"])
        self.assertEqual((self.one/"demo"/".env").read_text(),"keep bytes")
        paths=self.api.entry_paths(first["id"])["data"]
        self.assertEqual(Path(paths["relative"]),Path("demo/.env"))
        self.assertEqual(Path(paths["absolute"]),self.one/"demo"/".env")

    def test_multiroot_clipboard_preserves_move_handle(self):
        two_id=self.add_other()
        item=self.new(self.one_id,"code.txt")
        token=item["id"]
        self.assertTrue(self.api.read_file(token)["ok"])
        self.assertTrue(self.api.save_file(token,"sample")["ok"])
        self.assertTrue(self.api.copy_entries([token],False)["ok"])
        copied=self.api.paste_entries(two_id)["data"][0]
        self.assertNotEqual(copied["id"],token)
        self.assertEqual((self.one/"code.txt").read_text(),"sample")
        self.assertEqual((self.two/"code.txt").read_text(),"sample")
        self.assertFalse(self.api.paste_entries(two_id)["ok"])
        target=self.new(two_id,"sub","dir")
        self.assertTrue(self.api.copy_entries([token],True)["ok"])
        moved=self.api.paste_entries(target["id"])["data"][0]
        self.assertEqual(moved["id"],token)
        self.assertFalse((self.one/"code.txt").exists())
        self.assertEqual((self.two/"sub"/"code.txt").read_text(),"sample")
        self.assertEqual(moved["ancestors"][0]["id"],target["id"])
        self.assertEqual([x["action"] for x in self.api.timeline(token)["data"]],["move","save","create"])

    def test_explorer_move_keeps_open_handles_and_clipboard(self):
        dest = self.new(self.add_other(), "assets", "dir")
        item = self.new(self.one_id, "main.txt")
        token = item["id"]
        self.assertTrue(self.api.read_file(token)["ok"])
        self.assertTrue(self.api.save_file(token, "before move")["ok"])
        keep = self.new(self.one_id, "clipboard.txt")
        self.assertTrue(self.api.copy_entries([keep["id"]], True)["ok"])
        clipboard = self.host.clipboard

        reply = self.api.move_entry(token, dest["id"])
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(reply["data"]["id"], token)
        self.assertEqual([hop["id"] for hop in reply["data"]["ancestors"]], [dest["id"]])
        self.assertIs(self.host.clipboard, clipboard)
        self.assertFalse((self.one / "main.txt").exists())
        moved = self.two / "assets" / "main.txt"
        self.assertEqual(moved.read_text(encoding="utf-8"), "before move")
        self.assertTrue(self.api.save_file(token, "saved from original tab")["ok"])
        self.assertEqual(moved.read_text(encoding="utf-8"), "saved from original tab")
        self.assertEqual(Path(self.api.entry_paths(token)["data"]["relative"]), Path("assets/main.txt"))
        self.assertEqual([entry["action"] for entry in self.api.timeline(token)["data"]],
                         ["save", "move", "save", "create"])

    def test_explorer_directory_move_rebases_descendants(self):
        dest = self.new(self.add_other(), "new-parent", "dir")
        folder = self.new(self.one_id, "assets", "dir")
        child = self.new(folder["id"], "child.txt")
        self.assertTrue(self.api.read_file(child["id"])["ok"])
        reply = self.api.move_entry(folder["id"], dest["id"])
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(reply["data"]["id"], folder["id"])
        self.assertTrue(self.api.save_file(child["id"], "still open")["ok"])
        self.assertFalse((self.one / "assets").exists())
        self.assertEqual((self.two / "new-parent/assets/child.txt").read_text(encoding="utf-8"), "still open")
        listed = self.api.list_folder(folder["id"])["data"]["items"][0]
        self.assertEqual(listed["id"], child["id"])
        self.assertEqual([hop["id"] for hop in listed["ancestors"]], [dest["id"], folder["id"]])

    def test_explorer_move_rejects_conflict_scope_and_invalid_destinations(self):
        folder = self.new(self.one_id, "folder", "dir")
        inside = self.new(folder["id"], "inside", "dir")
        source = self.new(self.one_id, "sample.txt")
        clash = self.new(folder["id"], "sample.txt")
        origin = self.one / "sample.txt"
        original_dest = self.one / "folder/sample.txt"
        origin.write_text("source", encoding="utf-8")
        original_dest.write_text("destination", encoding="utf-8")
        external = self.two / "external.txt"
        external.write_text("outside", encoding="utf-8")
        self.dialogs.files = (external,)
        outside = self.api.choose_files()["data"][0]
        rejected = [
            (source["id"], folder["id"]), (source["id"], self.one_id),
            (self.one_id, folder["id"]), (folder["id"], inside["id"]),
            (folder["id"], folder["id"]), (source["id"], clash["id"]),
            (outside["id"], folder["id"]), (source["id"], str(self.two)),
            (source["id"], outside["id"]), (str(origin), folder["id"]),
        ]
        with patch("bridge.rename_no_replace", wraps=rename_no_replace) as rename:
            for moving, target in rejected:
                with self.subTest(moving=moving, target=target):
                    self.assertFalse(self.api.move_entry(moving, target)["ok"])
            self.assertFalse(rename.called)
        self.assertEqual(origin.read_text(encoding="utf-8"), "source")
        self.assertEqual(original_dest.read_text(encoding="utf-8"), "destination")
        self.assertEqual(external.read_text(encoding="utf-8"), "outside")
        self.assertTrue((self.one / "folder/inside").is_dir())

    def test_explorer_move_never_overwrites_late_conflict_or_copies_across_volumes(self):
        source = self.new(self.one_id, "source.txt")
        folder = self.new(self.one_id, "dest", "dir")
        original = self.one / "source.txt"
        target = self.one / "dest/source.txt"
        original.write_text("source", encoding="utf-8")
        with patch("bridge.rename_no_replace", side_effect=OSError(errno.EXDEV, "fixture")):
            self.assertFalse(self.api.move_entry(source["id"], folder["id"])["ok"])
        self.assertTrue(original.is_file())
        self.assertFalse(target.exists())

        def concurrent_conflict(src, dst):
            target.write_text("arrived first", encoding="utf-8")
            rename_no_replace(src, dst)
        self.dialogs.locale = "en"
        with patch("bridge.rename_no_replace", side_effect=concurrent_conflict):
            self.assertEqual(self.api.move_entry(source["id"], folder["id"]), {
                "ok": False, "error": "An item with that name already exists in the destination.",
            })
        self.assertEqual(original.read_text(encoding="utf-8"), "source")
        self.assertEqual(target.read_text(encoding="utf-8"), "arrived first")

    def test_explorer_move_refuses_stale_destination_replaced_by_link(self):
        source = self.new(self.one_id, "origin.txt")
        folder = self.new(self.one_id, "target", "dir")
        path = self.one / "target"
        path.rmdir()
        try:
            path.symlink_to(self.two, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.assertFalse(self.api.move_entry(source["id"], folder["id"])["ok"])
        self.assertTrue((self.one / "origin.txt").is_file())
        self.assertFalse((self.two / "origin.txt").exists())

    def test_copy_cancel_on_link_or_stale_source(self):
        two_id=self.add_other()
        folder=self.new(self.one_id,"docs","dir")
        (self.one/"docs"/"data.txt").write_text("old")
        self.assertTrue(self.api.copy_entries([folder["id"]],False)["ok"])
        self.assertTrue(self.api.paste_entries(two_id)["ok"])
        dst=self.new(two_id,"elsewhere","dir")
        leaf=self.new(self.one_id,"fragile.txt")
        self.api.copy_entries([leaf["id"]],True)
        (self.one/"fragile.txt").write_text("changed")
        self.assertFalse(self.api.paste_entries(dst["id"])["ok"])
        link=(self.one/"docs"/"link")
        try:
            link.symlink_to(self.two/"docs"/"data.txt")
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.assertTrue(self.api.copy_entries([folder["id"]],False)["ok"])
        self.assertFalse(self.api.paste_entries(dst["id"])["ok"])
        self.assertFalse((self.two/"elsewhere"/"docs").exists())

    def test_open_recent_root_disconnects_old_scope(self):
        two_id=self.add_other()
        foo=self.new(self.one_id,"foo.txt")
        bar=self.new(two_id,"bar.txt")
        self.dialogs.files = (self.two/"bar.txt",)
        self.assertEqual(self.api.choose_files()["data"][0]["id"],bar["id"])
        self.assertEqual(self.root_ids(),[self.one_id,two_id])
        token=next(v["id"] for v in self.api.recent_workspaces()["data"] if v["name"]=="one")
        response=self.api.open_recent_workspace(token)["data"]
        self.assertEqual([v["id"] for v in response["roots"]],[self.one_id])
        self.assertTrue(self.api.read_file(bar["id"])["ok"])
        self.assertTrue(self.api.read_file(foo["id"])["ok"])
        self.assertFalse(self.api.list_folder(two_id)["ok"])

    def test_workspace_save_duplicate_settings_and_import_confirmation(self):
        two_id=self.add_other()
        self.assertTrue(self.api.save_workspace_settings({"tabSize":3})["ok"])
        self.assertFalse(self.api.save_workspace_settings({"tasks":["do not run"]})["ok"])
        self.assertTrue(self.api.save_folder_settings(self.one_id,{"fontSize":16})["ok"])
        self.assertEqual(self.api.folder_settings(two_id)["data"],{})
        self.dialogs.destination=(self.parent/"sample",)
        workspace=self.api.save_workspace_as("Sample")["data"]
        self.assertEqual(workspace["name"],"Sample")
        path=self.parent/"sample.obscure-workspace"
        data=json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["format"],WORKSPACE_FORMAT)
        self.assertEqual(data["folders"],[str(self.one),str(self.two)])
        self.assertFalse(self.api.save_workspace_as("Conflict")["ok"])
        self.dialogs.destination=(self.parent/"dup.obscure-workspace",)
        self.assertIn("cópia",self.api.duplicate_workspace()["data"]["name"])
        self.assertTrue(self.api.remove_workspace_folder(two_id)["ok"])
        self.dialogs.workspace=(path,)
        self.dialogs.approved=False
        self.assertIsNone(self.api.open_workspace()["data"])
        self.assertEqual(self.root_ids(),[self.one_id])
        self.dialogs.approved=True
        reopened=self.api.open_workspace()["data"]
        self.assertEqual([v["name"] for v in reopened["roots"]],["one","two"])
        self.assertEqual(reopened["settings"],{"tabSize":3})
        path.write_text(json.dumps({**data,"tasks":["do not run"]}))
        self.assertFalse(self.api.open_workspace()["ok"])

    def test_native_actions_get_only_the_granted_path(self):
        item=self.new(self.one_id,"select.txt")
        with patch("bridge.reveal_windows",return_value=True) as reveal, patch("bridge.open_with_windows",return_value=True) as chooser:
            self.assertFalse(self.api.reveal_entry(str(self.one/"select.txt"))["ok"])
            self.assertTrue(self.api.reveal_entry(item["id"])["ok"])
            reveal.assert_called_once_with(self.one/"select.txt")
            self.assertFalse(self.api.open_with(self.one_id)["ok"])
            self.assertTrue(self.api.open_with(item["id"])["ok"])
            chooser.assert_called_once_with(self.one/"select.txt",None)
