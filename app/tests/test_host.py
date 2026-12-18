from __future__ import annotations
from codecs import BOM_UTF16_LE
import json
import os
from pathlib import Path
import tempfile
import unittest

from assets import BundledUI, LocalFrontend, CSP, permitted_page
from bridge import NativeFiles, Api, MAX_FILE


class Pickers:
    def __init__(self):
        self.folders = ()
        self.files = ()
        self.save = ()
        self.plugins = ()
        self.changed = False

    def pick_folder(self): return self.folders
    def pick_files(self): return self.files
    def pick_save(self, name): self.suggestion = name; return self.save
    def pick_plugins(self): return self.plugins
    def confirm(self, title, body): return True
    def dirty(self, changed): self.changed = changed


class HostTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pickers = Pickers()
        self.native = NativeFiles(self.pickers, self.root / "prefs")
        self.api = Api(self.native)
        self.folder = self.root / "project"
        self.folder.mkdir()
        self.file = self.folder / "task.ps1"
        self.file.write_bytes(BOM_UTF16_LE + "Get-Item\r\n".encode("utf-16-le"))

    def fileid(self):
        self.pickers.files = (str(self.file),)
        return self.api.choose_files()["data"][0]["id"]

    def test_no_path_api(self):
        self.assertFalse(self.api.read_file(str(self.file))["ok"])
        self.assertFalse(self.api.save_file(str(self.file), "no")["ok"])
        self.assertFalse(self.api.list_folder(str(self.folder))["ok"])
        self.assertFalse(Api(self.native,lambda:False).choose_files()["ok"])

    def test_lazy_nested_grants(self):
        (self.folder/"sub").mkdir()
        self.pickers.folders = (str(self.folder),)
        folder = self.api.choose_folder()["data"]
        self.assertNotEqual(str(self.folder), folder["id"])
        items = self.api.list_folder(folder["id"])["data"]
        self.assertEqual(items["next_offset"], None)
        self.assertEqual([x["name"] for x in items["items"]], ["sub","task.ps1"])
        self.assertFalse(self.api.list_folder(folder["id"], -1)["ok"])

    def test_encoding_and_eol_round_trip(self):
        key = self.fileid()
        doc = self.api.read_file(key)["data"]
        self.assertEqual((doc["language"],doc["encoding"],doc["newline"]), ("PowerShell","utf-16-le","CRLF"))
        self.assertTrue(self.api.save_file(key, "Write-Host ok\n")["ok"])
        self.assertEqual(self.file.read_bytes(), BOM_UTF16_LE + "Write-Host ok\r\n".encode("utf-16-le"))

    def test_conflict_requires_save_as(self):
        key = self.fileid()
        self.api.read_file(key)
        self.file.write_bytes(b"new outside editor\n")
        self.assertFalse(self.api.save_file(key, "older")["ok"])
        self.assertEqual(self.file.read_text(), "new outside editor\n")

    def test_unopened_or_binary_is_never_overwritten(self):
        self.assertFalse(self.api.save_file(self.fileid(), "forbidden")["ok"])
        self.file.write_bytes(b"demo\x00bin")
        self.assertFalse(self.api.read_file(self.fileid())["ok"])

    def test_save_as_needs_native_choice(self):
        self.assertIsNone(self.api.save_as("../somewhere", "test")["data"])
        self.assertEqual(self.pickers.suggestion, "sem-titulo.txt")
        target = self.folder/"new.md"
        self.pickers.save = (str(target),)
        key = self.api.save_as("new.md","# A")["data"]["id"]
        self.assertEqual(self.api.read_file(key)["data"]["text"], "# A")
        self.assertFalse(self.api.save_as("new.md", "other")["ok"])

    def test_dirty_flag_is_boolean(self):
        self.assertTrue(self.api.set_dirty(True)["ok"])
        self.assertTrue(self.pickers.changed)
        self.assertFalse(self.api.set_dirty("false")["ok"])

    def test_reparse_outside_workspace(self):
        outside = self.root / "outside.txt"
        outside.write_text("outside")
        link = self.folder/"shortcut"
        try:
            os.symlink(outside, link)
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.assertFalse(self.api.read_file(str(link))["ok"])
        self.pickers.folders=(str(self.folder),)
        items=self.api.list_folder(self.api.choose_folder()["data"]["id"])["data"]["items"]
        self.assertEqual(next(x["id"] for x in items if x["name"]=="shortcut"),"")

    def test_native_plugin_json_roundtrip(self):
        src = self.root / "simple.obscure-plugin"
        src.write_text(json.dumps({"format":"obscure-plugin/1","id":"obscure.probe","name":"Probe",
            "themes":{"Probe":{"editor.background":"#131313"}},"snippets":[]}))
        self.pickers.plugins = (str(src),)
        added = self.api.import_plugin()["data"]
        self.assertEqual(added["id"],"obscure.probe")
        self.assertEqual(self.api.list_plugins()["data"],[added])
        self.pickers.save=(str(self.root/"export.obscure-plugin"),)
        self.assertTrue(self.api.export_plugin(added["id"])["data"])

    def test_navigation_allowlist(self):
        home="http://127.0.0.1:23456/"
        for page in (home,home+"index.html",home+"#editor"):
            self.assertTrue(permitted_page(page,home),page)
        for url in ("https://example.org/",home+"assets/other.js",home+"?page", "file:///x", "about:blank", "http://127.0.0.1:22"):
            self.assertFalse(permitted_page(url,home),url)

    def test_mount_prefix_and_host_are_mandatory(self):
        server = LocalFrontend.__new__(LocalFrontend)
        server.prefix = "/unique-session-token/"
        server.host = "127.0.0.1:15432"
        server.assets = lambda e, start: [e["PATH_INFO"]]
        def probe(host,path):
            return server.dispatch({"HTTP_HOST":host, "PATH_INFO":path}, lambda s,h:None)
        self.assertEqual(probe(server.host,server.prefix+"assets/app.js"), ["/assets/app.js"])
        self.assertEqual(probe(server.host,"/"), [b""])
        self.assertEqual(probe("external.example:15432",server.prefix), [b""])
        home="http://127.0.0.1:15432"+server.prefix
        self.assertTrue(permitted_page(home,home))
        self.assertFalse(permitted_page("http://127.0.0.1:15432/",home))

    def test_bundled_ui_has_no_file_or_rpc_routes(self):
        dist=self.root/"dist"
        dist.mkdir()
        (dist/"index.html").write_text("<main>Obscure</main>")
        (dist/"assets").mkdir()
        (dist/"assets/ui.js").write_text("0;")
        (dist/"secret.py").write_text("not served")
        ui=BundledUI(dist)
        def query(method,route):
            result = []
            body = ui({"REQUEST_METHOD":method,"PATH_INFO":route},lambda *args: result.extend(args))
            return result,body
        result,body=query("GET","/")
        self.assertEqual(result[0],"200 OK")
        self.assertEqual(dict(result[1])["Content-Security-Policy"],CSP)
        self.assertEqual(body,[b"<main>Obscure</main>"])
        self.assertEqual(query("GET","/assets/ui.js")[0][0],"200 OK")
        self.assertEqual(query("GET","/../task.ps1")[0][0],"404 Not Found")
        self.assertEqual(query("GET","/secret.py")[0][0],"404 Not Found")
        self.assertEqual(query("POST","/")[0][0],"404 Not Found")


if __name__=="__main__":
    unittest.main()
