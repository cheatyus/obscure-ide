"""Ephemeral, bounded text snapshots from the native Chat attachment picker.

No renderer path, workspace scan, persistent storage, provider call, or upload.
The caller previews metadata and confirms the exact snapshot with the recipient
before sending its text as user data. An explicit fresh selection is needed to
send any later version of the file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import unicodedata

from preview import open_regular_readonly
from workspace import linklike


MAX_ATTACHMENTS = 5
MAX_ATTACHMENT_BYTES = 64 * 1024
MAX_ATTACHMENT_TOTAL = 128 * 1024
TEXT_SUFFIXES = frozenset("""
 .txt .md .markdown .rst .log .csv .tsv .json .jsonc .xml .yaml .yml .toml
 .ini .cfg .conf .py .pyw .js .jsx .mjs .cjs .ts .tsx .vue .svelte .astro
 .css .scss .sass .less .html .htm .c .cc .cpp .cxx .h .hpp .cs .rs .go .java
 .kt .lua .sql .prisma .graphql .gql .sh .bat .cmd .ps1 .psm1 .sln .slnx
 .vcxproj .csproj
""".split())
_TOKEN = re.compile(r"[A-Za-z0-9_-]{32}\Z")
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])(?:\.|$)", re.I)
_PRIVATE_NAMES = {".env", ".git-credentials", ".netrc", ".npmrc", ".pypirc", "credentials.json", "secrets.json"}
_DETAILS = {
    "count": "Anexe até cinco arquivos de texto.",
    "bytes": "Cada anexo pode ter até 64 KiB, com 128 KiB no total.",
    "format": "Anexe apenas arquivos de texto UTF-8 não vazios.",
    "private": "Não anexe arquivos de credenciais ou configurações .env.",
    "path": "Escolha um arquivo local que não seja link ou atalho.",
    "changed": "O anexo mudou durante a leitura. Selecione o arquivo novamente.",
    "missing": "Um dos anexos não está mais disponível. Selecione-o novamente.",
}


class ChatAttachmentError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(_DETAILS[code])


@dataclass(frozen=True, slots=True)
class TextAttachment:
    id: str
    name: str
    size: int
    text: str = field(repr=False)

    def metadata(self) -> dict[str, str | int]:
        return {"id": self.id, "name": self.name, "size": self.size,
                "kind": "text", "mime": "text/plain"}


def _bad_component(component: str) -> bool:
    return (component == ".." or component.endswith((" ", ".")) or _RESERVED.match(component) is not None
            or any(c in ':<>|"*?/\\' or unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in component))


def _local_drive(path: Path) -> bool:
    if os.name != "nt":
        return True
    import ctypes
    from ctypes import wintypes
    # Reject mapped network drives as well as obvious UNC/device path names.
    get_type = ctypes.WinDLL("kernel32").GetDriveTypeW
    get_type.argtypes = [wintypes.LPCWSTR]
    get_type.restype = wintypes.UINT
    return get_type(path.anchor) in (2, 3, 6)  # Removable, fixed, or RAM disk.


def _validate_filename(name: str) -> str:
    if not isinstance(name, str) or not 1 <= len(name) <= 140 or _bad_component(name):
        raise ChatAttachmentError("path")
    folded = name.casefold()
    if folded in _PRIVATE_NAMES or folded.startswith(".env."):
        raise ChatAttachmentError("private")
    if Path(name).suffix.casefold() not in TEXT_SUFFIXES:
        raise ChatAttachmentError("format")
    return name


def _decode_attachment_bytes(raw: bytes, name: str) -> TextAttachment:
    if len(raw) > MAX_ATTACHMENT_BYTES:
        raise ChatAttachmentError("bytes")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise ChatAttachmentError("format") from None
    if not text.strip() or any(c not in "\t\r\n" and unicodedata.category(c) == "Cc" for c in text):
        raise ChatAttachmentError("format")
    return TextAttachment(secrets.token_urlsafe(24), name, len(raw), text)


def _picked_path(source) -> Path:
    if not isinstance(source, (str, Path)):
        raise ChatAttachmentError("path")
    try:
        path = Path(source)
        if (not path.is_absolute() or str(source).startswith((r"\\", "//")) or len(path.name) > 140
                or path == path.parent or any(_bad_component(part) for part in path.parts[1:])
                or not _local_drive(path)):
            raise ChatAttachmentError("path")
    except (OSError, TypeError, RuntimeError):
        raise ChatAttachmentError("path") from None
    _validate_filename(path.name)
    return path


def _path_status(path: Path):
    # Check ancestors from the drive down before accessing any child.
    if any(linklike(part) for part in (*reversed(path.parents), path)):
        raise ChatAttachmentError("path")
    result = path.lstat()
    if not stat.S_ISREG(result.st_mode):
        raise ChatAttachmentError("path")
    return result


def _stamp(info):
    # Windows ctime can differ between path and descriptor APIs. Compare it
    # within each API, and compare common identity metadata between them.
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _text_snapshot(source) -> TextAttachment:
    path = _picked_path(source)
    try:
        before = _path_status(path)
        if before.st_size > MAX_ATTACHMENT_BYTES:
            raise ChatAttachmentError("bytes")
        with open_regular_readonly(path) as (handle, size):
            held = _stamp(os.fstat(handle.fileno()))
            if _stamp(before)[:4] != held[:4] or size != before.st_size:
                raise ChatAttachmentError("changed")
            raw = handle.read(MAX_ATTACHMENT_BYTES + 1)
            if (_stamp(os.fstat(handle.fileno())) != held or len(raw) != size
                    or _stamp(_path_status(path)) != _stamp(before)):
                raise ChatAttachmentError("changed")
    except (OSError, RuntimeError, ValueError) as exc:
        if isinstance(exc, ChatAttachmentError):
            raise
        raise ChatAttachmentError("path") from None
    if len(raw) > MAX_ATTACHMENT_BYTES:
        raise ChatAttachmentError("bytes")
    return _decode_attachment_bytes(raw, path.name)


class ChatAttachments:
    """Small in-memory draft registry. Only stage() may read chosen files."""

    def __init__(self):
        self._lock = threading.Lock()
        self._items: dict[str, TextAttachment] = {}
        self._generation = 0

    def _stage_batch(self, picked, reader, *, pre_generation: int | None = None) -> list[dict[str, str | int]]:
        with self._lock:
            generation = self._generation if pre_generation is None else pre_generation
            if generation != self._generation:
                raise ChatAttachmentError("missing")
            if len(self._items) + len(picked) > MAX_ATTACHMENTS:
                raise ChatAttachmentError("count")
        batch = []
        for source in picked:
            row = reader(source)
            batch.append(row)
            if sum(item.size for item in batch) > MAX_ATTACHMENT_TOTAL:
                raise ChatAttachmentError("bytes")
        with self._lock:
            if generation != self._generation:
                raise ChatAttachmentError("missing")
            if len(self._items) + len(batch) > MAX_ATTACHMENTS:
                raise ChatAttachmentError("count")
            if sum(row.size for row in (*self._items.values(), *batch)) > MAX_ATTACHMENT_TOTAL:
                raise ChatAttachmentError("bytes")
            self._items.update((row.id, row) for row in batch)
        return [row.metadata() for row in batch]

    def stage(self, pick_files) -> list[dict[str, str | int]]:
        """Return metadata for new snapshots, or [] when the native picker cancels."""
        with self._lock:
            generation = self._generation
        picked = pick_files()
        if not isinstance(picked, (list, tuple)):
            if picked is None:
                return []
            raise ChatAttachmentError("path")
        if not picked:
            return []
        return self._stage_batch(picked, _text_snapshot, pre_generation=generation)

    def stage_memory(self, files) -> list[dict[str, str | int]]:
        """Validate and stage dropped UTF-8 text files delivered by the renderer."""
        if not isinstance(files, (list, tuple)):
            raise ChatAttachmentError("path")
        if not files:
            return []

        def read_entry(entry) -> TextAttachment:
            if not isinstance(entry, dict):
                raise ChatAttachmentError("path")
            raw_name = entry.get("name")
            raw_text = entry.get("text")
            if not isinstance(raw_name, str) or "/" in raw_name or "\\" in raw_name:
                raise ChatAttachmentError("path")
            name = _validate_filename(raw_name.strip())
            if not isinstance(raw_text, str):
                raise ChatAttachmentError("format")
            try:
                raw = raw_text.encode("utf-8")
            except UnicodeEncodeError:
                raise ChatAttachmentError("format") from None
            return _decode_attachment_bytes(raw, name)

        return self._stage_batch(files, read_entry)

    def select(self, ids) -> tuple[TextAttachment, ...]:
        """Resolve immutable authorized snapshots; never reopen any paths."""
        if ids is None:
            return ()
        if (not isinstance(ids, list) or len(ids) > MAX_ATTACHMENTS
                or any(not isinstance(id, str) or not _TOKEN.fullmatch(id) for id in ids)
                or len(set(ids)) != len(ids)):
            raise ChatAttachmentError("missing")
        with self._lock:
            try:
                return tuple(self._items[id] for id in ids)
            except KeyError:
                raise ChatAttachmentError("missing") from None

    def remove(self, id: str) -> bool:
        if not isinstance(id, str) or not _TOKEN.fullmatch(id):
            return False
        with self._lock:
            return self._items.pop(id, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._generation += 1
