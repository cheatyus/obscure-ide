"""Versioned settings for the local editor; no executable fields."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import copy
import json
import os
import re
import tempfile

from editor_layout import clean_editor_layout
from host_locale import LocalizedValueError
from tool_layout import clean_tool_layout, default_tool_layout


CAP = 64 * 1024
DEFAULT_PROFILE = "Padrão"
UI_LOCALES = ("pt-BR", "en", "ru", "it", "fr")
EXPLORER_SECTIONS = ("editors", "folders", "outline", "timeline", "npm", "chat")
EXPLORER_DIGEST = re.compile(r"[0-9a-f]{24}")
LAYOUT_OPTIONS = {
    "primarySide": ("left", "right"),
    "panelPosition": ("bottom", "top", "left", "right"),
    "activityPosition": ("side", "top", "bottom", "hidden"),
    "panelAlignment": ("center", "justify", "left", "right"),
}
LAYOUT_LIMITS = {"primaryWidth": (140, 720), "secondaryWidth": (120, 640),
                 "panelWidth": (180, 760), "panelHeight": (106, 480)}
DEFAULT_LAYOUT = dict(primarySide="left", panelPosition="bottom", panelAlignment="center", activityPosition="side",
                      statusBarVisible=True, primaryWidth=260, secondaryWidth=220,
                      panelWidth=360, panelHeight=195)
DEFAULT_SETTINGS = dict(locale="pt-BR", density="compact", fontSize=13, uiZoom=100, autoSave=False,
                        primarySidebar=True, secondarySidebar=False, panel=False, theme="builtin",
                        terminalDefaultProfile="cmd", minimap=True, layout=DEFAULT_LAYOUT, editorLayout=None,
                        toolLayout=default_tool_layout(),
                        explorerSections=list(EXPLORER_SECTIONS), explorerRoots={})
DEFAULT_BINDINGS = dict(newFile="Ctrl+N", openFile="Ctrl+O", openFolder="Ctrl+Shift+O",
                        save="Ctrl+S", saveAs="Ctrl+Shift+S", closeEditor="Ctrl+W",
                        palette="Ctrl+Shift+P", primarySidebar="Ctrl+B", panel="Ctrl+J", settings="Ctrl+,")
DENIED_NAMES = {"__proto__", "constructor", "prototype"}


def defaults():
    return {"version": 1, "revision": 0, "activeProfile": DEFAULT_PROFILE,
            "profiles": {DEFAULT_PROFILE: {"settings": copy.deepcopy(DEFAULT_SETTINGS), "bindings": DEFAULT_BINDINGS.copy()}}}


def valid_name(name):
    return (isinstance(name, str) and 1 <= len(name) <= 40 and name == name.strip()
            and name.casefold() not in DENIED_NAMES and all(c.isprintable() for c in name))


def _layout(value, recover):
    if not isinstance(value, dict):
        if recover:
            return DEFAULT_LAYOUT.copy()
        raise LocalizedValueError("Valor inválido para {key}.", key="layout")
    clean = DEFAULT_LAYOUT.copy()
    for key in clean.keys() & value.keys():
        raw = value[key]
        if key in LAYOUT_OPTIONS:
            valid = isinstance(raw, str) and raw in LAYOUT_OPTIONS[key]
        elif key in LAYOUT_LIMITS:
            low, high = LAYOUT_LIMITS[key]
            valid = type(raw) is int and low <= raw <= high
            if recover and type(raw) is int:
                raw, valid = max(low, min(high, raw)), True
        else:
            valid = type(raw) is bool
        if valid:
            clean[key] = raw
        elif not recover:
            raise LocalizedValueError("Valor inválido para {key}.", key=f"layout.{key}")
    return clean


def validate(data, *, recover_locale=False, recover_layout=False):
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Formato de preferências inválido.")
    profiles, name = data.get("profiles"), data.get("activeProfile")
    revision = data.get("revision", 0)
    if (not isinstance(profiles, dict) or not 1 <= len(profiles) <= 12 or not valid_name(name)
            or name not in profiles or type(revision) is not int or not 0 <= revision <= 2**31-2):
        raise ValueError("Perfil ou revisão inválida.")
    clean = {"version": 1, "revision": revision, "activeProfile": name, "profiles": {}}
    for label, profile in profiles.items():
        if not valid_name(label) or not isinstance(profile, dict):
            raise ValueError("Nome de perfil inválido.")
        settings, bindings = profile.get("settings", {}), profile.get("bindings", {})
        if not isinstance(settings, dict) or not isinstance(bindings, dict):
            raise ValueError("Preferências inválidas.")
        s, b = copy.deepcopy(DEFAULT_SETTINGS), DEFAULT_BINDINGS.copy()
        for k in s.keys() & settings.keys():
            v = settings[k]
            if k == "density":
                valid = v in ("compact", "comfortable")
            elif k == "locale":
                valid = isinstance(v, str) and v in UI_LOCALES
                if not valid and recover_locale:
                    v, valid = DEFAULT_SETTINGS["locale"], True
            elif k in ("fontSize", "uiZoom"):
                low, high = (10, 24) if k == "fontSize" else (80, 150)
                valid = type(v) is int and low <= v <= high
            elif k == "terminalDefaultProfile":
                valid = v in ("cmd", "powershell", "python", "node")
            elif k == "layout":
                v, valid = _layout(v, recover_layout), True
            elif k == "toolLayout":
                v, valid = clean_tool_layout(v), True
            elif k == "editorLayout":
                try:
                    v, valid = clean_editor_layout(v), True
                except ValueError:
                    v, valid = None, recover_layout
            elif k == "explorerSections":
                valid = (isinstance(v, list) and len(v) <= len(EXPLORER_SECTIONS)
                         and all(x in EXPLORER_SECTIONS for x in v) and len(set(v)) == len(v))
                if valid:
                    v = v + [x for x in EXPLORER_SECTIONS if x not in v]
            elif k == "explorerRoots":
                def hex_id(x):
                    return isinstance(x, str) and EXPLORER_DIGEST.fullmatch(x) is not None
                valid = (isinstance(v, dict) and len(v) <= 4
                         and all(hex_id(scope) and isinstance(order, list) and len(order) <= 16
                                 and all(hex_id(item) for item in order)
                                 and len(set(order)) == len(order) for scope, order in v.items()))
            elif k == "theme":
                valid = isinstance(v, str) and 1 <= len(v) <= 200 and v.isprintable()
            else:
                valid = type(v) is bool
            if not valid:
                raise LocalizedValueError("Valor inválido para {key}.", key=k)
            s[k] = v
        for k in b.keys() & bindings.keys():
            v = bindings[k]
            if not (isinstance(v, str) and len(v) <= 48 and (not v or v.isprintable())):
                raise ValueError("Atalho inválido.")
            b[k] = v
        clean["profiles"][label] = {"settings": s, "bindings": b}
    return clean


class Preferences:
    def __init__(self, directory, override=None):
        self.directory = Path(directory)
        self.path = self.directory / "preferences.json"
        self.override = override if valid_name(override) else None

    @contextmanager
    def _write_lock(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / "preferences.lock").open("a+b") as stream:
            if stream.seek(0, os.SEEK_END) == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(stream, fcntl.LOCK_UN)

    def _read(self):
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(CAP + 1)
        except FileNotFoundError:
            return defaults()
        if len(raw) > CAP:
            raise ValueError("Preferências acima do limite.")
        return validate(json.loads(raw), recover_locale=True, recover_layout=True)

    def load(self):
        state = self._read()
        if self.override in state["profiles"]:
            state["activeProfile"] = self.override
        return state

    def save(self, data, expected=None):
        clean = validate(data)
        revision = clean["revision"] if expected is None else expected
        with self._write_lock():
            current = self._read()
            if type(revision) is not int or revision != current["revision"]:
                raise ValueError("As preferências mudaram em outra janela. Reabra as configurações.")
            clean["revision"] = revision + 1
            # A janela aberta com um perfil explícito não muda o default das demais.
            if self.override and current["activeProfile"] in clean["profiles"]:
                new_override = clean["activeProfile"]
                clean["activeProfile"] = current["activeProfile"]
            else:
                new_override = None
            encoded = json.dumps(clean, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(encoded) > CAP:
                raise ValueError("Preferências acima do limite.")
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(encoded)
                temporary.replace(self.path)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            if new_override:
                self.override = new_override
                clean["activeProfile"] = new_override
        return clean
