"""Scoped native actions for the trusted, bundled editor UI. No shell or generic filesystem API."""
from __future__ import annotations

from dataclasses import dataclass
from functools import partial
import errno
import hashlib
import os
import tempfile
from pathlib import Path
import secrets
import stat
import threading

from file_actions import recoverable_move, rename_no_replace, validate_filename
from file_io import detected_format, write_text
from file_preview_mode import DOCUMENT_PEEK, has_binary_prefix
from hex_search import find_bytes_in_file
from host_locale import confirm, error_text, for_dialog
from plugins import export_plugin, load_plugin
from preview import hex_page, image_preview, open_regular_readonly
from syntax import source_kind
from themes import choose_theme
from workspace import PAGE, folder_page, in_workspace, linklike
from workbench_files import (MAX_COPY_BYTES, MAX_COPY_NODES, Timeline, copy_tree, create_child,
                             new_application_window, open_with_windows, reveal_windows, snapshot)
from workspaces import MAX_FOLDERS, Workspaces, folder_path, local_path, read_workspace

MAX_FILE = 16 * 1024 * 1024
MAX_HANDLES = 50000


@dataclass
class Entry:
    path: Path
    root: Path
    kind: str
    workspace: Path | None = None
    file_key: tuple | None = None
    original_hash: bytes | None = None
    encoding: str = "utf-8"
    newline: str = "\n"


