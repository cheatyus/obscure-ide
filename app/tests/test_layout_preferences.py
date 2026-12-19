"""Native storage migration and per-profile workbench layout preferences."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest

from preferences import DEFAULT_LAYOUT, Preferences


class LayoutPreferencesTests(unittest.TestCase):
    def test_legacy_profiles_migrate_without_losing_existing_visibility_or_settings(self):
        with tempfile.TemporaryDirectory() as root:
            storage = Preferences(root)
            old = storage.load()
            default = old["profiles"]["Padrão"]
            default["settings"].pop("layout")
            default["settings"].update(primarySidebar=False, secondarySidebar=True,
                                       panel=True, locale="fr", theme="dracula", uiZoom=125)
            default["bindings"]["save"] = "Ctrl+Shift+F10"
            old["profiles"]["Dev"] = copy.deepcopy(default)
            old["profiles"]["Dev"]["settings"].update(primarySidebar=True, locale="ru")
            old["activeProfile"] = "Dev"
            path = Path(root, "preferences.json")
            path.write_text(json.dumps(old), encoding="utf-8")
            migrated = storage.load()
            self.assertEqual(migrated["activeProfile"], "Dev")
            self.assertEqual(migrated["revision"], old["revision"])
            for label, profile in old["profiles"].items():
                self.assertEqual(migrated["profiles"][label], {
                    "settings": {**profile["settings"], "layout": DEFAULT_LAYOUT},
                    "bindings": profile["bindings"],
                })
            self.assertNotIn("layout", json.loads(path.read_bytes())["profiles"]["Dev"]["settings"])

    def test_persist_dock_and_sizes_without_changing_other_profiles(self):
        with tempfile.TemporaryDirectory() as root:
            storage = Preferences(root)
            state = storage.load()
            state["profiles"]["Dev"] = copy.deepcopy(state["profiles"]["Padrão"])
            state = storage.save(state)
            dev = Preferences(root, "Dev")
            local = dev.load()
            layout = local["profiles"]["Dev"]["settings"]["layout"]
            layout.update(primarySide="right", panelPosition="top", panelAlignment="justify", activityPosition="top",
                          statusBarVisible=False, primaryWidth=312, panelWidth=464, panelHeight=290)
            saved = dev.save(local)
            self.assertEqual(saved["revision"], state["revision"] + 1)
            self.assertEqual(storage.load()["activeProfile"], "Padrão")
            self.assertEqual(storage.load()["profiles"]["Padrão"]["settings"]["layout"], DEFAULT_LAYOUT)
            self.assertEqual(dev.load()["profiles"]["Dev"]["settings"]["layout"], layout)

    def test_corrupt_layout_only_recovers_fields_on_load_and_invalid_writes_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            storage = Preferences(root)
            state = storage.load()
            old = state["profiles"]["Padrão"]["settings"]
            old.update(fontSize=17, theme="dracula", secondarySidebar=True)
            old["layout"] = {
                "primarySide": "right", "panelPosition": "outside", "activityPosition": ["top"],
                "statusBarVisible": 0, "primaryWidth": 9999, "secondaryWidth": True,
                "panelWidth": 421, "panelHeight": 51, "inventedPath": "not a preference",
            }
            path = Path(root, "preferences.json")
            path.write_text(json.dumps(state), encoding="utf-8")
            recovered_state = storage.load()
            recovered = recovered_state["profiles"]["Padrão"]["settings"]
            self.assertEqual(recovered["layout"], {
                **DEFAULT_LAYOUT, "primarySide": "right", "primaryWidth": 720,
                "panelWidth": 421, "panelHeight": 106,
            })
            self.assertEqual((recovered["fontSize"], recovered["theme"], recovered["secondarySidebar"]),
                             (17, "dracula", True))
            before = path.read_bytes()
            for bad in ([], {"panelPosition": "outside"}, {"panelHeight": False},
                        {"statusBarVisible": "off"}, {"panelAlignment": "arbitrary"}, {"primaryWidth": 721}, {"panelWidth": 180.5}):
                with self.subTest(bad=bad):
                    recovered["layout"] = bad
                    with self.assertRaises(ValueError):
                        storage.save(recovered_state)
                    self.assertEqual(path.read_bytes(), before)
