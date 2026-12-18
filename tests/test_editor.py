from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from editor import (App, FALLBACK, SOURCE_THEME, detected_format, load_theme, python_tokens, write_text,
                    folder_page, in_workspace, source_kind, syntax_pattern)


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
        for payload in (b"a\0b", b"\xff\xfe\x00",):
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

    def test_language_names_and_syntax(self):
        for filename, name, source, token in (("README", "Markdown", "# Olá", "keyword"),
                ("notes.md", "Markdown", "`foo`", "string"),
                ("doc.xml", "XML", "<root/>", "keyword"),
                ("info.json", "JSON", "true", "keyword"),
                ("app.js", "JavaScript", "const n = 2", "keyword")):
            with self.subTest(filename=filename):
                path = Path(filename)
                self.assertEqual(source_kind(path), name)
                self.assertIn(token, [m.lastgroup for m in syntax_pattern(path).finditer(source)])
        self.assertIsNone(syntax_pattern(Path("generic.unknown")))

    def test_pages_only_cover_requested_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            sub = root / "src"
            sub.mkdir()
            (sub / "not-indexed.txt").touch()
            for name in ("one", "two", "three", "four"):
                (root / name).touch()
            first, more = folder_page(root, root, limit=3)
            second, after = folder_page(root, root, offset=3, limit=3)
            self.assertTrue(more)
            self.assertFalse(after)
            self.assertEqual({p.name for _,p in first+second}, {"src", "one", "two", "three", "four"})
            self.assertFalse(in_workspace(root.parent, root))
            with self.assertRaises(ValueError):
                folder_page(root.parent, root)

    def test_symlinks_are_listed_but_not_followed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            external = root / "other"
            external.mkdir()
            workspace = root / "project"
            workspace.mkdir()
            link = workspace / "alias"
            try:
                link.symlink_to(external, target_is_directory=True)
            except OSError:
                self.skipTest("OS does not permit creating symlinks")
            self.assertEqual(folder_page(workspace, workspace)[0], [("link", link)])
            self.assertFalse(in_workspace(link, workspace))
            with self.assertRaises(ValueError):
                folder_page(link, workspace)

    def test_command_entrypoint(self):
        entrypoint = Path(__file__).resolve().parents[1] / "app" / "editor.py"
        result = subprocess.run([sys.executable, str(entrypoint), "--version"],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), "Obscure Project 0.3.0")


@unittest.skipUnless(os.environ.get("DISPLAY") or sys.platform in {"win32", "darwin"}, "GUI display not available")
class GuiTests(unittest.TestCase):
    def test_explorer_and_find(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            (folder / "sub").mkdir()
            source = folder / "sub" / "README.md"
            source.write_text("# Find test\nword WORD", encoding="utf-8")
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = App(root)
            app.open_folder(folder)
            node = app.tree.get_children(app.tree.get_children("")[0])[0]
            self.assertEqual(app.tree.item(node, "text"), "sub")
            self.assertEqual(app.tree.item(app.tree.get_children(node)[0], "text"), "…")
            app.tree.focus(node)
            app.expand_node()
            child = app.tree.get_children(node)[0]
            self.assertEqual(app.tree.item(child, "text"), "README.md")
            doc = app.new(source)
            app.query.set("word")
            self.assertTrue(app.find_next())
            self.assertEqual(str(doc.editor.tag_ranges("sel")[0]), "2.0")
            self.assertTrue(app.find_next())
            self.assertEqual(str(doc.editor.tag_ranges("sel")[0]), "2.5")

    def test_click_file_evicts_only_untouched_startup_tab(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            source = folder / "abc.txt"
            source.write_text("opened")
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = App(root)
            automatic = app.new(placeholder=True)
            intentional = app.new()
            app.open_folder(folder)
            root.update()
            root_iid = app.tree.get_children()[0]
            file_iid = app.tree.get_children(root_iid)[0]
            x, y, width, height = app.tree.bbox(file_iid)
            app.tree.event_generate("<ButtonRelease-1>", x=x + width // 2, y=y + height // 2)
            root.update()
            self.assertEqual(app.current().path, source)
            self.assertNotIn(str(automatic.frame), app.docs)
            self.assertIn(str(intentional.frame), app.docs)
            self.assertEqual(len(app.tabs.tabs()), 2)

    def test_editing_startup_tab_protects_draft_when_opening_file(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "folder.txt"
            source.write_text("from disk")
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = App(root)
            draft = app.new(placeholder=True)
            draft.editor.insert("1.0", "rascunho")
            app.new(source)
            self.assertEqual(draft.editor.get("1.0", "end-1c"), "rascunho")
            self.assertIn(str(draft.frame), app.tabs.tabs())

    def test_close_icon_respects_unsaved_cancel_and_closes_last_tab(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = App(root)
        draft = app.new(placeholder=True)
        draft.editor.insert("1.0", "rascunho")
        root.update()
        hits = ((x, y) for y in range(min(app.tabs.winfo_height(), 60))
                for x in range(min(app.tabs.winfo_width(), 260))
                if str(app.tabs.identify(x, y)).split(".")[-1] == "close")
        center = next(hits, None)
        self.assertIsNotNone(center, "Expected a clickable close element")
        x, y = center
        with patch("editor.messagebox.askyesnocancel", side_effect=[None, False]) as prompt:
            app.tabs.event_generate("<ButtonPress-1>", x=x, y=y)
            app.tabs.event_generate("<ButtonRelease-1>", x=x, y=y)
            self.assertIs(app.current(), draft)
            self.assertEqual(draft.editor.get("1.0", "end-1c"), "rascunho")
            app.tabs.event_generate("<ButtonPress-1>", x=x, y=y)
            app.tabs.event_generate("<ButtonRelease-1>", x=x, y=y)
            self.assertIsNone(app.current())
            self.assertEqual(app.tabs.tabs(), ())
            self.assertEqual(prompt.call_count, 2)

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
