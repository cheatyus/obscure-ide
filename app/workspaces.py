"""Declarative multi-folder workspaces and app-owned settings (no executable configuration)."""
from __future__ import annotations

from contextlib import suppress
import hashlib
import json
from pathlib import Path
from host_locale import LocalizedValueError, confirm, for_dialog
import os
import secrets
import tempfile

from file_actions import rename_no_replace, validate_filename
from workspace import in_workspace, linklike

WORKSPACE_FORMAT = "obscure-workspace/1"
EXT = ".obscure-workspace"
MAX_WORKSPACE = 128 * 1024
MAX_PREFS = 1024 * 1024
MAX_FOLDERS = 16
MAX_RECENT = 20


def read_json(path, limit=MAX_PREFS):
    path = Path(path)
    if not local_path(path) or not path.is_file() or linklike(path) or path.resolve() != path:
        raise ValueError("Selecione um arquivo local comum, não um link.")
    with path.open("rb") as file:
        raw = file.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("O arquivo de configuração é grande demais.")
    return json.loads(raw.decode("utf-8-sig"))


def write_json(path, data, *, private=False):
    path = Path(path)
    if private:
        path.parent.mkdir(parents=True, exist_ok=True)
    if not local_path(path) or not path.parent.is_dir() or path.parent.resolve() != path.parent or linklike(path.parent):
        raise ValueError("O destino deve ser uma pasta local original, não um link.")
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n"
    if len(payload) > (MAX_PREFS if private else MAX_WORKSPACE):
        raise ValueError("A configuração é grande demais.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".obscure-config-", delete=False) as file:
            temporary = Path(file.name)
            file.write(payload)
        if private:
            if path.exists() and linklike(path):
                raise ValueError("A configuração local não pode ser um link.")
            os.replace(temporary, path)
        else:
            rename_no_replace(temporary, path)
    finally:
        if temporary:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)


_ALIASES = {
    "editor.tabSize": "tabSize", "editor.fontSize": "fontSize", "editor.fontFamily": "fontFamily",
    "editor.wordWrap": "wordWrap", "editor.lineNumbers": "lineNumbers", "editor.formatOnSave": "formatOnSave",
    "files.exclude": "filesExclude",
}

def sanitize_settings(settings):
    if not isinstance(settings, dict) or len(settings) > 64:
        raise ValueError("As configurações devem ser um objeto JSON simples.")
    result = {}
    for key, value in settings.items():
        canonical = _ALIASES.get(key, key)
        if canonical == "tabSize" and type(value) is int and 1 <= value <= 16:
            pass
        elif canonical == "fontSize" and type(value) is int and 8 <= value <= 40:
            pass
        elif canonical in {"wordWrap", "lineNumbers"} and (type(value) is bool or isinstance(value, str) and value in {"on", "off"}):
            pass
        elif canonical == "formatOnSave" and type(value) is bool:
            pass
        elif canonical in {"theme", "fontFamily"} and isinstance(value, str) and 1 <= len(value) <= 160 and not any(ord(c) < 32 for c in value):
            pass
        elif canonical == "filesExclude" and isinstance(value, dict) and len(value) <= 64 and all(
            isinstance(k, str) and 0 < len(k) <= 160 and type(v) is bool for k,v in value.items()
        ):
            pass
        else:
            raise LocalizedValueError("Configuração não suportada: {key}. O workspace não aceita tarefas ou scripts.", key=str(key))
        result[key] = value
    return result


def title_name(name, fallback="Workspace"):
    if not isinstance(name, str) or not name.strip():
        return fallback
    name = name.strip()
    if len(name) > 100 or any(ord(c) < 32 for c in name):
        raise ValueError("Nome inválido para o workspace.")
    return name


def local_path(path):
    if not path.is_absolute() or "\0" in str(path):
        return False
    if os.name == "nt":
        if len(path.drive) != 2 or not path.drive[0].isalpha():
            return False  # No UNC/device/machine namespaces.
        import ctypes as c
        from ctypes import wintypes as w
        probe = c.WinDLL("kernel32").GetDriveTypeW
        probe.argtypes, probe.restype = [w.LPCWSTR], w.UINT
        if probe(path.anchor) in (0, 1, 4):  # invalid, nonexistent, or mapped network drive
            return False
    return True


def folder_path(value, check_exists=True):
    if not isinstance(value, (str, Path)):
        raise ValueError("Pasta de workspace inválida.")
    path = Path(value)
    if not local_path(path) or ".." in path.parts:
        raise ValueError("Não é possível abrir caminhos de rede ou fora do formato local.")
    if check_exists and (not path.is_dir() or not in_workspace(path, path) or path.resolve() != path):
        raise ValueError("Uma das pastas não está disponível ou é um link. Nada foi aberto.")
    return path


