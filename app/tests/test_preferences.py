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
