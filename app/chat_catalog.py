"""A read-only, per-user catalog of explicitly selectable chat text."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
from itertools import islice
import json
import os
from pathlib import Path
import re
import stat
from threading import RLock

MAX_ITEMS = 512
MAX_TEXT_BYTES = 256 * 1024
_MAX_METADATA_BYTES = 4096
_MAX_ENTRIES = 8192
_MAX_DIRECTORIES = 2048
_MAX_DEPTH = 8
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_ID = re.compile(r"(skill|agent)-local-[a-f0-9]{24}\Z")
_FIELD = re.compile(r"^(name|description):[ \t]*(.*)$")
_KINDS = {"skills": "skill", "agents": "agent"}
_GENERIC_FILES = {"readme.md", "changelog.md", "contributing.md", "license.md"}
_MESSAGES = {
    "invalid_kind": "Choose Skills or Agents.",
    "not_found": "This catalog item is unavailable. Refresh the list.",
    "invalid_text": "The selected item must be nonempty UTF-8 text, up to 256 KiB.",
}


class ChatCatalogError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(_MESSAGES[code])


class _PosixAccess:
    @contextmanager
    def directory(self, path, parent):
        fd = os.open(path if parent is None else path.name,
                     os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            yield fd
        finally:
            os.close(fd)

    @staticmethod
    def entries(path, handle):
        return os.scandir(handle)

    @contextmanager
    def file(self, path, parent):
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with _file_from_fd(os.open(path.name, flags, dir_fd=parent)) as opened:
            yield opened


@contextmanager
def _file_from_fd(fd):
    try:
        handle = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    with handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or getattr(info, "st_file_attributes", 0) & _REPARSE:
            raise OSError
        yield handle, info.st_size


class _WindowsAccess:
    """Keep parent directories pinned while opening a regular, non-reparse file."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("attributes", wintypes.DWORD), ("created", wintypes.FILETIME),
                        ("accessed", wintypes.FILETIME), ("written", wintypes.FILETIME),
                        ("volume", wintypes.DWORD), ("high_size", wintypes.DWORD),
                        ("low_size", wintypes.DWORD), ("links", wintypes.DWORD),
                        ("high_index", wintypes.DWORD), ("low_index", wintypes.DWORD)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.c = ctypes
        self.info = Info
        self.open = kernel.CreateFileW
        self.open.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        self.open.restype = wintypes.HANDLE
        self.query = kernel.GetFileInformationByHandle
        self.query.argtypes = (wintypes.HANDLE, ctypes.POINTER(Info))
        self.query.restype = wintypes.BOOL
        self.final_name = kernel.GetFinalPathNameByHandleW
        self.final_name.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
        self.final_name.restype = wintypes.DWORD
        self.close = kernel.CloseHandle
        self.close.argtypes = (wintypes.HANDLE,)
        self.close.restype = wintypes.BOOL

    def _pin(self, path, directory):
        if len(path.drive) != 2 or not path.drive.endswith(":"):
            raise OSError
        extended = "\\\\?\\" + str(path)
        access = 0x80 if directory else 0x80000000  # read attributes or generic read
        flags = 0x00200000 | (0x02000000 if directory else 0)  # reparse point + directory semantics
        raw = self.open(extended, access, 1, None, 3, flags, None)  # share READ only, OPEN_EXISTING
        if raw == self.c.c_void_p(-1).value:
            raise self.c.WinError(self.c.get_last_error())
        try:
            info = self.info()
            if not self.query(raw, self.c.byref(info)):
                raise self.c.WinError(self.c.get_last_error())
            if info.attributes & _REPARSE or bool(info.attributes & 0x10) != directory:
                raise OSError
            if not directory and info.links != 1:
                raise OSError
            result = self.c.create_unicode_buffer(32768)
            length = self.final_name(raw, result, len(result), 0)
            if not 0 < length < len(result) or os.path.normcase(result.value.rstrip("\\")) != os.path.normcase(extended.rstrip("\\")):
                raise OSError  # A redirected or aliased opened path must not be read.
            return raw
        except BaseException:
            self.close(raw)
            raise

    @contextmanager
    def directory(self, path, parent):
        raw = self._pin(path, directory=True)
        try:
            yield raw
        finally:
            self.close(raw)

    @staticmethod
    def entries(path, handle):
        return os.scandir(path)

    @contextmanager
    def file(self, path, parent):
        import msvcrt

        raw = self._pin(path, directory=False)
        try:
            fd = msvcrt.open_osfhandle(raw, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
        except BaseException:
            self.close(raw)
            raise
        with _file_from_fd(fd) as opened:
            yield opened


def _access():
    return _WindowsAccess() if os.name == "nt" else _PosixAccess()


def _pin_directory(stack, driver, directory):
    parent = None
    for part in reversed((directory, *directory.parents)):
        parent = stack.enter_context(driver.directory(part, parent))
    return parent


def _text_line(value, cap):
    return " ".join("".join(char if char.isprintable() else " " for char in value).split())[:cap]


def _scalar(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == value[-1] == '"':
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    return value


def _metadata(prefix, fallback, *, allow_heading=True):
    # Interpret only two benign display fields, not YAML objects, scripts or hooks.
    lines = prefix.decode("utf-8-sig", errors="ignore").splitlines()
    fields = {}
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() in {"---", "..."}), None)
        if end is not None:
            field = None
            for line in lines[1:end]:
                match = _FIELD.fullmatch(line)
                if match:
                    name, value = match.groups()
                    if name in fields:
                        field = None
                    elif value.strip() in {">", ">-", ">+", "|", "|-", "|+"}:
                        fields[name], field = "", name
                    else:
                        fields[name], field = _scalar(value), None
                elif field and line.startswith((" ", "\t")):
                    fields[field] += " " + line.strip()
                else:
                    field = None
    elif allow_heading and lines and lines[0].startswith("# "):
        fields["name"] = lines[0][2:]
    label = _text_line(fields.get("name", ""), 80) or _text_line(fallback, 80)
    return label or "Untitled", _text_line(fields.get("description", ""), 240)


