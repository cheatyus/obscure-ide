"""User-scoped, bounded workspace broker for chat. Never executes project code."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from itertools import islice
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from threading import RLock
import time
import unicodedata

from chat_catalog import _WindowsAccess, _access, _pin_directory

MAX_BYTES = 64 * 1024
MAX_LINES = 2500
MAX_LIST = 100
_MAX_SCAN = 750
_MAX_PENDING = 16
_MAX_CHANGES = 24
_MAX_READS = 24
_TTL = 10 * 60
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_HIDDEN_SYSTEM = 0x2 | 0x4
_MODES = frozenset(("request", "automatic", "turbo"))
_ACTIONS = frozenset(("list", "read", "create", "update", "windows_version"))
_MUTATIONS = frozenset(("create", "update"))
_SUFFIXES = frozenset("""
.py .pyi .js .mjs .cjs .jsx .ts .tsx .rs .go .java .kt .kts .cs .vb .c .cc .cpp .cxx
.h .hpp .hxx .lua .rb .php .swift .css .scss .less .html .htm .vue .svelte .md .mdx
.rst .txt .json .jsonc .xml .yaml .yml .toml .sql .graphql .proto .gitignore
""".split())
_SAFE_NAMES = frozenset(("readme", "license", "notice", "changelog", "copying"))
_WRITE_PROTECTED = frozenset("""
package.json package-lock.json pnpm-lock.yaml yarn.lock pyproject.toml cargo.toml
go.mod go.sum build.gradle build.gradle.kts pom.xml taskfile.yml taskfile.yaml
dockerfile docker-compose.yml compose.yml settings.json launch.json tasks.json
firebase.json vercel.json manifest.json requirements.txt agents.md agent.md skill.md claude.md gemini.md
""".split())
_RESERVED = re.compile(r"(?i)(?:con|prn|aux|nul|clock[$]|com[0-9]|lpt[0-9])\Z")
_PRIVATE_NAMES = re.compile(r"(?i)(?:^|[._ -])(?:secrets?|credentials?|passwords?|passwd|tokens?|apikeys?|private[_-]?keys?|id_rsa|id_ed25519)(?:$|[._ -])")
_PRIVATE_DIRS = frozenset("""
appdata application_data credentials secrets private windows system32 programdata
node_modules __pycache__ dist build vendor bin obj target
""".split())
_PRIVATE_TEXT = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"|\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9_]{25,}|github_pat_[A-Za-z0-9_]{25,})\b"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|(?im:\b(?:password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret)"
    r"\b['\"]?\s*[:=]\s*['\"][^\s'\"]{8,}['\"])"
)
_HEX = re.compile(r"[a-f0-9]{64}\Z")
_ERRORS = {
    "action": "Operação fora das capacidades do agente. Não há shell arbitrário nem execução de scripts.",
    "mode": "O modo do agente não foi autorizado.",
    "path": "Use um caminho relativo de texto dentro da pasta de trabalho aberta.",
    "private": "Este caminho ou conteúdo foi bloqueado pela proteção de arquivos sensíveis.",
    "workspace": "A pasta de trabalho mudou, foi fechada ou não está disponível.",
    "unavailable": "Arquivo ou pasta não disponível para este agente.",
    "size": "Somente arquivos de texto UTF-8 de até 64 KiB e 2.500 linhas.",
    "busy": "O agente atingiu o limite de alterações nesta sessão.",
    "not_read": "Leia a versão atual do arquivo antes de propor uma edição.",
    "changed": "O arquivo mudou desde a leitura ou aprovação. Nada foi substituído.",
    "exists": "Já existe uma entrada neste caminho. Use uma proposta de edição, não de criação.",
    "expired": "Esta revisão não está mais disponível.",
    "unsupported": "Esta operação não está disponível nesta instalação.",
    "rollback": "A gravação falhou e não foi possível restaurar o conteúdo. Confira o arquivo antes de continuar.",
}


class ChatWorkspaceError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(_ERRORS[code])


def _fail(code):
    raise ChatWorkspaceError(code)


def _identity(info):
    return info.st_dev, info.st_ino


def _version(info):
    return *_identity(info), info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _flags(info):
    return getattr(info, "st_file_attributes", 0)


def _normalized_name(value):
    return unicodedata.normalize("NFKC", value).casefold()


def _safe_name(value):
    folded = _normalized_name(value)
    if (not value or len(value) > 130 or value[-1] in ". "
            or any(char in '<>:"|?*~\\/' or unicodedata.category(char).startswith("C") for char in value)
            or folded[-1:] in ". " or any(char in '<>:"|?*~\\/' for char in folded)
            or _RESERVED.fullmatch(folded.split(".", 1)[0].rstrip(" "))):
        _fail("path")
    if folded.startswith(".") or folded in _PRIVATE_DIRS or _PRIVATE_NAMES.search(folded):
        _fail("private")


def _parts(value, allow_empty=False):
    if not isinstance(value, str) or len(value) > 360:
        _fail("path")
    if not value:
        if allow_empty:
            return ()
        _fail("path")
    parts = value.replace("\\", "/").split("/")
    if len(parts) > 12:
        _fail("path")
    for item in parts:
        _safe_name(item)
    return tuple(parts)


def _text_name(name, *, write=False):
    lower = _normalized_name(name)
    if write and (lower in _WRITE_PROTECTED or lower.startswith(("vite.config.", "webpack.config.", "eslint.config.",
                                                                 "setup.", "conftest.", "sitecustomize."))):
        _fail("private")
    if Path(lower).suffix not in _SUFFIXES and lower not in _SAFE_NAMES:
        _fail("path")


def _decode(raw):
    if len(raw) > MAX_BYTES:
        _fail("size")
    try:
        value = raw.decode("utf-8-sig")
    except UnicodeError:
        _fail("size")
    if (value.count("\n") + value.replace("\r\n", "").count("\r")
        + (bool(value) and not value.endswith(("\n", "\r"))) > MAX_LINES
            or any(ord(c) < 32 and c not in "\n\r\t" or 127 <= ord(c) <= 159 for c in value)):
        _fail("size")
    if _PRIVATE_TEXT.search(value):
        _fail("private")
    return value


def _encode(text, original=b""):
    if not isinstance(text, str) or len(text) > MAX_BYTES:
        _fail("size")
    if b"\r\n" in original and b"\n" not in original.replace(b"\r\n", b"") and "\r" not in text:
        text = text.replace("\n", "\r\n")
    try:
        raw = text.encode("utf-8")
    except UnicodeError:
        _fail("size")
    if original.startswith(b"\xef\xbb\xbf") and not raw.startswith(b"\xef\xbb\xbf"):
        raw = b"\xef\xbb\xbf" + raw
    _decode(raw)
    return raw


def _fingerprint(raw):
    return sha256(raw).hexdigest()


def _diff(before, after):
    old = before.removeprefix(b"\xef\xbb\xbf").splitlines(keepends=True)
    new = after.removeprefix(b"\xef\xbb\xbf").splitlines(keepends=True)
    added = removed = 0
    for tag, a0, a1, b0, b1 in SequenceMatcher(None, old, new).get_opcodes():
        if tag != "equal":
            added += b1 - b0
            removed += a1 - a0
    return added, removed


@dataclass(frozen=True)
class _Snapshot:
    raw: bytes
    identity: tuple
    digest: str


@dataclass(frozen=True)
class _Pending:
    action: str
    parts: tuple
    before: _Snapshot | None
    after: bytes | None
    deadline: float


@dataclass(frozen=True)
class _Change:
    pending: _Pending
    written: _Snapshot

    def summary(self):
        before = self.pending.before.raw if self.pending.before else b""
        return _summary(self.pending.parts, before, self.written.raw)


def _summary(parts, before, after):
    added, removed = _diff(before, after)
    return {"path": "/".join(parts), "added": added, "removed": removed}


class _NativeWrites(_WindowsAccess):
    """Use a verified exclusive native handle, never replace through a second pathname."""

    def __init__(self):
        super().__init__()
        from ctypes import wintypes
        kernel = self.c.WinDLL("kernel32", use_last_error=True)
        self.dispose = kernel.SetFileInformationByHandle
        self.dispose.argtypes = (wintypes.HANDLE, self.c.c_int, wintypes.LPVOID, wintypes.DWORD)
        self.dispose.restype = wintypes.BOOL

    def info_for(self, raw):
        info = self.info()
        if not self.query(raw, self.c.byref(info)):
            raise self.c.WinError(self.c.get_last_error())
        return info

    def delete_owned(self, raw):
        # FileDispositionInfo, bound to this already verified exclusive handle.
        flag = self.c.c_int(1)
        if not self.dispose(raw, 4, self.c.byref(flag), self.c.sizeof(flag)):
            raise self.c.WinError(self.c.get_last_error())

    @contextmanager
    def exclusive(self, path, *, create=False, remove=False):
        import msvcrt

        extended = "\\\\?\\" + str(path)
        access = 0x80000000 | (0 if remove else 0x40000000)
        if create or remove:
            access |= 0x10000  # DELETE permits rollback of an owned creation.
        raw = self.open(extended, access, 0, None, 1 if create else 3, 0x00200000, None)
        if raw == self.c.c_void_p(-1).value:
            code = self.c.get_last_error()
            if create and code in (80, 183):
                _fail("exists")
            raise self.c.WinError(code)
        taken = False
        try:
            info = self.info_for(raw)
            result = self.c.create_unicode_buffer(32768)
            length = self.final_name(raw, result, len(result), 0)
            if (info.attributes & (_REPARSE | _HIDDEN_SYSTEM | 0x10) or info.links != 1
                    or not 0 < length < len(result) or os.path.normcase(result.value) != os.path.normcase(extended)):
                _fail("changed")
            flags = (os.O_RDONLY if remove else os.O_RDWR) | os.O_BINARY | os.O_NOINHERIT
            fd = msvcrt.open_osfhandle(raw, flags)
            taken = True
            try:
                handle = os.fdopen(fd, "rb" if remove else "r+b", buffering=0)
            except BaseException:
                if create:
                    self.delete_owned(raw)
                os.close(fd)
                raise
            with handle:
                yield handle, raw
        finally:
            if not taken:
                try:
                    if create:
                        self.delete_owned(raw)
                finally:
                    self.close(raw)


class ChatWorkspace:
    """One trusted, explicitly opened workspace; discard when its editor closes.

    The desktop must supply mode and approval calls. Model tools only call
    request() using that mode and must not receive approval handles or previews.
    """

    def __init__(self, root: Path):
        path = Path(root)
        home = Path.home()
        private_roots = [home, home.parent]
        private_roots.extend(home / name for name in ("Desktop", "Documents", "Downloads", "Pictures"))
        temp_root = home / "AppData" / "Local" / "Temp"
        below_temp = os.name == "nt" and path != temp_root and path.is_relative_to(temp_root)
        components = path.relative_to(temp_root).parts if below_temp else path.parts[1:]
        if (not path.is_absolute() or path == Path(path.anchor) or path in private_roots
                or any(part in (".", "..") or _normalized_name(part) in _PRIVATE_DIRS
                       or part.startswith(".") for part in components)):
            _fail("workspace")
        if os.name == "nt" and (len(path.drive) != 2 or not path.drive[0].isascii()
                                or not path.drive[0].isalpha() or path.drive[1] != ":"):
            _fail("workspace")
        self._root = path
        self._driver = _NativeWrites() if os.name == "nt" else _access()
        self._lock = RLock()
        self._closed = False
        self._pending: dict[str, _Pending] = {}
        self._reads: OrderedDict[str, _Snapshot] = OrderedDict()
        self._changes: dict[str, _Change] = {}
        try:
            with ExitStack() as stack:
                self._root_key = self._directory_identity(_pin_directory(stack, self._driver, path))
        except (OSError, RuntimeError, ValueError):
            _fail("workspace")

    def close(self):
        with self._lock:
            self._closed = True
            self._reads.clear()
            self._pending.clear()
            self._changes.clear()

    def _live(self):
        if self._closed:
            _fail("workspace")

    def _directory_identity(self, handle):
        if os.name == "nt":
            info = self._driver.info_for(handle)
            return info.volume, info.high_index, info.low_index
        return _identity(os.fstat(handle))

    @contextmanager
    def _directory(self, parts):
        self._live()
        with ExitStack() as stack:
            current = self._root
            try:
                handle = _pin_directory(stack, self._driver, current)
                if self._directory_identity(handle) != self._root_key:
                    _fail("workspace")
            except (OSError, RuntimeError):
                _fail("workspace")
            for part in parts:
                current = current / part
                handle = stack.enter_context(self._driver.directory(current, handle))
                if os.name == "nt" and self._driver.info_for(handle).attributes & _HIDDEN_SYSTEM:
                    _fail("private")
            yield current, handle

    @staticmethod
    def _snapshot(handle):
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or _flags(info) & (_REPARSE | _HIDDEN_SYSTEM)):
            _fail("private")
        if info.st_size > MAX_BYTES:
            _fail("size")
        handle.seek(0)
        raw = handle.read(MAX_BYTES + 1)
        if _version(info) != _version(os.fstat(handle.fileno())) or len(raw) != info.st_size:
            _fail("changed")
        _decode(raw)
        return _Snapshot(raw, _identity(info), _fingerprint(raw))

    def _read(self, parts):
        with self._directory(parts[:-1]) as (parent, held):
            with self._driver.file(parent / parts[-1], held) as (handle, _size):
                return self._snapshot(handle)

    def _list(self, parts):
        rows = []
        truncated = False
        with self._directory(parts) as (directory, held):
            with self._driver.entries(directory, held) as entries:
                for index, entry in enumerate(islice(entries, _MAX_SCAN + 1)):
                    if index >= _MAX_SCAN:
                        truncated = True
                        break
                    try:
                        _safe_name(entry.name)
                        # Windows DirEntry.stat omits file identity/link count.
                        # Ancestor handles stay pinned while lstat inspects the entry.
                        info = ((directory / entry.name).lstat() if os.name == "nt"
                                else os.stat(entry.name, dir_fd=held, follow_symlinks=False))
                        if _flags(info) & (_REPARSE | _HIDDEN_SYSTEM):
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            kind = "directory"
                        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                            _text_name(entry.name)
                            kind = "file"
                        else:
                            continue
                        if len(rows) >= MAX_LIST:
                            truncated = True
                            break
                        rows.append({"name": entry.name, "path": "/".join((*parts, entry.name)), "kind": kind})
                    except (OSError, ChatWorkspaceError):
                        continue
        rows.sort(key=lambda row: (row["kind"] != "directory", row["name"].casefold()))
        return {"path": "/".join(parts), "entries": rows, "truncated": truncated}

    @staticmethod
    def _key(parts):
        path = "/".join(parts)
        return os.path.normcase(path)

    def _remember(self, parts, snapshot):
        key = self._key(parts)
        self._reads[key] = snapshot
        self._reads.move_to_end(key)
        if len(self._reads) > _MAX_READS:
            self._reads.popitem(last=False)

    def _purge(self):
        now = time.monotonic()
        for key in tuple(self._pending):
            if self._pending[key].deadline <= now:
                del self._pending[key]

    def request(self, mode, action, path="", *, text=None, expected_hash=None):
        with self._lock:
            self._live()
            if not isinstance(mode, str) or mode not in _MODES:
                _fail("mode")
            if not isinstance(action, str) or action not in _ACTIONS:
                _fail("action")
            parts = _parts(path, allow_empty=action in ("list", "windows_version"))
            if (action == "windows_version" and parts or action not in _MUTATIONS and
                    (text is not None or expected_hash is not None)):
                _fail("action")
            if action in ("read", *_MUTATIONS):
                _text_name(parts[-1], write=action in _MUTATIONS)
            if action in _MUTATIONS and os.name != "nt":
                _fail("unsupported")
            old = after = None
            if action == "update":
                old = self._reads.get(self._key(parts))
                if (not isinstance(expected_hash, str) or _HEX.fullmatch(expected_hash) is None
                        or old is None or old.digest != expected_hash):
                    _fail("not_read")
                after = _encode(text, old.raw)
            elif action == "create":
                if expected_hash is not None:
                    _fail("action")
                after = _encode(text)
            pending = _Pending(action, parts, old, after, time.monotonic() + _TTL)
            if mode == "request" or action == "update" or mode == "automatic" and action == "create":
                self._purge()
                if len(self._pending) >= _MAX_PENDING:
                    _fail("busy")
                key = secrets.token_urlsafe(18)
                self._pending[key] = pending
                result = {"path": "/".join(parts)}
                if after is not None:
                    result = _summary(parts, old.raw if old else b"", after)
                return {"status":"approval_required", "operation":action, "approval_id":key, "result":result}
            return self._execute(pending)

    def preview(self, approval_id):
        """UI only. Do not forward a review, before/after text, or handle to a model."""
        with self._lock:
            self._live()
            pending = self._proposal(approval_id)
            row = {"approval_id":approval_id,"operation":pending.action,"path":"/".join(pending.parts)}
            if pending.after is not None:
                before = pending.before.raw if pending.before else b""
                row.update(_summary(pending.parts, before, pending.after),
                           before=_decode(before), after=_decode(pending.after))
            return row

    def _proposal(self, approval_id):
        self._purge()
        if not isinstance(approval_id, str) or approval_id not in self._pending:
            _fail("expired")
        return self._pending[approval_id]

    def approve(self, approval_id):
        with self._lock:
            self._live()
            pending = self._proposal(approval_id)
            del self._pending[approval_id]  # One use, even on conflict/error.
            return self._execute(pending)

    def reject(self, approval_id):
        with self._lock:
            self._live()
            self._purge()
            return isinstance(approval_id, str) and self._pending.pop(approval_id, None) is not None

    def _execute(self, pending):
        action, parts = pending.action, pending.parts
        try:
            if action == "list":
                result = self._list(parts)
            elif action == "read":
                opened = self._read(parts)
                self._remember(parts, opened)
                result = {"path": "/".join(parts), "text":_decode(opened.raw), "sha256":opened.digest}
            elif action == "windows_version":
                if os.name != "nt" or not hasattr(sys, "getwindowsversion"):
                    _fail("unsupported")
                # Read one fixed system fact. No process, command line, or shell.
                result = {"version":".".join(map(str, sys.getwindowsversion().platform_version))}
            else:
                result = self._apply(pending)
        except (OSError, RuntimeError):
            _fail("changed" if action in _MUTATIONS else "unavailable")
        return {"status":"complete", "operation":action, "result":result}

    @staticmethod
    def _write(handle, data):
        handle.seek(0)
        if handle.write(data) != len(data):
            raise OSError("incomplete write")
        handle.truncate(len(data))
        handle.flush()
        os.fsync(handle.fileno())

    def _apply(self, pending):
        if len(self._changes) >= _MAX_CHANGES:
            _fail("busy")
        action, parts = pending.action, pending.parts
        new = pending.after
        before = pending.before
        if before and new == before.raw:
            if self._read(parts) != before:
                _fail("changed")
            return dict(_summary(parts, before.raw, new), changed=False, sha256=before.digest)
        create = action == "create"
        with self._directory(parts[:-1]) as (parent, _held):
            with self._driver.exclusive(parent / parts[-1], create=create) as (handle, raw_handle):
                if before is not None and self._snapshot(handle) != before:
                    _fail("changed")
                try:
                    self._write(handle, new)
                    written = self._snapshot(handle)
                    if written.raw != new:
                        raise OSError("write verification failed")
                except (OSError, ChatWorkspaceError):
                    try:
                        if create:
                            self._driver.delete_owned(raw_handle)
                        else:
                            self._write(handle, before.raw)
                    except OSError:
                        _fail("rollback")
                    _fail("changed")
        identifier = secrets.token_urlsafe(18)
        row = self._changes[identifier] = _Change(pending, written)
        self._remember(parts, written)
        return dict(row.summary(), changed=True, id=identifier, sha256=written.digest)

    def changes(self):
        with self._lock:
            self._live()
            return [dict(change.summary(), id=identifier) for identifier, change in self._changes.items()]

    def _change(self, change_id):
        if not isinstance(change_id, str) or change_id not in self._changes:
            _fail("expired")
        return self._changes[change_id]

    def change_path(self, change_id):
        with self._lock:
            self._live()
            change = self._change(change_id)
            try:
                if self._read(change.pending.parts) != change.written:
                    _fail("changed")
            except OSError:
                _fail("changed")
            return self._root.joinpath(*change.pending.parts)

    def undo(self, change_id):
        """UI-only undo; an external edit or replacement invalidates it."""
        with self._lock:
            self._live()
            change = self._change(change_id)
            before = change.pending.before
            parts = change.pending.parts
            try:
                with self._directory(parts[:-1]) as (parent, _held):
                    with self._driver.exclusive(parent / parts[-1], remove=before is None) as (handle, raw_handle):
                        if self._snapshot(handle) != change.written:
                            _fail("changed")
                        if before is None:
                            self._driver.delete_owned(raw_handle)
                        else:
                            try:
                                self._write(handle, before.raw)
                                if self._snapshot(handle) != before:
                                    raise OSError("undo verification failed")
                            except (OSError, ChatWorkspaceError):
                                try:
                                    self._write(handle, change.written.raw)
                                except OSError:
                                    _fail("rollback")
                                _fail("changed")
            except OSError:
                _fail("changed")
            del self._changes[change_id]
            self._reads.pop(self._key(parts), None)
            if before:
                self._remember(parts, before)
            return {"status":"complete", "operation":"undo", "result":{"path":"/".join(parts)}}
