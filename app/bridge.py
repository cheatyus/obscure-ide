"""Scoped native actions for the trusted, bundled editor UI. No shell or generic filesystem API."""
from __future__ import annotations

from dataclasses import dataclass
from functools import partial
import hashlib
from pathlib import Path
import secrets
import stat
import threading

from file_io import detected_format, write_text
from plugins import export_plugin, load_plugin
from preview import hex_page, image_preview
from syntax import source_kind
from themes import choose_theme
from workspace import PAGE, folder_page, in_workspace, linklike

MAX_FILE = 16 * 1024 * 1024
MAX_HANDLES = 50000


@dataclass
class Entry:
    path: Path
    root: Path
    kind: str
    original_hash: bytes | None = None
    encoding: str = "utf-8"
    newline: str = "\n"


class NativeFiles:
    def __init__(self, dialogs, settings_dir: Path):
        self.dialogs = dialogs
        self.settings_dir = settings_dir
        self.entries = {}
        self.identities = {}
        self.lock = threading.RLock()
        self.packages = {}
        for item in sorted(settings_dir.glob("*.obscure-plugin"))[:64]:
            try:
                plugin = load_plugin(item)
                self.packages[plugin["id"]] = plugin
            except (ValueError, OSError):
                continue

    def grant(self, raw, root=None, kind=None):
        path = Path(raw)
        if not path.is_absolute():
            raise ValueError("Caminho de seleção inválido.")
        if kind is None:
            if linklike(path):
                raise ValueError("Escolha o arquivo ou a pasta original, não um link.")
            kind = "dir" if path.is_dir() else "file"
        if kind == "link":
            return {"id": "", "name": path.name, "kind": "link"}
        root = Path(root) if root else path if kind == "dir" else path.parent
        if not in_workspace(path, root) or (kind == "file" and not path.is_file()):
            raise ValueError("A seleção não é um arquivo ou pasta local disponível.")
        if (key := path) not in self.identities:
            if len(self.entries) >= MAX_HANDLES:
                raise ValueError("Limite de arquivos por sessão atingido. Reinicie o editor.")
            handle = secrets.token_urlsafe(24)
            self.identities[key] = handle
            self.entries[handle] = Entry(path, root, kind)
        return {"id": self.identities[key], "name": path.name or str(path), "kind": kind}

    def entry(self, key, kind):
        if not isinstance(key, str) or (entry := self.entries.get(key)) is None or entry.kind != kind:
            raise ValueError("Identificador de arquivo ou pasta inválido.")
        if not in_workspace(entry.path, entry.root):
            raise ValueError("O arquivo mudou de local ou virou um link.")
        return entry

    @staticmethod
    def bytes_of(path):
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("Selecione um arquivo de texto comum.")
        with path.open("rb") as f:
            data = f.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ValueError("O limite por arquivo é de 16 MiB nesta versão.")
        return data

    def choose_folder(self):
        chosen = self.dialogs.pick_folder()
        return self.grant(chosen[0]) if chosen else None

    def choose_files(self):
        return [self.grant(path) for path in self.dialogs.pick_files()]

    def list_folder(self, handle, offset):
        if type(offset) is not int or not 0 <= offset <= MAX_HANDLES:
            raise ValueError("Página inválida.")
        entry = self.entry(handle, "dir")
        rows, more = folder_page(entry.path, entry.root, offset)
        items = []
        for kind, path in rows:
            try:
                items.append(self.grant(path, entry.root, kind))
            except FileNotFoundError:
                continue
        return {"items": items, "next_offset": offset + PAGE if more else None}

    def read_file(self, handle):
        entry = self.entry(handle, "file")
        data = self.bytes_of(entry.path)
        text, enc, eol = detected_format(data, suffix=entry.path.suffix)
        entry.original_hash = hashlib.sha256(data).digest()
        entry.encoding, entry.newline = enc, eol
        return {"text": text, "encoding": enc,
                "newline": {"\r\n": "CRLF", "\n": "LF", "\r": "CR"}[eol],
                "language": source_kind(entry.path)}

    def read_hex(self, handle, offset):
        return hex_page(self.entry(handle, "file").path, offset)

    def read_image(self, handle):
        return image_preview(self.entry(handle, "file").path)

    @staticmethod
    def valid_text(text):
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_FILE or "\x00" in text:
            raise ValueError("Texto inválido ou acima de 16 MiB.")

    def save_file(self, handle, text):
        self.valid_text(text)
        entry = self.entry(handle, "file")
        if entry.original_hash is None or hashlib.sha256(self.bytes_of(entry.path)).digest() != entry.original_hash:
            raise ValueError("O arquivo mudou no disco. Reabra ou use Salvar como para não sobrescrevê-lo.")
        write_text(entry.path, text, entry.encoding, entry.newline)
        entry.original_hash = hashlib.sha256(self.bytes_of(entry.path)).digest()
        return {"id": handle, "name": entry.path.name}

    def save_as(self, name, text):
        self.valid_text(text)
        if not isinstance(name, str) or not name or len(name) > 180 or any(c in name for c in '/\\:*?"<>|\x00') or name in (".", ".."):
            name = "sem-titulo.txt"
        pick = self.dialogs.pick_save(name)
        if not pick:
            return None
        path = Path(pick[0])
        if not path.is_absolute() or linklike(path.parent) or path.is_symlink() or (path.exists() and linklike(path)):
            raise ValueError("O destino deve ser um arquivo local, não um link.")
        # Don't replace an existing opened document via Save As.
        if path in self.identities and self.entries[self.identities[path]].original_hash is not None:
            raise ValueError("O destino está aberto. Use Salvar na aba original ou escolha outro nome.")
        write_text(path, text, "utf-8", "\n")
        granted = self.grant(path)
        self.read_file(granted["id"])
        return {"id": granted["id"], "name": path.name}

    def list_plugins(self):
        return list(self.packages.values())

    def import_plugin(self):
        selection = self.dialogs.pick_plugins()
        if not selection:
            return None
        plugin = load_plugin(Path(selection[0]))
        key = plugin["id"]
        if key in self.packages and not self.dialogs.confirm("Substituir extensão", f"Atualizar {plugin['name']}?"):
            return None
        if key not in self.packages and len(self.packages) >= 64:
            raise ValueError("Limite de 64 extensões instaladas.")
        self.settings_dir.mkdir(parents=True, exist_ok=True)
        filename = hashlib.sha256(key.encode()).hexdigest() + ".obscure-plugin"
        export_plugin(plugin, self.settings_dir / filename)
        self.packages[key] = plugin
        return plugin

    def export_plugin(self, key):
        if not isinstance(key, str) or key not in self.packages:
            raise ValueError("Extensão não instalada.")
        selection = self.dialogs.pick_save(key + ".obscure-plugin")
        if not selection:
            return False
        export_plugin(self.packages[key], Path(selection[0]))
        return True


