"""The editor workbench: native widgets, a compact rail and an explicit visual hierarchy."""
from __future__ import annotations

from pathlib import Path
import sys
import tkinter as tk
from tkinter import font, ttk


def blend(a: str, b: str, ratio: float) -> str:
    """Mix two six-digit theme colors into a solid Tk color."""
    return "#" + "".join(
        f"{round(int(a[i:i+2], 16) * (1-ratio) + int(b[i:i+2], 16) * ratio):02x}"
        for i in (1, 3, 5)
    )


def luminance(color: str) -> float:
    srgb = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= 0.04045 else ((v + .055) / 1.055) ** 2.4 for v in srgb]
    return sum(channel * coefficient for channel, coefficient in zip(linear, (.2126, .7152, .0722)))


def readable(fg: str, bg: str, minimum: float = 4.5) -> str:
    first, second = sorted((luminance(fg), luminance(bg)))
    if (second + .05) / (first + .05) >= minimum:
        return fg
    return "#000000" if luminance(bg) >= .179 else "#ffffff"


def tones(colors: dict[str, str]) -> dict[str, str]:
    editor = colors["editor.background"]
    side = colors.get("sideBar.background", blend(editor, colors["editor.foreground"], .05))
    shell = colors.get("titleBar.activeBackground", blend(side, editor, .65))
    accent = colors.get("focusBorder", colors.get("statusBar.background", "#816df3"))
    rail = colors.get("activityBar.background", shell)
    crumb = colors.get("breadcrumb.background", editor)
    rail_fg = readable(colors.get("activityBar.foreground", colors["editor.foreground"]), rail)
    tree_fg = readable(colors.get("sideBar.foreground", colors["editor.foreground"]), side)
    return {
        "editor": editor, "side": side, "shell": shell, "rail": rail, "crumb": crumb, "accent": accent,
        "fg": readable(colors["editor.foreground"], shell),
        "rail_fg": rail_fg, "tree_fg": tree_fg,
        "subtle": readable(blend(colors["editor.foreground"], shell, .22), shell),
        "crumb_fg": readable(colors.get("breadcrumb.foreground", colors["editor.foreground"]), crumb),
        "border": colors.get("sideBar.border", blend(side, tree_fg, .16)),
        "hover": blend(shell, colors["editor.foreground"], .1),
        "side_hover": blend(side, tree_fg, .10),
        "rail_hover": blend(rail, rail_fg, .10),
        "selection": colors.get("list.activeSelectionBackground", colors["editor.selectionBackground"]),
        "tab": colors.get("tab.inactiveBackground", side),
        "active": colors.get("tab.activeBackground", editor),
        "tab_fg": readable(colors.get("tab.activeForeground", colors["editor.foreground"]), colors.get("tab.activeBackground", editor)),
        "bar": colors.get("statusBar.background", shell),
        "bar_fg": readable(colors.get("statusBar.foreground", colors["editor.foreground"]), colors.get("statusBar.background", shell)),
    }


def _icon(parent, kind: str, color: str) -> tk.PhotoImage:
    """Small hand-drawn glyphs. No image bundle, emoji dependency, or web view."""
    scale = max(1, min(2, round(parent.winfo_fpixels("1i") / 96)))
    n = 18 * scale
    icon = tk.PhotoImage(master=parent, width=n, height=n)
    shapes = {
        "files": [[(6, 2), (14, 2), (16, 4), (16, 13)], [(3, 5), (11, 5), (13, 7), (13, 16), (3, 16), (3, 5)],
                  [(10, 5), (10, 8), (13, 8)]],
        "search": [[(7, 2), (4, 3), (2, 6), (2, 9), (4, 12), (7, 13), (10, 12), (12, 9),
                    (12, 6), (10, 3), (7, 2)], [(11, 11), (16, 16)]],
        "folder": [[(2, 5), (7, 5), (9, 7), (16, 7), (16, 14), (2, 14), (2, 5)]],
        "new": [[(9, 3), (9, 15)], [(3, 9), (15, 9)]],
        "file": [[(5, 2), (11, 2), (14, 5), (14, 16), (5, 16), (5, 2)], [(10, 2), (10, 6), (14, 6)]],
    }
    for shape in shapes[kind]:
        for (x0, y0), (x1, y1) in zip(shape, shape[1:]):
            count = max(abs(x1-x0), abs(y1-y0)) * scale or 1
            for step in range(count + 1):
                x = round(scale*(x0 + (x1-x0)*step/count))
                y = round(scale*(y0 + (y1-y0)*step/count))
                icon.put(color, (x, y, min(x+scale, n), min(y+scale, n)))
    return icon


