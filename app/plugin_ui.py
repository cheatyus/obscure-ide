"""Optional, data-only extension menus. Nothing from a plugin is executed."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from plugins import export_plugin, load_plugin


def _storage() -> Path:
    if os.name == "nt" and (base := os.environ.get("LOCALAPPDATA")):
        return Path(base) / "ObscureProject"
    return Path.home() / ".obscure-project"


def _atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, encoding="utf-8", mode="w") as stream:
            tmp = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False)
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


class PluginMenu:
    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.directory = _storage()
        self.packages = {}
        try:
            for path in self.directory.glob("*.obscure-plugin"):
                if len(self.packages) >= 64:
                    break
                try:
                    item = load_plugin(path)
                    self.packages[item["id"]] = item
                except (OSError, ValueError):
                    pass
        except OSError:
            pass
    def attach(self, parent: tk.Menu):
        self.menu = tk.Menu(parent, tearoff=False)
        parent.add_cascade(label="Extensões", menu=self.menu)
        self.refresh()

    def refresh(self):
        self.menu.delete(0, "end")
        self.menu.add_command(label="Importar tema/snippets…", command=self.import_package)
        self.menu.add_command(label="Inserir snippet…", command=self.insert_snippet)
        themes = tk.Menu(self.menu, tearoff=False)
        themes.add_command(label="Dark+ padrão", command=lambda: self.set_theme(None))
        for package in self.packages.values():
            for name in package["themes"]:
                themes.add_command(label=f"{name} ({package['name']})", command=lambda p=package, n=name: self.set_theme([p["id"], n]))
        self.menu.add_cascade(label="Selecionar tema", menu=themes)
        exports = tk.Menu(self.menu, tearoff=False)
        for package in self.packages.values():
            exports.add_command(label=package["name"], command=lambda p=package: self.export_package(p))
        self.menu.add_cascade(label="Exportar extensão", menu=exports, state="normal" if self.packages else "disabled")

    def palette(self):
        try:
            selected = json.loads((self.directory / "theme.json").read_text(encoding="utf-8"))
            if isinstance(selected, list) and len(selected) == 2 and all(isinstance(v, str) for v in selected):
                return self.packages[selected[0]]["themes"][selected[1]]
        except (OSError, ValueError, KeyError):
            pass
        return {}

    def set_theme(self, choice):
        try:
            _atomic_json(self.directory / "theme.json", choice)
        except OSError as exc:
            messagebox.showerror("Extensões", str(exc), parent=self.root)
            return
        messagebox.showinfo("Tema selecionado", "Feche e reabra o Obscure para aplicar o tema.", parent=self.root)

    def import_package(self):
        source = filedialog.askopenfilename(
            parent=self.root, title="Importar tema ou snippets",
            filetypes=[("Extensões compatíveis", ("*.vsix", "*.obscure-plugin")), ("Todos os arquivos", "*")],
        )
        if not source:
            return
        try:
            package = load_plugin(Path(source))
            key = package["id"]
            if key in self.packages and not messagebox.askyesno(
                "Substituir extensão", f"Atualizar {package['name']}?", parent=self.root
            ):
                return
            if key not in self.packages and len(self.packages) >= 64:
                raise ValueError("Limite de 64 extensões instaladas.")
            target = hashlib.sha256(key.encode("utf-8")).hexdigest() + ".obscure-plugin"
            self.directory.mkdir(parents=True, exist_ok=True)
            export_plugin(package, self.directory / target)
            self.packages[key] = package
            self.refresh()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Não foi possível importar", str(exc), parent=self.root)

    def export_package(self, package):
        target = filedialog.asksaveasfilename(parent=self.root, title="Exportar extensão",
                                               defaultextension=".obscure-plugin",
                                               filetypes=[("Extensão Obscure", "*.obscure-plugin")])
        if target:
            try:
                export_plugin(package, Path(target))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Não foi possível exportar", str(exc), parent=self.root)

    def insert_snippet(self):
        doc = self.app.current()
        if not doc:
            return
        snippets = [(package["name"], s) for package in self.packages.values() for s in package["snippets"]]
        if not snippets:
            messagebox.showinfo("Snippets", "Importe uma extensão que contenha snippets.", parent=self.root)
            return
        window = tk.Toplevel(self.root)
        window.title("Inserir snippet")
        window.transient(self.root)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        items = tk.Listbox(frame, width=66, height=12, exportselection=False)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=items.yview)
        items.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        items.pack(fill="both", expand=True)
        for package, snippet in snippets:
            items.insert("end", f"{snippet['prefix']}   {snippet['name']}   [{package}]")
        items.selection_set(0)
        items.focus_set()

        def insert(_event=None):
            selected = items.curselection()
            if selected and doc.editor.winfo_exists():
                doc.editor.insert("insert", snippets[selected[0]][1]["body"])
                window.destroy()
                doc.editor.focus_set()

        ttk.Button(frame, text="Inserir", command=insert).pack(pady=(6, 0))
        items.bind("<Return>", insert)
        items.bind("<Double-1>", insert)
        window.bind("<Escape>", lambda _event: window.destroy())
