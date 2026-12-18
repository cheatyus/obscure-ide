"""Small, text-only Markdown preview: no HTML evaluation or remote assets."""
from __future__ import annotations
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk


def is_markdown(path: Path | None) -> bool:
    return bool(path and (path.suffix.lower() in {".md", ".markdown", ".mdown"} or path.name.lower() == "readme"))


def markdown_blocks(source: str):
    fence = None
    for line in source.splitlines():
        marker = re.match(r"^\s*([~]{3,}|" + chr(96) + r"{3,})", line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
                continue
            if token[0] == fence[0] and len(token) >= len(fence):
                fence = None
                continue
        if fence:
            yield "code", line
        elif match := re.match(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$", line):
            yield "h1" if len(match[1]) == 1 else "h2", match[2]
        elif match := re.match(r"^\s*>\s?(.*)$", line):
            yield "quote", match[1]
        elif match := re.match(r"^(\s*)[-*+]\s+(.*)$", line):
            yield "text", f"{match[1]}• {match[2]}"
        else:
            yield "text", line


class MarkdownPreview:
    def __init__(self, tabs, colors):
        self.tabs = tabs
        self.frame = tk.Frame(tabs.master, background=colors["editor.background"], width=360,
                              highlightthickness=1, highlightbackground=colors.get("sideBar.border", "#454545"))
        self.frame.pack_propagate(False)
        bar = ttk.Frame(self.frame, padding=(12, 7))
        bar.pack(fill="x")
        ttk.Label(bar, text="PRÉVIA MARKDOWN").pack(side="left")
        ttk.Button(bar, text="Fechar", command=self.close).pack(side="right")
        scroll = ttk.Scrollbar(self.frame)
        scroll.pack(side="right", fill="y")
        self.text = tk.Text(self.frame, wrap="word", background=colors["editor.background"],
                            foreground=colors["editor.foreground"], borderwidth=0, highlightthickness=0,
                            padx=16, pady=10, spacing3=4, cursor="arrow", yscrollcommand=scroll.set)
        self.text.pack(fill="both", expand=True)
        scroll.config(command=self.text.yview)
        self.text.tag_configure("h1", font=("TkDefaultFont", 20, "bold"), spacing1=10, spacing3=7)
        self.text.tag_configure("h2", font=("TkDefaultFont", 14, "bold"), spacing1=8)
        self.text.tag_configure("quote", lmargin1=12, lmargin2=12, foreground=colors["editor.foreground"])
        self.text.tag_configure("code", font="TkFixedFont", background=colors["sideBar.background"])
        self.text.configure(font="TkDefaultFont", state="disabled")
        self.visible = False
        self.pending = None

    def close(self):
        if self.pending is not None:
            self.frame.after_cancel(self.pending)
            self.pending = None
        self.frame.pack_forget()
        self.visible = False

    def show(self, doc):
        width = max(215, min(420, self.tabs.winfo_width() // 2))
        self.frame.configure(width=width)
        self.frame.pack(before=self.tabs, side="right", fill="y")
        self.visible = True
        self.render(doc)

    def schedule(self, doc):
        if self.pending is not None:
            self.frame.after_cancel(self.pending)
        self.pending = self.frame.after(240, lambda: self.render(doc))

    def render(self, doc):
        self.pending = None
        if not self.visible or not doc.editor.winfo_exists():
            return
        top = self.text.yview()[0]
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        data = doc.editor.get("1.0", "1.0+160001c")
        for kind, line in markdown_blocks(data[:160000]):
            self.text.insert("end", line + "\n", kind)
        if len(data) > 160000:
            self.text.insert("end", "\nPrévia limitada aos primeiros 160 mil caracteres.")
        self.text.configure(state="disabled")
        self.text.yview_moveto(top)