def _update_style(style, t, typeface):
    style.theme_use("clam")
    bg = t["editor"]
    style.configure("TFrame", background=bg)
    style.configure("TLabel", background=bg, foreground=t["fg"], font=typeface)
    style.configure("Obscure.Side.TFrame", background=t["side"])
    style.configure("Obscure.Find.TFrame", background=t["shell"])
    style.configure("Obscure.TPanedwindow", background=t["border"], sashwidth=4)
    style.configure("Obscure.TNotebook", background=t["shell"], borderwidth=0, padding=0)
    style.configure("Obscure.TNotebook.Tab", padding=(14, 8), font=typeface, background=t["tab"],
                    bordercolor=t["border"], lightcolor=t["tab"], darkcolor=t["tab"])
    style.map("Obscure.TNotebook.Tab",
              background=[("selected", t["active"]), ("active", t["hover"])],
              foreground=[("selected", t["tab_fg"]), ("active", readable(t["fg"], t["hover"])),
                          ("!selected", readable(t["subtle"], t["tab"]))],
              lightcolor=[("selected", t["accent"])],
              darkcolor=[("selected", t["active"])])
    style.configure("Obscure.Treeview", background=t["side"], fieldbackground=t["side"], foreground=t["tree_fg"],
                    borderwidth=0, relief="flat", indent=16, rowheight=26, font=typeface)
    style.map("Obscure.Treeview",
              background=[("selected", t["selection"])],
              foreground=[("selected", readable(t["tree_fg"], t["selection"]))])
    style.configure("TButton", background=t["shell"], foreground=t["fg"], bordercolor=t["border"],
                    lightcolor=t["shell"], darkcolor=t["shell"], padding=(9, 4), font=typeface)
    style.map("TButton", background=[("active", t["hover"])], bordercolor=[("focus", t["accent"])])
    for name, base, hover in (("Obscure.Rail.TButton", t["rail"], t["rail_hover"]),
                              ("Obscure.Side.TButton", t["side"], t["side_hover"])):
        style.configure(name, background=base, lightcolor=base, darkcolor=base, bordercolor=base,
                        padding=(10, 7), borderwidth=1, relief="flat", anchor="center")
        style.map(name, background=[("active", hover), ("selected", hover)], bordercolor=[("focus", t["accent"])])
    style.configure("TEntry", fieldbackground=bg, foreground=readable(t["fg"], bg), insertcolor=readable(t["fg"], bg),
                    bordercolor=t["border"], lightcolor=bg, darkcolor=bg, padding=(6, 4))
    style.map("TEntry", bordercolor=[("focus", t["accent"])])
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar", background=t["side_hover"], troughcolor=bg, bordercolor=bg,
                        arrowcolor=readable(t["subtle"], bg), lightcolor=t["side_hover"], darkcolor=t["side_hover"])


