"""Obscure Project: a standalone, source-informed Tk code editor."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from io import StringIO
import json
import keyword
from pathlib import Path
import re
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk
import token
import tokenize

VERSION = "0.1.0"
SOURCE_THEME = Path(__file__).resolve().parents[1] / "code-oss/extensions/theme-defaults/themes/dark_plus.json"
FALLBACK = {
    "editor.background": "#1e1e1e",
    "editor.foreground": "#d4d4d4",
    "editor.selectionBackground": "#264f78",
    "editorLineNumber.foreground": "#858585",
    "sideBar.background": "#252526",
    "statusBar.background": "#007acc",
    "statusBar.foreground": "#ffffff",
    "tab.inactiveBackground": "#2d2d2d",
    "tab.activeBackground": "#1e1e1e",
}
SYNTAX = {"comment": "#6a9955", "string": "#ce9178", "keyword": "#569cd6", "number": "#b5cea8"}
_JSONC = re.compile(r'("(?:\\.|[^"\\])*")|(/\*.*?\*/|//[^\n]*)', re.S)
_TRAILING_COMMA = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])')


def load_theme(path: Path, seen: frozenset[Path] = frozenset()) -> dict[str, str]:
    """Load VS Code's palette (including parent theme links), not its runtime."""
    path = path.resolve()
    if path in seen:
        raise ValueError("Theme include cycle")
    raw = path.read_text(encoding="utf-8-sig")
    content = _JSONC.sub(lambda m: m[1] if m[1] else " ", raw)
    data = json.loads(_TRAILING_COMMA.sub(lambda m: m[1] or "", content))
    if not isinstance(data, dict):
        raise ValueError("Expected a theme object")
    include = data.get("include")
    palette = load_theme(path.parent / include, seen | {path}) if isinstance(include, str) else {}
    for key, value in data.get("colors", {}).items():
        if isinstance(value, str) and re.fullmatch(r"#[\da-fA-F]{6}(?:[\da-fA-F]{2})?", value):
            palette[key] = value[:7]  # Tk does not accept alpha.
    return palette


def choose_theme() -> tuple[dict[str, str], bool]:
    try:
        return {**FALLBACK, **load_theme(SOURCE_THEME)}, True
    except (OSError, ValueError, TypeError, AttributeError):
        return FALLBACK.copy(), False


def detected_format(data: bytes) -> tuple[str, str, str]:
    encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    text = data.decode(encoding)
    if "\0" in text:
        raise ValueError("Arquivo binário não suportado.")
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    newline = "\r\n" if crlf > lf and crlf >= cr else "\r" if cr > lf else "\n"
    return text.replace("\r\n", "\n").replace("\r", "\n"), encoding, newline


def write_text(path: Path, text: str, encoding: str, newline: str) -> None:
    """Stage the save beside the target so a failed write preserves the original."""
    destination = path.resolve()
    contents = text.replace("\n", newline).encode(encoding)
    scratch: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".obscure-", dir=destination.parent, delete=False) as handle:
            scratch = Path(handle.name)
            handle.write(contents)
        if destination.exists():
            scratch.chmod(destination.stat().st_mode & 0o777)
        scratch.replace(destination)
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


def python_tokens(text: str):
    try:
        for entry in tokenize.generate_tokens(StringIO(text).readline):
            tag = {tokenize.COMMENT: "comment", token.STRING: "string", token.NUMBER: "number"}.get(entry.type)
            if entry.type == token.NAME and keyword.iskeyword(entry.string):
                tag = "keyword"
            if tag:
                yield tag, entry.start, entry.end
    except (tokenize.TokenError, SyntaxError):
        pass


GENERIC = re.compile(
    r'(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)|'
    r'(?P<string>"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`)|'
    r'(?P<keyword>\b(?:async|await|break|case|class|const|continue|default|else|enum|export|false|fn|for|function|if|impl|import|let|match|mod|mut|null|pub|return|struct|switch|trait|true|type|use|var|while)\b)|'
    r'(?P<number>\b(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?)\b)'
)
GENERIC_TYPES = {".js", ".jsx", ".ts", ".tsx", ".json", ".jsonc", ".rs", ".java", ".cs", ".c", ".cpp", ".h", ".go", ".rt"}


