import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from plugins import load_plugin, export_plugin, RESOURCE


class Plugins(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.vsix = self.root / "MyPlugin.vsix"

    def pack(self, con, extras=None):
        manifest = {"name": "dark", "publisher": "demo", "displayName": "Demo", "contributes": con, "main": "./unused.js"}
        with ZipFile(self.vsix, "w", compression=ZIP_DEFLATED) as z:
            z.writestr("extension/package.json", json.dumps(manifest))
            for path, value in (extras or {}).items():
                z.writestr(path, value if isinstance(value, str) else json.dumps(value))
        return self.vsix

    def test_import_theme_and_snippets_round_trip(self):
        con = {"themes": [{"label": "Azul", "path": "./themes/blue.json"}],
               "snippets": [{"language": "javascript", "path": "./snippets/js.json"}]}
        extras = {"extension/themes/base.json": {"colors": {"editor.foreground": "#ABCDEF"}},
                  "extension/themes/blue.json": '{ "include":"./base.json", // parent\n "colors":{"editor.background":"#0055EE99",},}',
                  "extension/snippets/js.json": {"Log": {"prefix": ["dbg", "log"], "body": ["console.log($1);", "$0"]}},
                  "extension/unused.js": "not-used"}
        item = load_plugin(self.pack(con, extras))
        self.assertEqual(item["themes"]["Azul"], {"editor.foreground": "#ABCDEF", "editor.background": "#0055EE"})
        self.assertEqual([r["prefix"] for r in item["snippets"]], ["dbg", "log"])
        self.assertTrue(all(r["language"] == "javascript" and r["body"] == "console.log($1);\n$0" for r in item["snippets"]))
        path = self.root / "Saved.obscure-plugin"
        export_plugin(item, path)
        self.assertEqual(load_plugin(path), item)
        self.assertNotIn("unused.js", path.read_text())

    def test_empty_contributions_not_runnable(self):
        with self.assertRaisesRegex(ValueError, "Nenhum"):
            load_plugin(self.pack({}))

    def test_unknown_native_format(self):
        file = self.root / "bad.json"
        file.write_text('{"format":"other"}')
        with self.assertRaisesRegex(ValueError, "desconhecido"):
            load_plugin(file)

    def test_outside_and_cyclic_themes_rejected(self):
        for include in ("../../other.json", "https://example.org/t.json", "./base.json"):
            with self.subTest(include=include), self.assertRaises(ValueError):
                load_plugin(self.pack({"themes": [{"path": "./themes/base.json"}]},
                                      {"extension/themes/base.json": {"include": include}}))

    def test_invalid_archive_and_oversized_resource_rejected(self):
        self.vsix.write_bytes(b"ordinary text")
        with self.assertRaises(ValueError):
            load_plugin(self.vsix)
        with self.assertRaisesRegex(ValueError, "excessivo"):
            load_plugin(self.pack({"themes": [{"path": "./big.json"}]}, {"extension/big.json": "x" * (RESOURCE+1)}))

    def test_unrecognized_extension(self):
        p = self.root / "whatever.py"
        p.touch()
        with self.assertRaises(ValueError):
            load_plugin(p)


if __name__ == "__main__":
    unittest.main()