class NativeFiles:
    def __init__(self, dialogs, settings_dir: Path):
        self.dialogs = dialogs
        self.settings_dir = settings_dir
        self.entries = {}
        self.identities = {}
        self.roots = set()
        self.root_order = []
        self.direct = set()
        self.clipboard = None
        self.workspaces = Workspaces(settings_dir, dialogs)
        self.activity = Timeline(settings_dir)
        self.lock = threading.RLock()
        self.packages = {}
        for item in sorted(settings_dir.glob("*.obscure-plugin"))[:64]:
            try:
                plugin = load_plugin(item)
                self.packages[plugin["id"]] = plugin
            except (ValueError, OSError):
                continue

    def grant(self, raw, root=None, kind=None, workspace=None, include_ancestors=True):
        path = Path(raw)
        if not local_path(path):
            raise ValueError("Caminho local de seleção inválido.")
        if kind is None:
            if linklike(path):
                raise ValueError("Escolha o arquivo ou a pasta original, não um link.")
            kind = "dir" if path.is_dir() else "file"
        if kind == "link":
            return {"id": "", "name": path.name, "kind": "link"}
        root = Path(root) if root else path if kind == "dir" else path.parent
        if not in_workspace(path, root) or (kind == "file" and not path.is_file()):
            raise ValueError("A seleção não é um arquivo ou pasta local disponível.")
        key = path
        identity = self.file_identity(path)
        current = self.identities.get(key)
        if current and self.entries[current].file_key != identity:
            self._retire(current)
        if key not in self.identities:
            if len(self.entries) >= MAX_HANDLES:
                raise ValueError("Limite de arquivos por sessão atingido. Reinicie o editor.")
            handle = secrets.token_urlsafe(24)
            self.identities[key] = handle
            self.entries[handle] = Entry(path, root, kind, workspace, identity)
        handle = self.identities[key]
        if workspace is not None:
            entry = self.entries[handle]
            if path not in self.roots or workspace == path:
                entry.workspace, entry.root = workspace, root
        return self.descriptor(handle, workspace, include_ancestors)

    def descriptor(self, handle, workspace=None, include_ancestors=True):
        entry = self.entries[handle]
        path = entry.path
        result = {"id": handle, "name": path.name or str(path), "kind": entry.kind}
        if include_ancestors and workspace in self.roots and path != workspace and path.is_relative_to(workspace):
            hops = []
            parent = workspace
            for part in path.relative_to(workspace).parts[:-1]:
                parent = parent / part
                token = self.identities.get(parent)
                hops.append(self.descriptor(token, include_ancestors=False) if token
                            else self.grant(parent, workspace, "dir", workspace, include_ancestors=False))
            result["ancestors"] = hops
        return result

    def entry(self, key, kind):
        if not isinstance(key, str) or (entry := self.entries.get(key)) is None or entry.kind != kind:
            raise ValueError("Identificador de arquivo ou pasta inválido.")
        if not in_workspace(entry.path, entry.root) or self.file_identity(entry.path) != entry.file_key:
            raise ValueError("O item mudou no disco ou virou um link. Atualize o explorador.")
        return entry

    @staticmethod
    def file_identity(path):
        st = path.stat()
        return st.st_dev, st.st_ino, stat.S_IFMT(st.st_mode)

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
        if not chosen:
            return None
        root = folder_path(chosen[0])
        self.replace_workspace([root], root.name or str(root))
        return self.descriptor(self.identities[root])

    def add_workspace_folder(self):
        chosen = self.dialogs.pick_folder()
        if not chosen:
            return None
        result = self.grant_workspace(chosen[0])
        if len(self.root_order) == 1 and self.workspaces.path is None:
            self.workspaces.name = result["name"]
        return result

    def grant_workspace(self, path):
        directory = folder_path(path)
        if directory not in self.roots:
            if len(self.roots) >= MAX_FOLDERS:
                raise ValueError("O workspace já contém 16 pastas.")
            if any(directory.is_relative_to(root) or root.is_relative_to(directory) for root in self.roots):
                raise ValueError("Escolha uma pasta que não esteja dentro de outra raiz do workspace.")
            self.roots.add(directory)
            self.root_order.append(directory)
        result = self.grant(directory, directory, "dir", directory)
        self.workspaces.remember("folder",directory,result["name"])
        return result

    def choose_files(self):
        entries = [self.grant(path) for path in self.dialogs.pick_files()]
        self.direct.update(row["id"] for row in entries)
        return entries

    def _retire(self, handle):
        entry = self.entries.pop(handle, None)
        if entry is not None and self.identities.get(entry.path) == handle:
            self.identities.pop(entry.path)
        self.direct.discard(handle)

    def _drop_under(self, path):
        for token, entry in list(self.entries.items()):
            if entry.path.is_relative_to(path):
                self._retire(token)

    def _remove_root(self, directory):
        self.roots.remove(directory)
        self.root_order.remove(directory)
        for token, entry in list(self.entries.items()):
            if entry.workspace != directory:
                continue
            if token in self.direct and entry.kind == "file":
                entry.root, entry.workspace = entry.path.parent, None
            else:
                self._retire(token)
        self.clipboard = None

    def remove_workspace_folder(self, handle):
        directory = self.entry(handle, "dir").path
        if directory not in self.roots:
            raise ValueError("Selecione uma raiz do workspace.")
        self._remove_root(directory)
        return True

    def workspace_roots(self):
        return [self.descriptor(self.identities[root]) for root in self.root_order if root in self.identities]

    def workspace_result(self):
        return {"name":self.workspaces.name,"roots":self.workspace_roots(),"settings":self.workspaces.settings}

    def replace_workspace(self, paths, name, settings=None, active=None):
        paths = [folder_path(path) for path in paths]
        for root in list(self.root_order):
            if root not in paths:
                self._remove_root(root)
        for root in paths:
            self.grant_workspace(root)
        self.root_order[:] = paths
        self.workspaces.name, self.workspaces.path = name, active
        self.workspaces.settings = self.workspaces.local_settings(paths, settings)
        self.clipboard = None
        return self.workspace_result()

    def load_workspace_file(self, path):
        name, roots, settings = read_workspace(path)
        if not self.workspaces.approve_import(roots):
            return None
        state = self.replace_workspace(roots, name, settings, path)
        self.workspaces.remember("workspace",path,name)
        return state

    def open_workspace(self):
        pick = self.workspaces.open_dialog()
        return self.load_workspace_file(Path(pick[0])) if pick else None

    def save_workspace_as(self, name):
        saved = self.workspaces.save_as(name,self.root_order)
        return self.workspace_result() if saved else None

    def duplicate_workspace(self):
        return self.save_workspace_as(self.workspaces.name[:92] + " (cópia)")

    def recent_workspaces(self):
        return self.workspaces.public_recent()

    def open_recent_workspace(self, handle):
        kind, path = self.workspaces.lookup_recent(handle)
        if kind == "workspace":
            return self.load_workspace_file(path)
        folder = folder_path(path)
        return self.replace_workspace([folder],folder.name or str(folder))

    def workspace_settings(self):
        return self.workspaces.settings

    def save_workspace_settings(self, settings):
        return self.workspaces.update_settings(settings,self.root_order)

    def folder_settings(self, handle, settings=None):
        root = self.entry(handle,"dir").path
        if root not in self.roots:
            raise ValueError("Escolha a raiz para editar as configurações da pasta.")
        return self.workspaces.by_folder(root,settings)

    def list_folder(self, handle, offset):
        if type(offset) is not int or not 0 <= offset <= MAX_HANDLES:
            raise ValueError("Página inválida.")
        entry = self.entry(handle, "dir")
        rows, more = folder_page(entry.path, entry.root, offset)
        items = []
        for kind, path in rows:
            try:
                items.append(self.grant(path, entry.root, kind, entry.workspace))
            except FileNotFoundError:
                continue
        return {"items": items, "next_offset": offset + PAGE if more else None}

    def mutable_entry(self, handle):
        record = self.entries.get(handle) if isinstance(handle, str) else None
        if not record or record.kind not in ("file", "dir"):
            raise ValueError("Selecione um arquivo ou pasta comum.")
        entry = self.entry(handle, record.kind)
        if entry.path == entry.root or any(root.is_relative_to(entry.path) for root in self.roots):
            raise ValueError("A raiz de uma pasta aberta não pode ser alterada pelo explorador.")
        mode = entry.path.lstat().st_mode
        if not (stat.S_ISDIR(mode) if entry.kind == "dir" else stat.S_ISREG(mode)):
            raise ValueError("O tipo do item mudou no disco. Atualize o explorador.")
        return entry

    def _rebase(self, source, target, new_workspace=None):
        """Preserve open handles for a move; retire a stale old destination handle."""
        moving = [(token, e) for token, e in self.entries.items() if e.path.is_relative_to(source)]
        for token, entry in list(self.entries.items()):
            if entry.path.is_relative_to(source):
                self.identities.pop(entry.path, None)
            elif entry.path.is_relative_to(target):
                self._retire(token)
        for token, entry in moving:
            entry.path = target / entry.path.relative_to(source)
            if new_workspace is not None:
                entry.root, entry.workspace = new_workspace, new_workspace
            elif entry.root.is_relative_to(source):
                entry.root = target / entry.root.relative_to(source)
            self.identities[entry.path] = token
        self.activity.rebase(source,target)

    def rename_entry(self, handle, name):
        name = validate_filename(name)
        entry = self.mutable_entry(handle)
        source = entry.path
        target = source.with_name(name)
        if source.name == name:
            return self.descriptor(handle, entry.workspace)
        if any(root.is_relative_to(target) for root in self.roots):
            raise ValueError("O destino está reservado para uma pasta aberta.")
        rename_no_replace(source, target)
        self._rebase(source,target)
        self.activity.record("rename",target,f"{source.name} → {target.name}")
        return self.descriptor(handle, entry.workspace)

    def trash_entry(self, handle):
        entry = self.mutable_entry(handle)
        source = entry.path
        recoverable_move(source, self.settings_dir / "Recovery", entry.kind)
        self._drop_under(source)
        self.activity.record("trash",source,"Movido para a recuperação do Obscure")
        return {"trashed": True}

    def _any_entry(self, handle):
        record = self.entries.get(handle) if isinstance(handle,str) else None
        if record is None:
            raise ValueError("Selecione um item acessível no explorador.")
        return self.entry(handle,record.kind)

    def _destination_directory(self, parent):
        entry = self.entry(parent,"dir")
        if entry.workspace not in self.roots or not entry.path.is_dir():
            raise ValueError("Escolha uma pasta válida do workspace.")
        return entry

    def create_entry(self, parent, name, kind):
        folder = self._destination_directory(parent)
        path = create_child(folder.path,name,kind)
        self._drop_under(path)
        entry = self.grant(path,folder.root,kind,folder.workspace)
        self.activity.record("create",path,"Pasta criada" if kind == "dir" else "Arquivo criado")
        return entry

    def move_entry(self, handle, parent):
        """Single Explorer drop, scoped to open roots and independent of clipboard."""
        entry = self.mutable_entry(handle)
        folder = self._destination_directory(parent)
        if entry.workspace not in self.roots:
            raise ValueError("Escolha um item do workspace para mover.")
        source = entry.path
        if folder.path == source.parent:
            raise ValueError("O item já está nessa pasta.")
        if folder.path.is_relative_to(source):
            raise ValueError("Uma pasta não pode ser movida para dentro dela mesma.")
        target = folder.path / validate_filename(source.name)
        if folder.file_key[0] != entry.file_key[0]:
            raise ValueError("Não é possível mover entre discos pelo explorador.")
        if os.path.lexists(target):
            raise ValueError("Já existe um item com esse nome no destino.")
        try:
            # One OS rename. Never copy/delete or replace an existing target,
            # including when a same-name item appears just before the move.
            rename_no_replace(source, target)
        except FileExistsError:
            raise ValueError("Já existe um item com esse nome no destino.") from None
        except OSError as error:
            if error.errno == errno.EXDEV or getattr(error, "winerror", None) == 17:
                raise ValueError("Não é possível mover entre discos pelo explorador.") from None
            raise
        self._rebase(source, target, folder.workspace)
        self.activity.record("move", target, f"Movido de {source.parent.name}")
        return self.descriptor(handle, folder.workspace)

    def reveal_entry(self, handle):
        return reveal_windows(self._any_entry(handle).path)

    def open_with(self, handle):
        entry = self.entry(handle,"file")
        native = getattr(getattr(self.dialogs,"window",None),"native",None)
        owner = int(native.Handle.ToInt64()) if native is not None else None
        return open_with_windows(entry.path,owner)

    def entry_paths(self, handle):
        entry = self._any_entry(handle)
        return {"absolute": str(entry.path), "relative": str(entry.path.relative_to(entry.workspace))
                if entry.workspace in self.roots else entry.path.name}

    def copy_entries(self, handles, cut):
        if not isinstance(handles,list) or not 1 <= len(handles) <= 32 or type(cut) is not bool:
            raise ValueError("Selecione de 1 a 32 itens para copiar ou recortar.")
        if not all(isinstance(token,str) for token in handles) or len(set(handles)) != len(handles):
            raise ValueError("Seleção do explorador inválida.")
        frozen = []
        for token in handles:
            entry = self.mutable_entry(token) if cut else self._any_entry(token)
            if entry.path in self.roots:
                raise ValueError("Os itens selecionados não podem incluir uma raiz do workspace.")
            stamp = snapshot(entry.path)
            if stamp[2] not in (stat.S_IFDIR,stat.S_IFREG):
                raise ValueError("Só arquivos e pastas comuns podem ser copiados.")
            if any(entry.path.is_relative_to(path) or path.is_relative_to(entry.path) for _,path,_ in frozen):
                raise ValueError("Não selecione simultaneamente uma pasta e seus itens internos.")
            frozen.append((token,entry.path,stamp))
        self.clipboard = cut,frozen
        return {"count": len(frozen),"cut":cut}

    def paste_entries(self, parent):
        folder = self._destination_directory(parent)
        if not self.clipboard:
            raise ValueError("A área de transferência interna está vazia.")
        cut,frozen = self.clipboard
        todo, targets = [], set()
        for token,path,stamp in frozen:
            entry = self.mutable_entry(token) if cut else self._any_entry(token)
            target = folder.path / validate_filename(path.name)
            if entry.path != path or snapshot(path) != stamp:
                raise ValueError("Um item da área de transferência mudou; copie novamente.")
            if os.path.lexists(target) or target in targets or folder.path.is_relative_to(path):
                raise ValueError("Há um conflito no destino ou a pasta seria colada dentro dela mesma.")
            if cut and folder.path.stat().st_dev != stamp[0]:
                raise ValueError("Recortar entre discos não é suportado. Faça uma cópia primeiro.")
            targets.add(target)
            todo.append((token,entry,target))
        done = []
        if cut:
            for token,entry,target in todo:
                source = entry.path
                try:
                    self._destination_directory(parent)
                    self.mutable_entry(token)
                    rename_no_replace(source,target)
                except OSError:
                    if done:
                        self.clipboard = None
                        raise ValueError("Parte dos itens foi movida; os restantes continuam na origem. Atualize o explorador.") from None
                    raise
                self._rebase(source,target,folder.workspace)
                self.activity.record("move",target,f"Movido de {source.parent.name}")
                done.append(self.descriptor(token,folder.workspace))
            self.clipboard = None
        else:
            with tempfile.TemporaryDirectory(prefix=".obscure-copy-",dir=folder.path) as stage:
                budget = {"items":MAX_COPY_NODES,"bytes":MAX_COPY_BYTES}
                for index, (_,entry,target) in enumerate(todo):
                    copy_tree(entry.path,Path(stage)/str(index),entry.root,budget)
                for index, (_,entry,target) in enumerate(todo):
                    try:
                        self._destination_directory(parent)
                        rename_no_replace(Path(stage)/str(index),target)
                    except OSError:
                        if done:
                            raise ValueError("Parte dos itens foi copiada antes de um conflito; nenhuma origem foi alterada.") from None
                        raise
                    self._drop_under(target)
                    done.append(self.grant(target,folder.root,entry.kind,folder.workspace))
                    self.activity.record("copy",target,f"Copiado de {entry.path.parent.name}")
        return done

    def timeline(self, handle):
        entry = self._any_entry(handle)
        return self.activity.history(entry.path,entry.kind == "dir")

    def read_file(self, handle):
        entry = self.entry(handle, "file")
        return self._read_text(entry, self.bytes_of(entry.path))

    def read_document(self, handle):
        """Select text or bounded Hex without a full read of binary artifacts."""
        entry = self.entry(handle, "file")
        with open_regular_readonly(entry.path) as (file, size):
            if size > MAX_FILE:
                return {"mode": "hex"}
            prefix = file.read(DOCUMENT_PEEK)
            if has_binary_prefix(prefix):
                return {"mode": "hex"}
            data = prefix + file.read(MAX_FILE + 1 - len(prefix))
        if len(data) > MAX_FILE:
            return {"mode": "hex"}
        try:
            return {"mode": "text", "document": self._read_text(entry, data)}
        except ValueError:
            # Decode failures or NUL after the peek still mean byte viewing.
            return {"mode": "hex"}

    @staticmethod
    def _read_text(entry, data):
        if has_binary_prefix(data[:DOCUMENT_PEEK]):
            raise ValueError("Arquivo binário não suportado.")
        text, enc, eol = detected_format(data, suffix=entry.path.suffix)
        entry.original_hash = hashlib.sha256(data).digest()
        entry.encoding, entry.newline = enc, eol
        return {"text": text, "encoding": enc,
                "newline": {"\r\n": "CRLF", "\n": "LF", "\r": "CR"}[eol],
                "language": source_kind(entry.path)}

    def read_hex(self, handle, offset):
        return hex_page(self.entry(handle, "file").path, offset)

    def find_bytes(self, handle, query, mode, offset, direction):
        return find_bytes_in_file(self.entry(handle, "file").path, query, mode, offset, direction)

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
        entry.file_key = self.file_identity(entry.path)
        entry.original_hash = hashlib.sha256(self.bytes_of(entry.path)).digest()
        self.activity.record("save",entry.path)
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
        self.direct.add(granted["id"])
        self.read_file(granted["id"])
        self.activity.record("save",path,"Salvo como")
        return {"id": granted["id"], "name": path.name}

    def list_plugins(self):
        return list(self.packages.values())

    def import_plugin(self):
        selection = self.dialogs.pick_plugins()
        if not selection:
            return None
        plugin = load_plugin(Path(selection[0]))
        key = plugin["id"]
        if key in self.packages and not confirm(self.dialogs, "Substituir extensão", "Atualizar {name}?", name=plugin["name"]):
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
            return {"ok": False, "error": for_dialog(self._native.dialogs, "A interface local ainda não está autorizada.")}
        try:
            with self._native.lock:
                return {"ok": True, "data": fn()}
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            return {"ok": False, "error": error_text(getattr(self._native.dialogs, "locale", None), exc)}

    def choose_folder(self):
        return self._reply(self._native.choose_folder)

    def choose_files(self):
        return self._reply(self._native.choose_files)

    def list_folder(self, id, offset=0):
        return self._reply(partial(self._native.list_folder, id, offset))

    def rename_entry(self, id, name):
        return self._reply(partial(self._native.rename_entry, id, name))

    def trash_entry(self, id):
        return self._reply(partial(self._native.trash_entry, id))

    def add_workspace_folder(self):
        return self._reply(self._native.add_workspace_folder)

    def remove_workspace_folder(self, id):
        return self._reply(partial(self._native.remove_workspace_folder,id))

    def workspace_roots(self):
        return self._reply(self._native.workspace_roots)

    def open_workspace(self):
        return self._reply(self._native.open_workspace)

    def save_workspace_as(self, name=""):
        return self._reply(partial(self._native.save_workspace_as,name))

    def duplicate_workspace(self):
        return self._reply(self._native.duplicate_workspace)

    def recent_workspaces(self):
        return self._reply(self._native.recent_workspaces)

    def open_recent_workspace(self, id):
        return self._reply(partial(self._native.open_recent_workspace,id))

    def workspace_settings(self):
        return self._reply(self._native.workspace_settings)

    def save_workspace_settings(self, settings):
        return self._reply(partial(self._native.save_workspace_settings,settings))

    def folder_settings(self, id):
        return self._reply(partial(self._native.folder_settings,id))

    def save_folder_settings(self, id, settings):
        return self._reply(partial(self._native.folder_settings,id,settings))

    def create_entry(self, parentId, name, kind):
        return self._reply(partial(self._native.create_entry,parentId,name,kind))

    def move_entry(self, sourceId, parentId):
        return self._reply(partial(self._native.move_entry, sourceId, parentId))

    def reveal_entry(self, id):
        return self._reply(partial(self._native.reveal_entry,id))

    def open_with(self, id):
        return self._reply(partial(self._native.open_with,id))

    def entry_paths(self, id):
        return self._reply(partial(self._native.entry_paths,id))

    def copy_entries(self, ids, cut=False):
        return self._reply(partial(self._native.copy_entries,ids,cut))

    def paste_entries(self, parentId):
        return self._reply(partial(self._native.paste_entries,parentId))

    def timeline(self, id):
        return self._reply(partial(self._native.timeline,id))

    def new_window(self):
        return self._reply(new_application_window)

    def read_file(self, id):
        return self._reply(partial(self._native.read_file, id))

    def read_document(self, id):
        return self._reply(partial(self._native.read_document, id))

    def read_hex(self, id, offset=0):
        return self._reply(partial(self._native.read_hex, id, offset))

    def find_bytes(self, id, query, mode, offset, direction):
        return self._reply(partial(self._native.find_bytes, id, query, mode, offset, direction))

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

    def minimize_window(self):
        return self._reply(self._native.dialogs.minimize)

    def toggle_maximize(self):
        return self._reply(self._native.dialogs.toggle_maximize)

    def close_window(self):
        return self._reply(self._native.dialogs.close)
