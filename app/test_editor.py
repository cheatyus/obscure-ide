from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest

from editor import App, FALLBACK, SOURCE_THEME, detected_format, load_theme, python_tokens, write_text


class FileTests(unittest.TestCase):
    def test_utf8_crlf_with_bom_roundtrip(self):
        original = b"\xef\xbb\xbfhello\r\nworld\r\n"
        text, encoding, newline = detected_format(original)
        self.assertEqual((text, encoding, newline), ("hello\nworld\n", "utf-8-sig", "\r\n"))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "a.txt"
            write_text(path, text, encoding, newline)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_overwrite_after_invalid_encoding_leaves_original(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.txt"
            path.write_bytes(b"original")
            with self.assertRaises(UnicodeEncodeError):
                write_text(path, "a ç", "ascii", "\n")
            self.assertEqual(path.read_bytes(), b"original")

    def test_invalid_text_is_rejected(self):
        for payload in (b"a\0b", b"\xff\xfe",):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                detected_format(payload)

    def test_theme_comments_includes_and_cycles(self):
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp) / "base.json"
            parent.write_text(json.dumps({"colors": {"editor.background": "#010203"}}), encoding="utf-8")
            child = Path(temp) / "child.json"
            child.write_text(
                '{"include":"./base.json", /* comment */ "colors":{'
                '"editor.selectionBackground":"#abcdef55", // comment\n},}',
                encoding="utf-8",
            )
            self.assertEqual(load_theme(child), {"editor.background": "#010203", "editor.selectionBackground": "#abcdef"})
            parent.write_text('{"include":"./child.json"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cycle"):
                load_theme(child)

    @unittest.skipUnless(SOURCE_THEME.exists(), "Code - OSS theme checkout not present")
    def test_real_source_palette(self):
        palette = load_theme(SOURCE_THEME)
        self.assertEqual(palette["editor.background"].lower(), FALLBACK["editor.background"])

    def test_python_syntax_tokens(self):
        tokens = list(python_tokens('return "# not a comment"  # comment\n'))
        self.assertEqual([item[0] for item in tokens], ["keyword", "string", "comment"])

    def test_command_entrypoint(self):
        entrypoint = Path(__file__).with_name("editor.py")
        result = subprocess.run([sys.executable, str(entrypoint), "--version"],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), "Obscure Project 0.1.0")


@unittest.skipUnless(os.environ.get("DISPLAY") or sys.platform in {"win32", "darwin"}, "GUI display not available")
class GuiTests(unittest.TestCase):
    def test_multi_file_edit_save_and_highlight(self):
        with tempfile.TemporaryDirectory() as temp:
            a = Path(temp) / "main.py"
            b = Path(temp) / "second.txt"
            a.write_bytes(b"def test():\r\n    return 5\r\n")
            b.write_text("not changed", encoding="utf-8")
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = App(root)
            first, second = app.new(a), app.new(b)
            root.update()
            self.assertEqual(len(app.tabs.tabs()), 2)
            self.assertIs(app.current(), second)
            self.assertIs(app.new(a), first)
            app.highlight(first)
            self.assertTrue(first.editor.tag_ranges("keyword"))
            first.editor.insert("end-1c", "# note")
            root.update()
            self.assertTrue(first.dirty)
            self.assertTrue(app.save(first))
            self.assertFalse(first.dirty)
            self.assertEqual(a.read_bytes(), b"def test():\r\n    return 5\r\n# note")
            self.assertEqual(b.read_text(encoding="utf-8"), "not changed")


if __name__ == "__main__":
    unittest.main()
