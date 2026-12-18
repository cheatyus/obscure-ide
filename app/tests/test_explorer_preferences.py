from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from preferences import Preferences, defaults, validate


class ExplorerPreferenceTests(unittest.TestCase):
    def test_round_trip_for_one_profile_keeps_other_preferences(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary)
            state = defaults()
            settings = state["profiles"]["Padrão"]["settings"]
            settings.update(fontSize=19, explorerSections=["folders", "editors"],
                            explorerRoots={"a"*24: ["f"*24, "2"*24]})
            saved = Preferences(path).save(state, 0)
            restored = Preferences(path).load()
            self.assertEqual(restored, saved)
            settings = restored["profiles"]["Padrão"]["settings"]
            self.assertEqual(settings["explorerSections"][:2], ["folders","editors"])
            self.assertIn("outline", settings["explorerSections"])
            self.assertEqual(settings["explorerRoots"], {"a"*24: ["f"*24, "2"*24]})
            self.assertEqual(settings["fontSize"], 19)
            self.assertEqual(defaults()["profiles"]["Padrão"]["settings"]["explorerRoots"], {})

    def test_reject_paths_unknown_duplicates_and_oversized_orders(self):
        for key, value in (
            ("explorerRoots", {"a"*24: ["C:\\users\\private"]}),
            ("explorerRoots", {"a"*24: ["b"*24, "b"*24]}),
            ("explorerRoots", {str(i)*24: [] for i in range(5)}),
            ("explorerSections", ["folders","folders"]),
            ("explorerSections", ["unknown"]),
        ):
            with self.subTest(key=key, value=value):
                data = defaults()
                data["profiles"]["Padrão"]["settings"][key] = value
                with self.assertRaises(ValueError):
                    validate(data)
