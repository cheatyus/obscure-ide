import copy
import json
from pathlib import Path
import tempfile
import unittest
from preferences import Preferences, validate


class PreferencesTests(unittest.TestCase):
    def test_revision_profiles_and_stale_windows(self):
        with tempfile.TemporaryDirectory() as root:
            first = Preferences(root)
            state = first.load()
            state["profiles"]["Dev"] = state["profiles"]["Padrão"]
            state = first.save(state)
            second = Preferences(root, "Dev")
            self.assertEqual(second.load()["activeProfile"], "Dev")
            self.assertEqual(first.load()["activeProfile"], "Padrão")
            changed = second.save(second.load())
            self.assertEqual(changed["activeProfile"], "Dev")
            self.assertEqual(first.load()["activeProfile"], "Padrão")
            with self.assertRaisesRegex(ValueError, "outra janela"):
                first.save(state)

    def test_unsafe_or_invalid_preferences(self):
        with tempfile.TemporaryDirectory() as root:
            store = Preferences(root)
            data = store.load()
            data["profiles"]["Padrão"]["settings"]["uiZoom"] = 200
            with self.assertRaises(ValueError):
                validate(data)
            data["activeProfile"] = "__proto__"
            with self.assertRaises(ValueError):
                validate(data)

    def test_language_migrates_legacy_and_persists_per_profile(self):
        with tempfile.TemporaryDirectory() as root:
            store = Preferences(root)
            legacy = store.load()
            settings = legacy["profiles"]["Padrão"]["settings"]
            settings.pop("locale")
            settings["fontSize"] = 18
            Path(root, "preferences.json").write_text(json.dumps(legacy), encoding="utf-8")
            migrated = store.load()
            self.assertEqual(migrated["profiles"]["Padrão"]["settings"]["locale"], "pt-BR")
            self.assertEqual(migrated["profiles"]["Padrão"]["settings"]["fontSize"], 18)
            migrated["profiles"]["Arquivo"] = copy.deepcopy(migrated["profiles"]["Padrão"])
            for language in ("en", "fr", "it", "ru"):
                migrated["profiles"]["Arquivo"]["settings"]["locale"] = language
                migrated = store.save(migrated)
                self.assertEqual(Preferences(root, "Arquivo").load()["profiles"]["Arquivo"]["settings"]["locale"], language)
                self.assertEqual(store.load()["profiles"]["Padrão"]["settings"]["locale"], "pt-BR")
            migrated["profiles"]["Arquivo"]["settings"]["locale"] = "unknown-locale"
            with self.assertRaises(ValueError):
                store.save(migrated)
            # Read an unknown future locale safely without losing other settings.
            Path(root, "preferences.json").write_text(json.dumps(migrated), encoding="utf-8")
            recovered = store.load()["profiles"]["Arquivo"]["settings"]
            self.assertEqual(recovered["locale"], "pt-BR")
            self.assertEqual(recovered["fontSize"], 18)