class Workbench:
    """Owns widgets and presentation; the editor retains actions, events, and file state."""

    def __init__(self, root, colors, *, open_folder, show_find, new_file, open_file):
        self.root = root
        self.colors = colors
        self.t = t = tones(colors)
        self.workspace: Path | None = None
        self.document = None
        self.side_visible = True
        self.font = font.nametofont("TkDefaultFont", root=root).copy()
        self.font.configure(size=10, **({"family": "Segoe UI"} if sys.platform.startswith("win") else {}))
        self.bold = self.font.copy()
        self.bold.configure(weight="bold")
        self.small = self.font.copy()
        self.small.configure(size=9)
        self.style = ttk.Style(root)
        _update_style(self.style, t, self.font)
        self.icons = {name: _icon(root, name, t["rail_fg"]) for name in ("files", "search")}
        self.icons.update({name: _icon(root, name, t["tree_fg"]) for name in ("folder", "new", "file")})

        # Bottom bar packs first to remain available at small heights.
        self.status = tk.StringVar(root)
        self.status_context = tk.StringVar(root, value="Sem pasta aberta")
        bar = tk.Frame(root, background=t["bar"])
        bar.pack(side="bottom", fill="x")
        tk.Label(bar, textvariable=self.status_context, padx=10, pady=3, anchor="w", background=t["bar"],
                 foreground=t["bar_fg"], font=self.small).pack(side="left")
        tk.Label(bar, textvariable=self.status, padx=10, pady=3, anchor="e", background=t["bar"],
                 foreground=t["bar_fg"], font=self.small).pack(side="right")

        body = tk.Frame(root, background=t["editor"])
        body.pack(fill="both", expand=True)
        rail = tk.Frame(body, background=t["rail"])
        rail.pack(side="left", fill="y")
        self._rail_mark = tk.Frame(rail, width=2, background=t["accent"])
        self._rail_mark.place(x=0, y=6, height=36)
        self.explorer_button = ttk.Button(rail, text="Explorador", image=self.icons["files"], takefocus=True,
                                          style="Obscure.Rail.TButton", command=self.toggle_explorer)
        self.explorer_button.pack(padx=(2, 0), pady=(5, 0), fill="x")
        self.explorer_button.state(["selected"])
        search_button = ttk.Button(rail, text="Localizar (Ctrl+F)", image=self.icons["search"], takefocus=True,
                                   style="Obscure.Rail.TButton", command=show_find)
        search_button.pack(padx=(2, 0), pady=(1, 0), fill="x")
        self._tooltip(self.explorer_button, "Explorador")
        self._tooltip(search_button, "Localizar (Ctrl+F)")
        tk.Frame(body, width=1, background=t["border"]).pack(side="left", fill="y")

        self.panes = ttk.Panedwindow(body, orient="horizontal", style="Obscure.TPanedwindow")
        self.panes.pack(fill="both", expand=True)
        self.side = side = ttk.Frame(self.panes, width=238, style="Obscure.Side.TFrame")
        main = ttk.Frame(self.panes)
        self.panes.add(side, weight=0)
        self.panes.add(main, weight=1)

        head = tk.Frame(side, background=t["side"])
        head.pack(fill="x", padx=(12, 5), pady=(3, 3))
        tk.Label(head, text="EXPLORADOR", background=t["side"], foreground=t["tree_fg"],
                 font=self.bold, anchor="w").pack(side="left", fill="x", expand=True)
        folder_button = ttk.Button(head, text="Abrir pasta", image=self.icons["folder"],
                                   style="Obscure.Side.TButton", command=open_folder)
        folder_button.pack(side="right")
        new_button = ttk.Button(head, text="Novo arquivo", image=self.icons["new"],
                                style="Obscure.Side.TButton", command=new_file)
        new_button.pack(side="right")
        self._tooltip(folder_button, "Abrir pasta (Ctrl+Shift+O)")
        self._tooltip(new_button, "Novo arquivo (Ctrl+N)")
        tk.Frame(side, height=1, background=t["border"]).pack(fill="x")
        self.tree_area = ttk.Frame(side, style="Obscure.Side.TFrame")
        self.tree_area.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(self.tree_area, style="Obscure.Treeview", show="tree", selectmode="browse")
        self.tree.heading("#0", text="Arquivos do projeto")
        self.tree.column("#0", width=224, minwidth=112, stretch=True)
        scroll = ttk.Scrollbar(self.tree_area, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        self.hint = tk.Frame(self.tree_area, background=t["side"])
        self.hint.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Label(self.hint, text="Nenhuma pasta aberta", anchor="w", background=t["side"], foreground=t["tree_fg"],
                 font=self.bold).pack(fill="x", padx=12, pady=(19, 5))
        tk.Label(self.hint, text="Abra uma pasta para navegar\npelos arquivos do projeto.", justify="left", anchor="w",
                 background=t["side"], foreground=readable(blend(t["tree_fg"], t["side"], .23), t["side"]),
                 font=self.font).pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(self.hint, text="Abrir pasta", command=open_folder).pack(fill="x", padx=12)
        ttk.Button(self.hint, text="Abrir arquivo", command=open_file).pack(fill="x", padx=12, pady=(6, 0))

        self.crumb = tk.StringVar(root, value="Obscure Project")
        tk.Label(main, textvariable=self.crumb, background=t["crumb"], foreground=t["crumb_fg"],
                 padx=12, pady=5, font=self.small, anchor="w").pack(fill="x")
        tk.Frame(main, height=1, background=t["border"]).pack(fill="x")
        self.findbar = ttk.Frame(main, style="Obscure.Find.TFrame", padding=(6, 4))
        self.tabs = ttk.Notebook(main, style="Obscure.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        self.welcome = tk.Frame(main, background=t["editor"])
        landing = tk.Frame(self.welcome, background=t["editor"])
        landing.place(relx=.5, rely=.42, anchor="center")
        title_font = self.bold.copy()
        title_font.configure(size=24)
        heading = readable(colors["editor.foreground"], t["editor"])
        secondary = readable(blend(heading, t["editor"], .28), t["editor"])
        tk.Label(landing, text="Obscure Project", background=t["editor"], foreground=heading,
                 font=title_font, anchor="w").grid(row=0, column=0, columnspan=2, sticky="w")
        tk.Label(landing, text="Abra um arquivo para começar.", background=t["editor"],
                 foreground=secondary, font=self.font, anchor="w").grid(row=1, column=0, columnspan=2,
                                                                          sticky="w", pady=(3, 18))
        for i, (label, key, action) in enumerate((
            ("Novo arquivo", "Ctrl+N", new_file), ("Abrir arquivo", "Ctrl+O", open_file),
            ("Abrir pasta", "Ctrl+Shift+O", open_folder),
        ), 2):
            ttk.Button(landing, text=label, command=action).grid(row=i, column=0, sticky="ew", pady=3)
            tk.Label(landing, text=key, font=self.small, background=t["editor"], foreground=secondary,
                     anchor="e").grid(row=i, column=1, sticky="e", padx=(18, 0))
        self._welcome_font = title_font
        self.set_document(None, has_document=False)

    def _tooltip(self, control, label):
        pending = None
        tip = None

        def close(_event=None):
            nonlocal pending, tip
            if pending is not None:
                control.after_cancel(pending)
                pending = None
            if tip is not None:
                tip.destroy()
                tip = None

        def show():
            nonlocal pending, tip
            pending = None
            tip = tk.Toplevel(control, background=self.t["border"], padx=1, pady=1)
            tip.wm_overrideredirect(True)
            tip.wm_geometry(f"+{control.winfo_rootx() + control.winfo_width() + 4}+{control.winfo_rooty() + 4}")
            tk.Label(tip, text=label, anchor="w", padx=8, pady=4, font=self.small,
                     foreground=self.t["fg"], background=self.t["shell"]).pack()

        def defer(_event):
            nonlocal pending
            close()
            pending = control.after(550, show)

        control.bind("<Enter>", defer, add="+")
        for trigger in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            control.bind(trigger, close, add="+")

    def toggle_explorer(self):
        if self.side_visible:
            self.panes.forget(self.side)
            self._rail_mark.place_forget()
            self.explorer_button.state(["!selected"])
        else:
            self.panes.insert(0, self.side, weight=0)
            self._rail_mark.place(x=0, y=6, height=36)
            self.explorer_button.state(["selected"])
            if self.workspace:
                self.tree.focus_set()
        self.side_visible = not self.side_visible

    def set_workspace(self, path):
        self.workspace = Path(path) if path is not None else None
        if self.workspace is None:
            self.status_context.set("Sem pasta aberta")
            self.hint.place(x=0, y=0, relwidth=1, relheight=1)
        else:
            self.status_context.set(self.workspace.name or str(self.workspace))
            self.hint.place_forget()
            if not self.side_visible:
                self.toggle_explorer()
        if self.document is not None:
            self.set_document(self.document[0], has_document=self.document[1], dirty=self.document[2], force=True)

    def set_document(self, path, *, has_document=True, dirty=False, force=False):
        key = (path, has_document, dirty)
        if self.document == key and not force:
            return
        self.document = key
        if has_document:
            self.welcome.place_forget()
        else:
            self.welcome.place(in_=self.tabs, x=0, y=0, relwidth=1, relheight=1)
            self.welcome.lift()
        if path is None:
            parts = ["Sem título"] if has_document else ["Obscure Project"]
        else:
            path = Path(path)
            if self.workspace is not None:
                try:
                    parts = [self.workspace.name or str(self.workspace), *path.relative_to(self.workspace).parts]
                except ValueError:
                    parts = list(path.parts[-2:])
            else:
                parts = list(path.parts[-2:])
            if len(parts) > 4:
                parts = [parts[0], "…", *parts[-2:]]
        if dirty:
            parts[-1] += "  •"
        self.crumb.set("  ›  ".join(parts))

    def file_icon(self, kind):
        return self.icons["folder"] if kind == "dir" else self.icons["file"] if kind == "file" else ""
