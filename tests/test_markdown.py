import unittest
from pathlib import Path

from markdown_preview import is_markdown, markdown_blocks


class MarkdownTests(unittest.TestCase):
    def test_names(self):
        for name in ("README", "readme.md", "doc.MARKDOWN", "notes.mdown"):
            self.assertTrue(is_markdown(Path(name)), name)
        self.assertFalse(is_markdown(Path("run.ps1")))

    def test_preview_tokens(self):
        content = "# Heading\n- item\n> quote\n~~~ps1\n# literal\n~~~\n<script>"
        self.assertEqual(list(markdown_blocks(content)), [
            ("h1", "Heading"), ("text", "• item"), ("quote", "quote"),
            ("code", "# literal"), ("text", "<script>"),
        ])

    def test_preview_controls_and_welcome(self):
        import tempfile
        import tkinter as tk
        from editor import App
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("GUI display not available")
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as temp:
            readme = Path(temp) / "README.md"
            readme.write_text("# Guia\n## Passos\n- um", encoding="utf-8")
            app = App(root)
            app.refresh()
            root.update()
            self.assertEqual(len(app.tabs.tabs()), 0)
            doc = app.new(readme)
            self.assertIsNotNone(doc)
            root.update()
            app.preview_markdown()
            root.update()
            self.assertTrue(app.markdown.visible)
            self.assertIn("Guia", app.markdown.text.get("1.0", "end"))
            self.assertTrue(app.markdown.text.tag_ranges("h1"))
            app.preview_markdown()
            self.assertFalse(app.markdown.visible)
