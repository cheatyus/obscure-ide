import unittest

from preferences import defaults, validate
from tool_layout import clean_tool_layout, default_tool_layout


class PersistToolLayout(unittest.TestCase):
    def test_old_profile_and_custom_layout_round_trip(self):
        p = defaults()
        settings = p["profiles"]["Padrão"]["settings"]
        settings.pop("toolLayout")
        settings["fontSize"] = 19
        migration = validate(p)
        self.assertEqual(migration["profiles"]["Padrão"]["settings"]["toolLayout"], default_tool_layout())
        layout = default_tool_layout()
        layout["regions"]["primary"]["views"].append("terminal")
        layout["regions"]["panel"]["views"].remove("terminal")
        settings["toolLayout"] = layout
        normalized = validate(p)["profiles"]["Padrão"]["settings"]
        self.assertEqual(normalized["toolLayout"], layout)
        self.assertEqual(normalized["fontSize"], 19)

    def test_duplicates_invalid_fields_and_nested_size(self):
        model = {"version": 1, "regions": {
            "primary": {"kind": "split", "axis": "rows", "ratio": 10**320, "id": "legacy",
                        "first": {"kind": "group", "id": "legacy", "views": ["terminal", "terminal", [], "C:/private"]},
                        "second": {"kind": "group", "id": "legacy", "views": ["output"], "sessionPayload": "secret"}},
            "secondary": None, "panel": None,
        }}
        normalized = clean_tool_layout(model)
        self.assertEqual(normalized["regions"]["primary"]["ratio"], .85)
        self.assertEqual(clean_tool_layout(normalized), normalized)
        self.assertNotIn("private", str(normalized))
        self.assertNotIn("secret", str(normalized))
        self.assertEqual(str(normalized).count("'terminal'"), 1)
