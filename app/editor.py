"""Obscure Project: a standalone, source-informed Tk code editor."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

from design import Workbench
from file_io import detected_format, write_text
from plugin_ui import PluginMenu
from markdown_preview import MarkdownPreview, is_markdown
from syntax import SYNTAX, python_tokens, source_kind, syntax_pattern
from themes import FALLBACK, SOURCE_THEME, choose_theme, load_theme
from workspace import PAGE, folder_page, in_workspace, linklike

VERSION = "0.3.0"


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
    startup_placeholder: bool = False


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.colors, self.upstream = choose_theme()
        self.plugins = PluginMenu(self)
        self.colors.update(self.plugins.palette())
        self.docs: dict[str, Document] = {}
        root.title("Obscure Project")
        root.geometry("1050x680")
        root.minsize(450, 300)
        root.configure(background=self.colors["editor.background"])
        root.protocol("WM_DELETE_WINDOW", self.exit)
        system_fixed = font.nametofont("TkFixedFont")
        self.font = system_fixed.copy()
        self.font.configure(size=12)
        self.ui = Workbench(root, self.colors, open_folder=self.open_folder,
                            show_find=self.show_find, new_file=self.new, open_file=self.open)
        self.style = self.ui.style
        self._close_images = self._make_close_element()
        self._pressed_close: Document | None = None
        self.panes, self.tree = self.ui.panes, self.ui.tree
        self.tree.bind("<<TreeviewOpen>>", self.expand_node)
        self.tree.bind("<ButtonRelease-1>", self.activate_node)
        self.tree.bind("<Return>", self.activate_node)
        self.workspace = None
        self.nodes = {}
        self.findbar = self.ui.findbar
        ttk.Label(self.findbar, text="Localizar:", padding=(8, 0)).pack(side="left")
        self.query = tk.StringVar()
        self.find_entry = ttk.Entry(self.findbar, textvariable=self.query, style="Obscure.TEntry")
        self.find_entry.pack(side="left", fill="x", expand=True)
        self.find_entry.bind("<Return>", lambda _e: (self.find_next(), "break")[1])
        self.find_entry.bind("<Escape>", lambda _e: (self.hide_find(), "break")[1])
        ttk.Button(self.findbar, text="Próxima", command=self.find_next, style="Obscure.TButton").pack(side="left", padx=(6, 2))
        ttk.Button(self.findbar, text="Fechar", command=self.hide_find, style="Obscure.TButton").pack(side="left", padx=(2, 8))
        self.tabs = self.ui.tabs
        self.tabs.configure(style="Obscure.TNotebook")
        self.tabs.enable_traversal()
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab)
        self.tabs.bind("<Button-2>", self.middle_close)
        self.tabs.bind("<ButtonPress-1>", self.press_close)
        self.tabs.bind("<ButtonRelease-1>", self.release_close)
        self.status = self.ui.status
        self.markdown = MarkdownPreview(self.tabs, self.colors)
        menu = self.menu = tk.Menu(root)
        filemenu = tk.Menu(menu, tearoff=False)
        actions = (
            ("Novo arquivo", "Ctrl+N", "<Control-n>", self.new),
            ("Abrir…", "Ctrl+O", "<Control-o>", self.open),
            ("Abrir pasta…", "Ctrl+Shift+O", "<Control-Shift-O>", self.open_folder),
            ("Salvar", "Ctrl+S", "<Control-s>", self.save),
            ("Salvar como…", "Ctrl+Shift+S", "<Control-Shift-S>", self.save_as),
            ("Fechar aba", "Ctrl+W", "<Control-w>", self.close),
            ("Sair", "Ctrl+Q", "<Control-q>", self.exit),
        )
        for label, shortcut, binding, action in actions:
            filemenu.add_command(label=label, accelerator=shortcut, command=action)
            root.bind(binding, lambda _event, action=action: (action(), "break")[1])
        menu.add_cascade(label="Arquivo", menu=filemenu)
        editmenu = tk.Menu(menu, tearoff=False)
        editmenu.add_command(label="Localizar…", accelerator="Ctrl+F", command=self.show_find)
        editmenu.add_command(label="Localizar próxima", accelerator="F3", command=self.find_next)
        menu.add_cascade(label="Editar", menu=editmenu)
        view = tk.Menu(menu, tearoff=False)
        view.add_command(label="Prévia Markdown", accelerator="Ctrl+Shift+M", command=self.preview_markdown)
        menu.add_cascade(label="Visualizar", menu=view)
        root.bind("<Control-Shift-M>", lambda _event: (self.preview_markdown(), "break")[1])
        root.bind("<Control-f>", lambda _e: (self.show_find(), "break")[1])
        root.bind("<F3>", lambda _e: (self.find_next(), "break")[1])
        self.plugins.attach(menu)
        root.config(menu=menu)

    def preview_markdown(self):
        doc = self.current()
        if doc is None or not is_markdown(doc.path):
            self.status.set("Abra um README ou arquivo Markdown para ver a prévia.")
        elif self.markdown.visible:
            self.markdown.close()
        else:
            self.markdown.show(doc)

    def _make_close_element(self):
        image = tk.PhotoImage(master=self.root, width=17, height=13)
        hover = tk.PhotoImage(master=self.root, width=17, height=13)
        hover.put(self.colors["editor.selectionBackground"], to=(0, 0, 17, 13))
        for i in range(7):
            for x in (5 + i, 11 - i):
                for icon in (image, hover):
                    icon.put(self.colors["editor.foreground"], to=(x, 3 + i, x + 1, 4 + i))

        self.style.element_create("ObscureNotebook.close", "image", image,
                                  ("active", hover), sticky="")
        self.style.layout("Obscure.TNotebook.Tab", [
            ("Notebook.tab", {"sticky": "nswe", "children": [
                ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
                    ("Notebook.focus", {"side": "top", "sticky": "nswe", "children": [
                        ("Notebook.label", {"side": "left", "sticky": ""}),
                        ("ObscureNotebook.close", {"side": "left", "sticky": ""}),
                    ]}),
                ]}),
            ]}),
        ])
        return image, hover  # Tk photos must stay live while tabs use them.

    def tab_at(self, x: int, y: int) -> Document | None:
        try:
            index = self.tabs.index(f"@{x},{y}")
            return self.docs[self.tabs.tabs()[index]] if index is not None else None
        except (tk.TclError, IndexError, KeyError):
            return None

    def close_at(self, event: tk.Event) -> Document | None:
        if str(self.tabs.identify(event.x, event.y)).split(".")[-1] == "close":
            return self.tab_at(event.x, event.y)
        return None

    def press_close(self, event: tk.Event) -> str | None:
        self._pressed_close = self.close_at(event)
        return "break" if self._pressed_close is not None else None

    def release_close(self, event: tk.Event) -> str | None:
        pressed, self._pressed_close = self._pressed_close, None
        if pressed is None:
            return None
        if self.close_at(event) is pressed:
            self.close(pressed)
        return "break"

    def show_find(self):
        if not self.current():
            return
        self.findbar.pack(before=self.tabs, fill="x")
        self.find_entry.focus_set()
        self.find_entry.selection_range(0, "end")

    def hide_find(self):
        self.findbar.pack_forget()
        if self.current():
            self.current().editor.focus_set()

    def find_next(self):
        doc, query = self.current(), self.query.get()
        if not doc or not query:
            self.show_find()
            return False
        text = doc.editor
        start = str(text.tag_ranges("sel")[-1]) if text.tag_ranges("sel") else text.index("insert")
        end = "end-1c"
        index = text.search(query, start, stopindex=end, exact=True, nocase=True)
        if not index:
            index = text.search(query, "1.0", stopindex=end, exact=True, nocase=True)
        if not index:
            self.status.set("Nenhuma ocorrência encontrada.")
            return False
        finish = f"{index}+{len(query)} chars"
        text.tag_remove("sel", "1.0", "end")
        text.tag_add("sel", index, finish)
        text.mark_set("insert", finish)
        text.see(index)
        return True

    def open_folder(self, path=None):
        if path is None:
            name = filedialog.askdirectory(parent=self.root, title="Abrir pasta")
            if not name:
                return
            path = Path(name)
        try:
            if linklike(path):
                raise ValueError("Escolha a pasta original, não um link.")
            folder = path.resolve(strict=True)
            if not folder.is_dir():
                raise ValueError("Selecione uma pasta.")
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Não foi possível abrir a pasta", str(exc), parent=self.root)
            return
        self.workspace = folder
        self.ui.set_workspace(folder)
        for child in self.tree.get_children():
            self.tree.delete(child)
        self.nodes.clear()
        node = self.tree.insert("", "end", text=folder.name or str(folder), image=self.ui.file_icon("dir"), open=True)
        self.nodes[node] = ("dir", folder, 0)
        self.load_branch(node, folder)

    def load_branch(self, node, path, offset=0):
        try:
            rows, more = folder_page(path, self.workspace, offset)
        except (OSError, ValueError) as exc:
            self.status.set(f"Não foi possível listar: {exc}")
            return
        for kind, child in rows:
            new = self.tree.insert(node, "end", text=child.name + (" ↗" if kind == "link" else ""), image=self.ui.file_icon(kind))
            self.nodes[new] = (kind, child, 0)
            if kind == "dir":
                self.tree.insert(new, "end", text="…", tags=("pending",))
        if more:
            new = self.tree.insert(node, "end", text="Mostrar mais…")
            self.nodes[new] = ("more", path, offset + PAGE)

    def expand_node(self, _event=None):
        node = self.tree.focus()
        children = self.tree.get_children(node)
        if children and "pending" in self.tree.item(children[0], "tags"):
            self.tree.delete(children[0])
            self.load_branch(node, self.nodes[node][1])

    def activate_node(self, event):
        node = self.tree.identify_row(event.y) if getattr(event, "num", None) == 1 else self.tree.focus()
        if node not in self.nodes:
            return
        kind, path, offset = self.nodes[node]
        if kind == "dir":
            return
        if kind == "more":
            parent = self.tree.parent(node)
            self.nodes.pop(node)
            self.tree.delete(node)
            self.load_branch(parent, path, offset)
        elif kind == "file" and in_workspace(path, self.workspace):
            self.new(path)
        elif kind == "link":
            self.status.set("Link não seguido pelo explorador.")
        return "break"

    def current(self) -> Document | None:
        return self.docs.get(self.tabs.select())

    def new(self, path: Path | None = None, *, placeholder: bool = False) -> Document | None:
        content, encoding, newline = "", "utf-8", "\n"
        if path is not None:
            try:
                path = path.resolve()
                for key, existing in self.docs.items():
                    if path == existing.path:
                        self.tabs.select(key)
                        return existing
                content, encoding, newline = detected_format(path.read_bytes(), suffix=path.suffix)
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
        doc = Document(frame, editor, gutter, path, encoding, newline, startup_placeholder=placeholder)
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
        if path is not None:
            self.dismiss_startup_placeholder()
        editor.focus_set()
        self.schedule_highlight(doc)
        self.refresh()
        return doc

    def dismiss_startup_placeholder(self) -> None:
        for blank in list(self.docs.values()):
            if (blank.startup_placeholder and blank.path is None and not blank.dirty
                    and not blank.editor.edit_modified() and not blank.editor.get("1.0", "end-1c")):
                self.remove_document(blank)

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
            if self.markdown.visible and self.current() is doc and is_markdown(doc.path):
                self.markdown.schedule(doc)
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
        elif (pattern := syntax_pattern(doc.path)) is not None:
            for match in pattern.finditer(text):
                editor.tag_add(match.lastgroup, f"1.0+{match.start()} chars", f"1.0+{match.end()} chars")

    @staticmethod
    def label(doc: Document) -> str:
        return ("● " if doc.dirty else "") + (doc.path.name if doc.path else "Sem título")

    def on_tab(self, _event: tk.Event) -> None:
        active = self.current()
        if self.markdown.visible:
            if active and is_markdown(active.path):
                self.markdown.schedule(active)
            else:
                self.markdown.close()
        if doc := active:
            doc.editor.focus_set()
            self.redraw(doc)
        self.refresh()

    def refresh(self) -> None:
        doc = self.current()
        self.ui.set_document(doc.path if doc else None, has_document=doc is not None, dirty=bool(doc and doc.dirty))
        if doc:
            row, col = doc.editor.index("insert").split(".")
            kind = {"\n": "LF", "\r\n": "CRLF", "\r": "CR"}[doc.newline]
            language = source_kind(doc.path) + "    "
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
            self.remove_document(doc)
            if not self.docs:
                self.hide_find()
            self.refresh()

    def remove_document(self, doc: Document) -> None:
        if doc.highlight_after is not None:
            self.root.after_cancel(doc.highlight_after)
        del self.docs[str(doc.frame)]
        doc.frame.destroy()

    def middle_close(self, event: tk.Event) -> str | None:
        if doc := self.tab_at(event.x, event.y):
            self.close(doc)
            return "break"
        return None

    def exit(self) -> None:
        for doc in list(self.docs.values()):
            if not self.confirm_close(doc):
                return
        self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Editor de código leve")
    parser.add_argument("--version", action="version", version=f"Obscure Project {VERSION}")
    parser.add_argument("--theme-status", action="store_true", help="Verificar a origem do tema sem abrir a janela")
    parser.add_argument("--self-check", type=Path, metavar="RELATORIO", help="Verificar a interface e gravar um relatório de teste")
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
        if path.is_dir():
            app.open_folder(path)
        else:
            app.new(path)
    if not app.docs:
        app.refresh()
    if args.self_check is not None:
        try:
            root.update_idletasks()
            root.update()
            report = f"Obscure Project {VERSION}\nCode - OSS: {app.upstream}\nAbas: {len(app.tabs.tabs())}\n"
            with args.self_check.open("x", encoding="utf-8") as stream:
                stream.write(report)
        finally:
            root.destroy()
        return 0 if app.upstream else 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