def _matches(kind, filename, depth):
    name = filename.casefold()
    if kind == "skills":
        return name == "skill.md"
    return name == "agent.md" or (depth == 0 and name.endswith(".md") and name not in _GENERIC_FILES)


@dataclass(frozen=True)
class _Item:
    identifier: str
    relative: Path
    label: str
    description: str

    def summary(self):
        return {"id": self.identifier, "label": self.label, "description": self.description}


def _item(kind, relative, prefix):
    raw_stem = relative.stem
    generic_entry = raw_stem.casefold() in {"skill", "agent"}
    stem = relative.parent.name if generic_entry and len(relative.parts) > 1 else raw_stem
    label, description = _metadata(prefix, stem, allow_heading=generic_entry)
    name = relative.as_posix()
    if os.name == "nt":  # Windows preserves case, but renaming case alone is the same item.
        name = name.casefold()
    digest = sha256(name.encode("utf-8", errors="surrogateescape")).hexdigest()[:24]
    return _Item(f"{_KINDS[kind]}-local-{digest}", relative, label, description)


def _scan(driver, directory, kind):
    result: list[_Item] = []
    seen = 0
    directories = 0

    def walk(path, owner, depth):
        nonlocal seen, directories
        directories += 1
        if directories > _MAX_DIRECTORIES or seen >= _MAX_ENTRIES or len(result) >= MAX_ITEMS:
            return
        with driver.entries(path, owner) as listing:
            entries = list(islice(listing, _MAX_ENTRIES - seen))
        seen += len(entries)
        entries.sort(key=lambda entry: (entry.name.casefold(), entry.name))
        package = False
        children = []
        for entry in entries:
            if entry.name.startswith("."):
                continue
            candidate = path / entry.name
            try:
                if entry.is_file(follow_symlinks=False) and _matches(kind, entry.name, depth):
                    with driver.file(candidate, owner) as (handle, size):
                        if not 0 < size <= MAX_TEXT_BYTES:
                            continue
                        prefix = handle.read(_MAX_METADATA_BYTES)
                    if prefix and b"\0" not in prefix:
                        result.append(_item(kind, candidate.relative_to(directory), prefix))
                        package = True
                        if len(result) >= MAX_ITEMS:
                            return
                elif depth < _MAX_DEPTH and entry.is_dir(follow_symlinks=False):
                    children.append(candidate)
            except OSError:
                continue  # No unsafe entry, OS path or permission string exposed.
        if package and depth:  # A package's support directories aren't other skills/agents.
            return
        for child in children:
            if directories >= _MAX_DIRECTORIES or seen >= _MAX_ENTRIES or len(result) >= MAX_ITEMS:
                return
            try:
                with driver.directory(child, owner) as child_owner:
                    walk(child, child_owner, depth + 1)
            except OSError:
                continue

    try:
        with ExitStack() as stack:
            owner = _pin_directory(stack, driver, directory)
            walk(directory, owner, 0)
    except OSError:
        return []
    return sorted(result, key=lambda item: (item.label.casefold(), item.relative.as_posix().casefold(), item.identifier))


class ChatCatalog:
    """Enumerate metadata; open text only when the caller selects an opaque ID."""

    def __init__(self, directory=None):
        self.directory = Path(os.path.abspath(directory if directory is not None else Path.home() / ".obscurecode"))
        self._index: dict[str, dict[str, _Item]] = {}
        self._lock = RLock()

    def _directory(self, kind):
        if not isinstance(kind, str) or kind not in _KINDS:
            raise ChatCatalogError("invalid_kind")
        return self.directory / kind

    def items(self, kind):
        path = self._directory(kind)
        with self._lock:
            entries = _scan(_access(), path, kind)
            self._index[kind] = {entry.identifier: entry for entry in entries}
        return [entry.summary() for entry in entries]

    def load(self, kind, identifier):
        root = self._directory(kind)
        if not isinstance(identifier, str) or not _ID.fullmatch(identifier) or not identifier.startswith(_KINDS[kind] + "-"):
            raise ChatCatalogError("not_found")
        with self._lock:
            if kind not in self._index:
                self.items(kind)
            item = self._index[kind].get(identifier)
        if item is None:
            raise ChatCatalogError("not_found")
        path = root / item.relative
        driver = _access()
        try:
            with ExitStack() as stack:
                owner = _pin_directory(stack, driver, path.parent)
                with driver.file(path, owner) as (handle, size):
                    if not 0 < size <= MAX_TEXT_BYTES:
                        raise ChatCatalogError("invalid_text")
                    raw = handle.read(MAX_TEXT_BYTES + 1)
        except OSError:
            raise ChatCatalogError("not_found") from None
        try:
            if len(raw) > MAX_TEXT_BYTES or b"\0" in raw:
                raise UnicodeError
            text = raw.decode("utf-8-sig")
            if not text.strip():
                raise UnicodeError
        except UnicodeError:
            raise ChatCatalogError("invalid_text") from None
        return {**_item(kind, item.relative, raw[:_MAX_METADATA_BYTES]).summary(), "text": text}
