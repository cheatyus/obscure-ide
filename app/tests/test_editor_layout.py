"""Geometry-only storage is bounded, profile-local and migration-safe."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest

from editor_layout import clean_editor_layout
from preferences import Preferences


def leaf(name):
    return {"kind": "group", "id": name}


class EditorLayoutTests(unittest.TestCase):
    def test_save_and_reopen_preserves_only_geometry_per_profile(self):
        with tempfile.TemporaryDirectory() as home:
            prefs = Preferences(home)
            data = prefs.load()
            data["profiles"]["Dev"] = copy.deepcopy(data["profiles"]["Padrão"])
            data["profiles"]["Padrão"]["settings"].pop("editorLayout")
            data["profiles"]["Dev"]["settings"]["editorLayout"] = {
                "version": 1, "focus": "right", "tabs": ["private X:/notes.txt"],
                "root": {
                    "kind": "split", "axis": "columns", "id": "split", "sizes": [3, 1],
                    "children": [
                        {**leaf("left"), "session": "private X:/notes.txt"},
                        {**leaf("right"), "tabs": ["private private draft"]},
                    ],
                },
            }
            data["profiles"]["Dev"]["settings"]["theme"] = "dracula"
            answer = prefs.save(data)
            self.assertIsNone(answer["profiles"]["Padrão"]["settings"]["editorLayout"])
            restored = Preferences(home, "Dev").load()
            self.assertEqual(restored["activeProfile"], "Dev")
            self.assertEqual(restored["profiles"]["Dev"]["settings"]["theme"], "dracula")
            self.assertEqual(restored["profiles"]["Dev"]["settings"]["editorLayout"], {
                "version": 1, "focus": "right",
                "root": {
                    "kind": "split", "axis": "columns", "id": "split",
                    "sizes": [.75, .25], "children": [leaf("left"), leaf("right")],
                },
            })
            saved = (Path(home) / "preferences.json").read_text(encoding="utf-8")
            self.assertNotIn("notes.txt", saved)
            self.assertNotIn("private draft", saved)

    def test_bad_disk_geometry_falls_back_without_replacing_profile(self):
        with tempfile.TemporaryDirectory() as home:
            prefs = Preferences(home)
            data = prefs.load()
            layout = {
                "version": 1, "focus": "dup", "root": {
                    "kind": "split", "id": "s", "axis": "rows",
                    "children": [leaf("dup"), leaf("dup")], "sizes": [1, 2],
                },
            }
            settings = data["profiles"]["Padrão"]["settings"]
            settings.update(editorLayout=layout, fontSize=18, locale="it")
            disk = Path(home) / "preferences.json"
            before = json.dumps(data).encode()
            disk.write_bytes(before)
            loaded = prefs.load()["profiles"]["Padrão"]["settings"]
            self.assertIsNone(loaded["editorLayout"])
            self.assertEqual((loaded["fontSize"], loaded["locale"]), (18, "it"))
            with self.assertRaisesRegex(ValueError, "editorLayout"):
                prefs.save(data)
            self.assertEqual(disk.read_bytes(), before)

    def test_invalid_or_recursive_nodes_rejected_sizes_normalized_without_overflow(self):
        root = {
            "kind": "split", "id": "s", "axis": "columns",
            "children": [leaf("a"), leaf("b")], "sizes": [1e308, 1e308],
        }
        self.assertEqual(clean_editor_layout({"version": 1, "focus": "missing", "root": root}), {
            "version": 1, "focus": "a", "root": {**root, "sizes": [.5, .5]},
        })
        self.assertEqual(clean_editor_layout({"version": 1, "root": {**root, "children": [leaf("a")]}}),
                         {"version": 1, "focus": "a", "root": leaf("a")})
        cycle = {**root}
        cycle["children"] = [leaf("a"), cycle]
        shared = leaf("a")
        for malformed in (cycle, leaf("outside/path"), leaf("constructor"),
                          {**root, "children": [shared, shared]},
                          {**root, "children": [leaf(f"g{i}") for i in range(17)]},
                          {**root, "children": []}, {**root, "axis": "unspecified"}):
            with self.assertRaises(ValueError):
                clean_editor_layout({"version": 1, "root": malformed})
