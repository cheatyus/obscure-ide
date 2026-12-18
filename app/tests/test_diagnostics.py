import tempfile
import unittest
from pathlib import Path

from diagnostics import MAX_DIAGNOSTIC_CHARS, diagnose_text


class DiagnosticTests(unittest.TestCase):
    def test_json_position_and_strict_constants(self):
        self.assertEqual(diagnose_text("JSON", '{\n  "a":\n  ?\n}')[0]["line"], 3)
        self.assertEqual(diagnose_text("JSON", '{"a": NaN}')[0]["severity"], "error")
        self.assertEqual(diagnose_text("JSON", '{}'), [])

    def test_python_does_not_execute_input(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "not-created.txt"
            text = f"from pathlib import Path\nPath({str(p)!r}).touch()\n"
            self.assertEqual(diagnose_text("Python", text), [])
            self.assertFalse(p.exists())
        self.assertEqual(diagnose_text("Python", "if True\n    pass\n")[0]["line"], 1)

    def test_xml_rejects_definitions_and_reports_syntax(self):
        self.assertEqual(diagnose_text("XML", '<!DOCTYPE t SYSTEM "https://example.test/file"><t/>')[0]["severity"], "info")
        self.assertEqual(diagnose_text("XML", "<p></q>")[0]["severity"], "error")

    def test_limits_do_not_claim_success(self):
        self.assertEqual(diagnose_text("Python", " " * (MAX_DIAGNOSTIC_CHARS + 1))[0]["severity"], "info")
        self.assertEqual(diagnose_text("unrecognized", "{}"), [])

    def test_static_warnings(self):
        self.assertEqual(diagnose_text("JSON", '{"a":1,"a":2}')[0]["severity"], "warning")
        self.assertEqual(diagnose_text("Python", "if x is 1:\n    pass\n")[0]["severity"], "warning")
        self.assertEqual(diagnose_text("Python", "if x is None:\n    pass\n"), [])