class Api:
    """Public methods, and only these methods, are exposed by pywebview."""
    def __init__(self, native, gate=lambda: True):
        self._native = native
        self._gate = gate

    def _reply(self, fn):
        if not self._gate():
            return {"ok": False, "error": "A interface local ainda não está autorizada."}
        try:
            with self._native.lock:
                return {"ok": True, "data": fn()}
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}

    def choose_folder(self):
        return self._reply(self._native.choose_folder)

    def choose_files(self):
        return self._reply(self._native.choose_files)

    def list_folder(self, id, offset=0):
        return self._reply(partial(self._native.list_folder, id, offset))

    def read_file(self, id):
        return self._reply(partial(self._native.read_file, id))

    def read_hex(self, id, offset=0):
        return self._reply(partial(self._native.read_hex, id, offset))

    def read_image(self, id):
        return self._reply(partial(self._native.read_image, id))

    def save_file(self, id, text):
        return self._reply(partial(self._native.save_file, id, text))

    def save_as(self, name, text):
        return self._reply(partial(self._native.save_as, name, text))

    def list_plugins(self):
        return self._reply(self._native.list_plugins)

    def import_plugin(self):
        return self._reply(self._native.import_plugin)

    def export_plugin(self, id):
        return self._reply(partial(self._native.export_plugin, id))

    def builtin_theme(self):
        return self._reply(lambda: choose_theme()[0])

    def set_dirty(self, flag):
        def update():
            if type(flag) is not bool:
                raise ValueError("Estado de edição inválido.")
            self._native.dialogs.dirty(flag)
            return True
        return self._reply(update)

    def close_window(self):
        return self._reply(self._native.dialogs.close)