@dataclass
class Document:
    frame: ttk.Frame
    editor: tk.Text
    gutter: tk.Canvas
    path: Path | None = None
    encoding: str = "utf-8"
    newline: str = "\n"
    dirty: bool = False
    highlight_after: str | None = None


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.colors, self.upstream = choose_theme()
        self.docs: dict[str, Document] = {}
        root.title("Obscure Project")
        root.geometry("1050x680")
        root.minsize(450, 300)
        root.configure(background=self.colors["editor.background"])
        root.protocol("WM_DELETE_WINDOW", self.exit)
        system_fixed = font.nametofont("TkFixedFont")
        self.font = system_fixed.copy()
        self.font.configure(size=12)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background=self.colors["editor.background"])
        style.configure("TNotebook", background=self.colors["sideBar.background"], borderwidth=0)
        style.configure("TNotebook.Tab", padding=(12, 6), background=self.colors["tab.inactiveBackground"], foreground=self.colors["editor.foreground"])
        style.map("TNotebook.Tab", background=[("selected", self.colors["tab.activeBackground"])])
        style.configure("Vertical.TScrollbar", background=self.colors["sideBar.background"], troughcolor=self.colors["editor.background"])
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True)
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab)
        self.tabs.bind("<Button-2>", self.middle_close)
        self.status = tk.StringVar()
        tk.Label(root, textvariable=self.status, anchor="e", padx=10, pady=3, background=self.colors["statusBar.background"], foreground=self.colors["statusBar.foreground"]).pack(fill="x")
        menu = tk.Menu(root)
        filemenu = tk.Menu(menu, tearoff=False)
        actions = (
            ("Novo arquivo", "Ctrl+N", "<Control-n>", self.new),
            ("Abrir…", "Ctrl+O", "<Control-o>", self.open),
            ("Salvar", "Ctrl+S", "<Control-s>", self.save),
            ("Salvar como…", "Ctrl+Shift+S", "<Control-Shift-S>", self.save_as),
            ("Fechar aba", "Ctrl+W", "<Control-w>", self.close),
            ("Sair", "Ctrl+Q", "<Control-q>", self.exit),
        )
        for label, shortcut, binding, action in actions:
            filemenu.add_command(label=label, accelerator=shortcut, command=action)
            root.bind(binding, lambda _event, action=action: (action(), "break")[1])
        menu.add_cascade(label="Arquivo", menu=filemenu)
        root.config(menu=menu)

    def current(self) -> Document | None:
        return self.docs.get(self.tabs.select())

    def new(self, path: Path | None = None) -> Document | None:
        content, encoding, newline = "", "utf-8", "\n"
        if path is not None:
            try:
                path = path.resolve()
                for key, existing in self.docs.items():
                    if path == existing.path:
                        self.tabs.select(key)
                        return existing
                content, encoding, newline = detected_format(path.read_bytes())
            except (OSError, ValueError) as exc:
                messagebox.showerror("Não foi possível abrir", str(exc), parent=self.root)
                return None
        frame = ttk.Frame(self.tabs)
        gutter = tk.Canvas(frame, width=54, borderwidth=0, highlightthickness=0,
                           background=self.colors["editor.background"])
        gutter.pack(side="left", fill="y")
        scroll = ttk.Scrollbar(frame)
        scroll.pack(side="right", fill="y")
        editor = tk.Text(frame, undo=True, maxundo=500, wrap="none", borderwidth=0,
                         highlightthickness=0, padx=6, pady=4, font=self.font,
                         background=self.colors["editor.background"], foreground=self.colors["editor.foreground"],
                         insertbackground=self.colors["editor.foreground"], selectbackground=self.colors["editor.selectionBackground"],
                         tabs=(self.font.measure("    "),))
        doc = Document(frame, editor, gutter, path, encoding, newline)
        scroll.configure(command=editor.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=editor.xview)
        horizontal.pack(side="bottom", fill="x")
        editor.pack(fill="both", expand=True)
        editor.configure(yscrollcommand=lambda first, last: (scroll.set(first, last), self.redraw(doc)),
                         xscrollcommand=horizontal.set)
        for tag, color in SYNTAX.items():
            editor.tag_configure(tag, foreground=color)
        editor.tag_raise("sel")
        editor.insert("1.0", content)
        editor.mark_set("insert", "1.0")
        editor.edit_reset()
        editor.edit_modified(False)
        editor.bind("<<Modified>>", lambda _e: self.modified(doc))
        editor.bind("<Configure>", lambda _e: self.redraw(doc))
        editor.bind("<KeyRelease>", lambda _e: self.refresh())
        editor.bind("<ButtonRelease-1>", lambda _e: self.refresh())
        self.docs[str(frame)] = doc
        self.tabs.add(frame, text=self.label(doc))
        self.tabs.select(frame)
        editor.focus_set()
        self.schedule_highlight(doc)
        self.refresh()
        return doc

    def redraw(self, doc: Document) -> None:
        text, canvas = doc.editor, doc.gutter
        canvas.delete("all")
        index = text.index("@0,0")
        while (box := text.dlineinfo(index)) is not None:
            line = index.split(".")[0]
            canvas.create_text(46, box[1], anchor="ne", text=line, font=self.font,
                               fill=self.colors["editorLineNumber.foreground"])
            following = text.index(f"{index}+1line")
            if following == index or text.compare(following, ">=", "end"):
                break
            index = following

    def modified(self, doc: Document) -> None:
        if doc.editor.edit_modified():
            doc.dirty = True
            doc.editor.edit_modified(False)
            self.tabs.tab(doc.frame, text=self.label(doc))
            self.schedule_highlight(doc)
            self.refresh()

    def schedule_highlight(self, doc: Document) -> None:
        if doc.highlight_after is not None:
            self.root.after_cancel(doc.highlight_after)
        doc.highlight_after = self.root.after(160, lambda: self.highlight(doc))

    def highlight(self, doc: Document) -> None:
        doc.highlight_after = None
        editor = doc.editor
        for tag in SYNTAX:
            editor.tag_remove(tag, "1.0", "end")
        # Keep typing responsive by avoiding whole-buffer processing on large files.
        count = editor.count("1.0", "end-1c", "chars")
        if count and count[0] > 180_000:
            return
        extension = doc.path.suffix.lower() if doc.path else ""
        text = editor.get("1.0", "end-1c")
        if extension in (".py", ".pyw"):
            for tag, start, end in python_tokens(text):
                editor.tag_add(tag, f"{start[0]}.{start[1]}", f"{end[0]}.{end[1]}")
        elif extension in GENERIC_TYPES:
            for match in GENERIC.finditer(text):
                editor.tag_add(match.lastgroup, f"1.0+{match.start()} chars", f"1.0+{match.end()} chars")

    @staticmethod
    def label(doc: Document) -> str:
        return ("● " if doc.dirty else "") + (doc.path.name if doc.path else "Sem título")

    def on_tab(self, _event: tk.Event) -> None:
        if doc := self.current():
            doc.editor.focus_set()
            self.redraw(doc)
        self.refresh()

    def refresh(self) -> None:
        doc = self.current()
        if doc:
            row, col = doc.editor.index("insert").split(".")
            kind = {"\n": "LF", "\r\n": "CRLF", "\r": "CR"}[doc.newline]
            language = "Rattle    " if doc.path and doc.path.suffix.lower() == ".rt" else ""
            self.status.set(f"Ln {row}, Col {int(col) + 1}    {language}{doc.encoding.upper()}    {kind}")
            self.root.title(f"{self.label(doc)} | Obscure Project")
        else:
            self.status.set("Obscure Project")
            self.root.title("Obscure Project")

    def open(self) -> None:
        selection = filedialog.askopenfilenames(parent=self.root, title="Abrir arquivos")
        for name in selection:
            self.new(Path(name))

    def save(self, doc: Document | None = None, *, save_as: bool = False) -> bool:
        doc = doc or self.current()
        if doc is None:
            return False
        path = doc.path
        if path is None or save_as:
            name = filedialog.asksaveasfilename(parent=self.root, title="Salvar como",
                                                initialfile=path.name if path else "untitled.txt")
            if not name:
                return False
            path = Path(name)
        try:
            path = path.resolve()
            if any(other is not doc and other.path == path for other in self.docs.values()):
                raise ValueError("O arquivo já está aberto em outra aba.")
            write_text(path, doc.editor.get("1.0", "end-1c"), doc.encoding, doc.newline)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Não foi possível salvar", str(exc), parent=self.root)
            return False
        doc.path, doc.dirty = path, False
        doc.editor.edit_modified(False)
        self.tabs.tab(doc.frame, text=self.label(doc))
        self.schedule_highlight(doc)
        self.refresh()
        return True

    def save_as(self) -> None:
        self.save(save_as=True)

    def confirm_close(self, doc: Document) -> bool:
        if not doc.dirty and not doc.editor.edit_modified():
            return True
        decision = messagebox.askyesnocancel("Alterações não salvas", f"Salvar {self.label(doc)} antes de fechar?", parent=self.root)
        return decision is False or (decision is True and self.save(doc))

    def close(self, doc: Document | None = None) -> None:
        doc = doc or self.current()
        if doc is not None and self.confirm_close(doc):
            if doc.highlight_after is not None:
                self.root.after_cancel(doc.highlight_after)
            del self.docs[str(doc.frame)]
            doc.frame.destroy()
            if not self.docs:
                self.new()
            self.refresh()

    def middle_close(self, event: tk.Event) -> str | None:
        try:
            doc = self.docs[self.tabs.tabs()[self.tabs.index(f"@{event.x},{event.y}")]]
        except tk.TclError:
            return None
        self.close(doc)
        return "break"

    def exit(self) -> None:
        for doc in list(self.docs.values()):
            if not self.confirm_close(doc):
                return
        self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Editor de código leve")
    parser.add_argument("--version", action="version", version=f"Obscure Project {VERSION}")
    parser.add_argument("--theme-status", action="store_true", help="Verificar a origem do tema sem abrir a janela")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args(argv)
    if args.theme_status:
        _, upstream = choose_theme()
        print("Code - OSS: tema carregado" if upstream else "Paleta incorporada (tema Code - OSS indisponível)")
        return 0
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"Não foi possível abrir a interface gráfica: {exc}", file=sys.stderr)
        return 1
    app = App(root)
    for path in args.files:
        app.new(path)
    if not app.docs:
        app.new()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
