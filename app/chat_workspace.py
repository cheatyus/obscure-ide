"""User-scoped or explicitly authorized full-access workspace/PC broker for chat."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from difflib import SequenceMatcher, unified_diff
from hashlib import sha256
from itertools import islice
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
from threading import RLock
import time
import unicodedata

from chat_catalog import _WindowsAccess, _access, _pin_directory

MAX_BYTES = 64 * 1024
MAX_PC_BYTES = 256 * 1024
READ_PAGE_BYTES = 24 * 1024
MAX_LINES = 2500
MAX_LIST = 100
MAX_PC_LIST = 250
_MAX_SCAN = 750
_MAX_PENDING = 64
_MAX_CHANGES = 200
_MAX_READS = 128
_MAX_CMD_CHARS = 16 * 1024
_MAX_CMD_OUTPUT = 32 * 1024
_CMD_TIMEOUT = 60
_TTL = 10 * 60
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_HIDDEN_SYSTEM = 0x2 | 0x4
_MODES = frozenset(("request", "automatic", "turbo", "full_access"))
_ACTIONS = frozenset(("list", "read", "create", "update", "delete", "run_command", "windows_version"))
_MUTATIONS = frozenset(("create", "update", "delete"))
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
    "action": "Operação fora das capacidades do agente.",
    "mode": "O modo do agente não foi autorizado.",
    "path": "Use um caminho relativo de texto dentro da pasta de trabalho aberta.",
    "private": "Este caminho ou conteúdo foi bloqueado pela proteção de arquivos sensíveis.",
    "workspace": "A pasta de trabalho mudou, foi fechada ou não está disponível.",
    "unavailable": "Arquivo ou pasta não disponível para este agente.",
    "size": "Somente arquivos de texto UTF-8 dentro do limite permitido.",
    "busy": "O agente atingiu o limite de alterações nesta sessão.",
    "not_read": "Leia a versão atual do arquivo antes de propor uma edição.",
    "changed": "O arquivo mudou desde a leitura ou aprovação. Nada foi substituído.",
    "exists": "Já existe uma entrada neste caminho. Use uma proposta de edição, não de criação.",
    "expired": "Esta revisão não está mais disponível.",
    "unsupported": "Esta operação não está disponível nesta instalação.",
    "rollback": "A gravação falhou e não foi possível restaurar o conteúdo. Confira o arquivo antes de continuar.",
    "command": "Comando inválido ou tempo limite excedido.",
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


def _decode(raw, *, allow_pc: bool = False):
    limit = MAX_PC_BYTES if allow_pc else MAX_BYTES
    if len(raw) > limit:
        _fail("size")
    try:
        value = raw.decode("utf-8-sig")
    except UnicodeError:
        _fail("size")
    if not allow_pc:
        if (value.count("\n") + value.replace("\r\n", "").count("\r")
            + (bool(value) and not value.endswith(("\n", "\r"))) > MAX_LINES
                or any(ord(c) < 32 and c not in "\n\r\t" or 127 <= ord(c) <= 159 for c in value)):
            _fail("size")
        if _PRIVATE_TEXT.search(value):
            _fail("private")
    elif "\x00" in value:
        _fail("size")
    return value


def _encode(text, original=b"", *, allow_pc: bool = False):
    limit = MAX_PC_BYTES if allow_pc else MAX_BYTES
    if not isinstance(text, str) or len(text) > limit:
        _fail("size")
    if b"\r\n" in original and b"\n" not in original.replace(b"\r\n", b"") and "\r" not in text:
        text = text.replace("\n", "\r\n")
    try:
        raw = text.encode("utf-8")
    except UnicodeError:
        _fail("size")
    if original.startswith(b"\xef\xbb\xbf") and not raw.startswith(b"\xef\xbb\xbf"):
        raw = b"\xef\xbb\xbf" + raw
    _decode(raw, allow_pc=allow_pc)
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
    pc_path: Path | None = None
    read_offset: int | None = None
    command: str | None = None
    cwd_path: Path | None = None
    shell: str | None = None
    allow_pc: bool = False


_MAX_PREVIEW_CHARS = 24 * 1024
_MAX_PREVIEW_LINES = 280
_MAX_DIFF_LINES = 240


def _decode_preview_text(raw: bytes) -> tuple[str | None, bool]:
    if not raw:
        return "", False
    if b"\x00" in raw:
        return None, False
    truncated = len(raw) > _MAX_PREVIEW_CHARS * 2
    sample = raw[: _MAX_PREVIEW_CHARS * 2]
    try:
        text = sample.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeError:
        return None, False
    lines = text.splitlines()
    if len(lines) > _MAX_PREVIEW_LINES:
        text = "\n".join(lines[:_MAX_PREVIEW_LINES])
        truncated = True
    if len(text) > _MAX_PREVIEW_CHARS:
        text = text[:_MAX_PREVIEW_CHARS]
        truncated = True
    return text, truncated


def diff_preview(before: bytes, after: bytes, label: str = "file") -> dict:
    if not before and after:
        action = "create"
    elif before and not after:
        action = "delete"
    else:
        action = "update"
    old_text, old_cut = _decode_preview_text(before)
    new_text, new_cut = _decode_preview_text(after)
    if old_text is None or new_text is None:
        return {
            "action": action,
            "before": None,
            "after": None,
            "diff": [],
            "binary": True,
            "truncated": old_cut or new_cut,
        }
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    raw_diff = list(unified_diff(
        old_lines, new_lines,
        fromfile=f"a/{label}" if before else "/dev/null",
        tofile=f"b/{label}" if after else "/dev/null",
        n=3, lineterm="",
    ))
    diff_cut = len(raw_diff) > _MAX_DIFF_LINES
    return {
        "action": action,
        "before": old_text,
        "after": new_text,
        "diff": raw_diff[:_MAX_DIFF_LINES],
        "truncated": old_cut or new_cut or diff_cut,
    }


@dataclass(frozen=True)
class _Change:
    pending: _Pending
    written: _Snapshot | None

    def summary(self):
        before = self.pending.before.raw if self.pending.before else b""
        after = self.written.raw if self.written else b""
        label = str(self.pending.pc_path) if self.pending.pc_path is not None else "/".join(self.pending.parts)
        added, removed = _diff(before, after)
        return {"path": label, "added": added, "removed": removed}

    def preview(self):
        before = self.pending.before.raw if self.pending.before else b""
        after = self.written.raw if self.written else b""
        label = str(self.pending.pc_path) if self.pending.pc_path is not None else "/".join(self.pending.parts)
        return diff_preview(before, after, label)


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
    """Workspace or explicit full-access PC broker for chat tools."""

    def __init__(self, root: Path, *, allow_pc: bool = False):
        path = Path(root)
        self._allow_pc = bool(allow_pc)
        if not self._allow_pc:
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
        elif not path.is_absolute() or not path.is_dir():
            _fail("workspace")
        self._root = path
        self._driver = _NativeWrites() if os.name == "nt" else _access()
        self._lock = RLock()
        self._closed = False
        self._pending: dict[str, _Pending] = {}
        self._reads: OrderedDict[str, _Snapshot] = OrderedDict()
        self._changes: dict[str, _Change] = {}
        self._commands: list[dict] = []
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
            self._commands.clear()

    def _live(self):
        if self._closed:
            _fail("workspace")

    def _directory_identity(self, handle):
        if os.name == "nt":
            info = self._driver.info_for(handle)
            return info.volume, info.high_index, info.low_index
        return _identity(os.fstat(handle))

    @contextmanager
    def _directory(self, parts, *, create_missing: bool = False):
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
                if create_missing and not os.path.lexists(current):
                    os.mkdir(current, mode=0o755)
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

    @staticmethod
    def _page(raw, offset, total, name, digest=None):
        cut = min(len(raw), READ_PAGE_BYTES)
        data = raw[:cut]
        encoding = "utf-8-sig" if offset == 0 else "utf-8"
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError as exc:
            if exc.reason!="unexpected end of data" or offset+cut>=total or exc.start==0:
                _fail("size")
            cut=exc.start
            text=data[:cut].decode(encoding)
        if any(ord(c)<32 and c not in "\r\n\t" for c in text):
            _fail("size")
        end=offset+cut
        out={"path":name,"text":text,"offset":offset,"total_bytes":total,
             "next_offset":str(end) if end<total else None}
        if digest is not None:
            out["sha256"]=digest
        return out

    def _read_page(self, parts, offset):
        name="/".join(parts)
        with self._directory(parts[:-1]) as (parent, held):
            with self._driver.file(parent / parts[-1], held) as (handle, _size):
                info=os.fstat(handle.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1
                        or _flags(info)&(_REPARSE|_HIDDEN_SYSTEM)):
                    _fail("private")
                if offset > info.st_size:
                    _fail("changed")
                digest=None
                if info.st_size<=MAX_BYTES:
                    try:
                        opened=self._snapshot(handle)
                    except ChatWorkspaceError as exc:
                        if exc.code!="size":
                            raise
                    else:
                        self._remember(parts, opened)
                        digest=opened.digest
                # Inspect both sides so a secret crossing a page boundary is not returned.
                scan_start=max(0,offset-4096)
                handle.seek(scan_start)
                if _PRIVATE_TEXT.search(handle.read(offset-scan_start+READ_PAGE_BYTES+4096).decode("utf-8",errors="ignore")):
                    _fail("private")
                handle.seek(offset)
                raw=handle.read(READ_PAGE_BYTES)
                if _version(info)!=_version(os.fstat(handle.fileno())) or len(raw)!=min(READ_PAGE_BYTES,info.st_size-offset):
                    _fail("changed")
                return self._page(raw,offset,info.st_size,name,digest)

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

    def _resolve_pc_path(self, raw, *, allow_empty: bool = False):
        if not isinstance(raw, str) or "\x00" in raw or len(raw) > 1024:
            _fail("path")
        cleaned = raw.strip()
        if not cleaned:
            if allow_empty:
                return self._root
            _fail("path")
        candidate = Path(cleaned).expanduser()
        if not candidate.is_absolute():
            candidate = self._root / candidate
        try:
            return candidate.resolve(strict=False)
        except OSError:
            _fail("path")

    def _pc_snapshot(self, target: Path):
        if not target.is_file():
            _fail("unavailable")
        raw = target.read_bytes()
        _decode(raw, allow_pc=True)
        st = target.stat()
        return _Snapshot(raw, (st.st_dev, st.st_ino), _fingerprint(raw))

    def _pc_list(self, target: Path):
        if not target.is_dir():
            _fail("unavailable")
        rows = []
        truncated = False
        with os.scandir(target) as it:
            for entry in it:
                kind = "directory" if entry.is_dir(follow_symlinks=False) else "file" if entry.is_file(follow_symlinks=False) else None
                if kind is None:
                    continue
                if len(rows) >= MAX_PC_LIST:
                    truncated = True
                    break
                rows.append({"name": entry.name, "path": str(target / entry.name), "kind": kind})
        rows.sort(key=lambda row: (row["kind"] != "directory", row["name"].casefold()))
        return {"path": str(target), "entries": rows, "truncated": truncated}

    @staticmethod
    def _decode_console(raw: bytes) -> str:
        if not raw:
            return ""
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            encoding = "mbcs" if os.name == "nt" else "utf-8"
            text = raw.decode(encoding, errors="replace")
        if len(text) > _MAX_CMD_OUTPUT:
            return text[:_MAX_CMD_OUTPUT] + "\n...[truncated]"
        return text

    def _run_command(self, pending: _Pending):
        command = pending.command or ""
        cwd = pending.cwd_path or self._root
        if not cwd.is_dir():
            _fail("unavailable")
        if os.name == "nt":
            if pending.shell == "cmd":
                argv = ["cmd.exe", "/D", "/Q", "/C", command]
            else:
                argv = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            argv = ["/bin/sh", "-lc", command]
            flags = 0
        try:
            proc = subprocess.run(
                argv,
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=_CMD_TIMEOUT,
                creationflags=flags,
            )
        except subprocess.TimeoutExpired:
            _fail("command")
        except OSError:
            _fail("unavailable")
        stdout = self._decode_console(proc.stdout)
        stderr = self._decode_console(proc.stderr)
        entry = {
            "id": secrets.token_urlsafe(12),
            "command": command,
            "cwd": str(cwd),
            "exit_code": proc.returncode,
            "stdout": stdout,
            "stderr": stderr,
        }
        self._commands.append(entry)
        return entry

    def commands(self):
        with self._lock:
            self._live()
            return list(self._commands)

    def request(self, mode, action, path="", *, text=None, expected_hash=None, command=None, cwd="", shell=None, read_offset=None):
        with self._lock:
            self._live()
            if not isinstance(mode, str) or mode not in _MODES:
                _fail("mode")
            if mode == "full_access" and not self._allow_pc:
                _fail("mode")
            if not isinstance(action, str) or action not in _ACTIONS:
                _fail("action")
            full = mode == "full_access"
            if read_offset is not None and (action!="read" or type(read_offset) is not int or not 0<=read_offset<10**15):
                _fail("action")
            if action == "run_command":
                if (path or text is not None or expected_hash is not None
                        or not isinstance(command, str) or not command.strip()
                        or "\x00" in command or len(command) > _MAX_CMD_CHARS):
                    _fail("action")
                if shell not in (None, "powershell", "cmd"):
                    _fail("action")
                if full:
                    cwd_path = self._resolve_pc_path(cwd or "", allow_empty=True)
                    if not cwd_path.is_dir():
                        _fail("unavailable")
                    cwd_parts = ()
                else:
                    cwd_parts = _parts(cwd or "", allow_empty=True)
                    with self._directory(cwd_parts) as (resolved_cwd, _held):
                        cwd_path = resolved_cwd
                pending = _Pending(action, cwd_parts, None, None, time.monotonic() + _TTL,
                                   pc_path=cwd_path if full else None, command=command, cwd_path=cwd_path,
                                   shell=shell or "powershell", allow_pc=full)
                if full:
                    return self._execute(pending)
                self._purge()
                if len(self._pending) >= _MAX_PENDING:
                    _fail("busy")
                key = secrets.token_urlsafe(18)
                self._pending[key] = pending
                return {"status": "approval_required", "operation": action, "approval_id": key,
                        "result": {"path": str(cwd_path), "command": command, "cwd": str(cwd_path)}}
            if command is not None or (cwd not in ("", None)) or shell is not None:
                _fail("action")
            if full:
                if action == "windows_version":
                    if path or text is not None or expected_hash is not None:
                        _fail("action")
                    pending = _Pending(action, (), None, None, time.monotonic() + _TTL, allow_pc=True)
                    return self._execute(pending)
                if action not in _MUTATIONS and (text is not None or expected_hash is not None):
                    _fail("action")
                target = self._resolve_pc_path(path, allow_empty=(action == "list"))
                old = after = None
                if action == "update":
                    if not target.is_file():
                        _fail("unavailable")
                    old = self._pc_snapshot(target)
                    if expected_hash and (not isinstance(expected_hash, str) or _HEX.fullmatch(expected_hash) is None or old.digest != expected_hash):
                        _fail("not_read")
                    after = _encode(text, old.raw, allow_pc=True)
                elif action == "create":
                    if expected_hash is not None:
                        _fail("action")
                    if target.exists():
                        _fail("exists")
                    after = _encode(text, allow_pc=True)
                elif action == "delete":
                    if text is not None or expected_hash is not None:
                        _fail("action")
                    if not target.is_file():
                        _fail("unavailable")
                    try:
                        old = self._pc_snapshot(target)
                    except ChatWorkspaceError:
                        old = None
                pending = _Pending(action, (), old, after, time.monotonic() + _TTL, pc_path=target, allow_pc=True, read_offset=read_offset)
                return self._execute(pending)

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
            elif action == "delete":
                if text is not None or expected_hash is not None:
                    _fail("action")
                old = self._read(parts)
            pending = _Pending(action, parts, old, after, time.monotonic() + _TTL, read_offset=read_offset)
            if mode == "request" or action in ("update", "delete") or mode == "automatic" and action == "create":
                self._purge()
                if len(self._pending) >= _MAX_PENDING:
                    _fail("busy")
                key = secrets.token_urlsafe(18)
                self._pending[key] = pending
                result = {"path": "/".join(parts)}
                if after is not None:
                    result = _summary(parts, old.raw if old else b"", after)
                elif action == "delete" and old is not None:
                    result = _summary(parts, old.raw, b"")
                return {"status": "approval_required", "operation": action, "approval_id": key, "result": result}
            return self._execute(pending)

    def preview(self, approval_id):
        """UI only. Do not forward a review, before/after text, or handle to a model."""
        with self._lock:
            self._live()
            pending = self._proposal(approval_id)
            row = {"approval_id": approval_id, "operation": pending.action, "path": "/".join(pending.parts)}
            if pending.action == "run_command":
                row.update(path=str(pending.cwd_path or self._root), command=pending.command or "",
                           cwd=str(pending.cwd_path or self._root), shell=pending.shell or "powershell")
                return row
            if pending.after is not None:
                before = pending.before.raw if pending.before else b""
                row.update(_summary(pending.parts, before, pending.after),
                           before=_decode(before), after=_decode(pending.after))
            elif pending.action == "delete" and pending.before is not None:
                row.update(_summary(pending.parts, pending.before.raw, b""),
                           before=_decode(pending.before.raw), after="")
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
            if action == "run_command":
                result = self._run_command(pending)
            elif pending.allow_pc and action == "list":
                result = self._pc_list(pending.pc_path or self._root)
            elif pending.allow_pc and action == "read":
                target = pending.pc_path
                offset=pending.read_offset
                if offset is not None and target.is_relative_to(self._root):
                    parts=_parts(target.relative_to(self._root).as_posix())
                    _text_name(parts[-1])
                    result=self._read_page(parts,offset)
                    result["path"]=str(target)
                else:
                    opened = self._pc_snapshot(target)
                    if offset is None:
                        result = {"path": str(target), "text": _decode(opened.raw, allow_pc=True), "sha256": opened.digest}
                    else:
                        if offset>len(opened.raw):
                            _fail("changed")
                        result=self._page(opened.raw[offset:offset+READ_PAGE_BYTES],offset,len(opened.raw),str(target),opened.digest)
            elif action == "list":
                result = self._list(parts)
            elif action == "read":
                if pending.read_offset is not None:
                    result=self._read_page(parts,pending.read_offset)
                else:
                    opened = self._read(parts)
                    self._remember(parts, opened)
                    result = {"path": "/".join(parts), "text": _decode(opened.raw), "sha256": opened.digest}
            elif action == "windows_version":
                if os.name != "nt" or not hasattr(sys, "getwindowsversion"):
                    _fail("unsupported")
                result = {"version": ".".join(map(str, sys.getwindowsversion().platform_version))}
            elif pending.allow_pc:
                result = self._apply_pc(pending)
            else:
                result = self._apply(pending)
        except (OSError, RuntimeError):
            _fail("changed" if action in _MUTATIONS else "unavailable")
        return {"status": "complete", "operation": action, "result": result}

    def _apply_pc(self, pending):
        if len(self._changes) >= _MAX_CHANGES:
            _fail("busy")
        action = pending.action
        target = pending.pc_path
        before = pending.before
        new = pending.after
        if action == "delete":
            if not target.is_file():
                _fail("unavailable")
            target.unlink()
            identifier = secrets.token_urlsafe(18)
            row = self._changes[identifier] = _Change(pending, None)
            return dict(row.summary(), changed=True, id=identifier)
        if before and new == before.raw:
            return dict(_Change(pending, before).summary(), changed=False, sha256=before.digest)
        target.parent.mkdir(parents=True, exist_ok=True)
        if action == "create" and target.exists():
            _fail("exists")
        target.write_bytes(new)
        written = self._pc_snapshot(target)
        identifier = secrets.token_urlsafe(18)
        row = self._changes[identifier] = _Change(pending, written)
        return dict(row.summary(), changed=True, id=identifier, sha256=written.digest)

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
        if action == "delete":
            with self._directory(parts[:-1]) as (parent, _held):
                with self._driver.exclusive(parent / parts[-1], remove=True) as (handle, raw_handle):
                    if before is not None and self._snapshot(handle) != before:
                        _fail("changed")
                    self._driver.delete_owned(raw_handle)
            identifier = secrets.token_urlsafe(18)
            row = self._changes[identifier] = _Change(pending, None)
            self._reads.pop(self._key(parts), None)
            return dict(row.summary(), changed=True, id=identifier)
        if before and new == before.raw:
            if self._read(parts) != before:
                _fail("changed")
            return dict(_summary(parts, before.raw, new), changed=False, sha256=before.digest)
        create = action == "create"
        with self._directory(parts[:-1], create_missing=create) as (parent, _held):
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

    def change_details(self):
        with self._lock:
            self._live()
            return [
                dict(change.summary(), id=identifier, **change.preview())
                for identifier, change in self._changes.items()
            ]

    def _change(self, change_id):
        if not isinstance(change_id, str) or change_id not in self._changes:
            _fail("expired")
        return self._changes[change_id]

    def change_path(self, change_id):
        with self._lock:
            self._live()
            change = self._change(change_id)
            if change.pending.pc_path is not None:
                if change.written is None or not change.pending.pc_path.is_file():
                    _fail("changed")
                if self._pc_snapshot(change.pending.pc_path) != change.written:
                    _fail("changed")
                return change.pending.pc_path
            try:
                if change.written is None or self._read(change.pending.parts) != change.written:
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
            if change.pending.pc_path is not None:
                target = change.pending.pc_path
                if change.written is None:
                    if before is not None and not target.exists():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(before.raw)
                else:
                    if not target.is_file() or self._pc_snapshot(target) != change.written:
                        _fail("changed")
                    if before is None:
                        target.unlink()
                    else:
                        target.write_bytes(before.raw)
                del self._changes[change_id]
                return {"status": "complete", "operation": "undo", "result": {"path": str(target)}}
            try:
                with self._directory(parts[:-1]) as (parent, _held):
                    if change.written is None:
                        if before is None:
                            _fail("changed")
                        with self._driver.exclusive(parent / parts[-1], create=True) as (handle, _raw):
                            self._write(handle, before.raw)
                    else:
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
            return {"status": "complete", "operation": "undo", "result": {"path": "/".join(parts)}}