def read_workspace(path):
    if path.suffix.lower() != EXT:
        raise ValueError("Selecione um arquivo .obscure-workspace.")
    item = read_json(path, MAX_WORKSPACE)
    if not isinstance(item, dict) or item.get("format") != WORKSPACE_FORMAT or set(item) - {"format", "name", "folders", "settings"}:
        raise ValueError("Formato de workspace inválido. Nenhuma tarefa foi importada.")
    roots = item.get("folders")
    if not isinstance(roots, list) or not 1 <= len(roots) <= MAX_FOLDERS:
        raise ValueError("O workspace precisa conter de 1 a 16 pastas.")
    paths = [folder_path(value, check_exists=False) for value in roots]
    if len(set(paths)) != len(paths):
        raise ValueError("O workspace contém pastas duplicadas.")
    for ix, entry in enumerate(paths):
        if any(entry.is_relative_to(other) or other.is_relative_to(entry) for other in paths[:ix]):
            raise ValueError("As pastas do workspace não podem estar aninhadas umas nas outras.")
    return title_name(item.get("name"), path.stem), paths, sanitize_settings(item.get("settings", {}))


class Workspaces:
    def __init__(self, home, dialogs):
        self.home, self.dialogs = home, dialogs
        self.name = "Workspace"
        self.settings = {}
        self.path = None
        self.recent = self._read_pref("recent-workspaces.json", [])
        if not isinstance(self.recent, list):
            self.recent = []
        self.recent = [r for r in self.recent[:MAX_RECENT] if isinstance(r,dict) and
                       all(isinstance(r.get(k),str) for k in ("id","name","kind","path")) and
                       r["kind"] in {"folder","workspace"}]

    def _read_pref(self, file, fallback):
        try:
            return read_json(self.home/file)
        except (OSError, ValueError):
            return fallback

    def _write_pref(self, file, value):
        write_json(self.home/file, value, private=True)

    def remember(self, kind, path, name):
        previous = next((item for item in self.recent if item["kind"] == kind and item["path"] == str(path)), None)
        self.recent = [{"id":previous["id"] if previous else secrets.token_urlsafe(20),
                        "kind":kind,"name":name,"path":str(path)}] + [item for item in self.recent
                          if not (item["kind"] == kind and item["path"] == str(path))][:MAX_RECENT-1]
        with suppress(OSError, ValueError):
            self._write_pref("recent-workspaces.json", self.recent)

    def public_recent(self):
        return [{k:v for k,v in row.items() if k != "path"} for row in self.recent]

    def lookup_recent(self, token):
        row = next((v for v in self.recent if v["id"] == token), None)
        if row is None:
            raise ValueError("Workspace recente indisponível.")
        return row["kind"], Path(row["path"])

    def open_dialog(self):
        picker = getattr(self.dialogs, "pick_workspace", None)
        if picker:
            return picker()
        source = self.dialogs.window
        return source.create_file_dialog(self.dialogs.webview.FileDialog.OPEN,
                                         file_types=(for_dialog(self.dialogs, "Workspace Obscure") + " (*.obscure-workspace)",)) or ()

    def approve_import(self, roots):
        visible = "\n".join(str(path) for path in roots)
        return confirm(self.dialogs, "Abrir workspace", "Autorizar esta sessão a trabalhar nestas pastas?", suffix="\n\n" + visible)

    def save_as(self, name, roots):
        if not roots:
            raise ValueError("Abra uma pasta antes de salvar o workspace.")
        name = title_name(name, self.name)
        try:
            suggested = validate_filename(name)
        except ValueError:
            suggested = "workspace"
        selection = self.dialogs.pick_save(suggested + EXT)
        if not selection:
            return None
        path = Path(selection[0])
        if path.suffix.lower() != EXT:
            path = path.with_name(path.name + EXT)
        validate_filename(path.name)
        write_json(path, {"format":WORKSPACE_FORMAT,"name":name,"folders":[str(x) for x in roots],"settings":self.settings})
        self.name, self.path = name, path
        self.remember("workspace", path, name)
        return path

    def update_settings(self, settings, roots):
        candidate = sanitize_settings(settings)
        if self.path and (not self.path.exists() or self.path.is_symlink()):
            raise ValueError("O arquivo original do workspace mudou. Salve uma cópia nova.")
        key = self._settings_key(roots)
        self._write_pref(f"workspace-{key}.json", candidate)
        self.settings = candidate
        return self.settings

    @staticmethod
    def _settings_key(roots):
        return hashlib.sha256("\0".join(str(root) for root in roots).encode("utf-8")).hexdigest()

    def local_settings(self, roots, fallback=None):
        key = self._settings_key(roots)
        try:
            return sanitize_settings(self._read_pref(f"workspace-{key}.json", {} if fallback is None else fallback))
        except ValueError:
            return {} if fallback is None else fallback

    def by_folder(self, root, settings=None):
        key = hashlib.sha256(str(root).encode("utf-8")).hexdigest()
        file = f"folder-{key}.json"
        if settings is not None:
            settings = sanitize_settings(settings)
            self._write_pref(file,settings)
            return settings
        try:
            return sanitize_settings(self._read_pref(file, {}))
        except ValueError:
            return {}
