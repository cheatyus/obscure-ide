"""Same-volume rename and recoverable moves. Never overwrite an existing destination."""
from __future__ import annotations

from datetime import datetime, timezone
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import sys
import uuid

from workspace import linklike

RESERVED_WIN = re.compile(r"^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])$", re.I)


def validate_filename(name):
    if (not isinstance(name, str) or not name or name in {".", ".."} or name[-1] in ". "
            or any(ord(c) < 32 or c in '\\/:*?"<>|' for c in name)
            or len(name.encode("utf-16-le")) > 510
            or RESERVED_WIN.fullmatch(name.split(".", 1)[0].rstrip(" "))):
        raise ValueError("Nome inválido. Informe apenas um nome de arquivo ou pasta do Windows.")
    return name


def rename_no_replace(src, dst):
    """Atomic, fail-closed rename; the OS must refuse overwriting the target."""
    if os.name == "nt":
        # CPython os.rename uses MoveFileExW without REPLACE_EXISTING on Windows.
        os.rename(src, dst)
    elif sys.platform.startswith("linux"):
        libc = ctypes.CDLL(None, use_errno=True)
        try:
            fn = libc.renameat2
        except AttributeError:
            raise OSError("Renomeação segura indisponível neste sistema.") from None
        fn.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        fn.restype = ctypes.c_int
        if fn(-100, os.fsencode(src), -100, os.fsencode(dst), 1):  # AT_FDCWD, RENAME_NOREPLACE
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), str(dst))
    else:
        raise OSError("Renomeação segura indisponível neste sistema.")


def recoverable_move(src: Path, recovery: Path, kind: str):
    """Make the source disappear only via an intact move to a recorded, same-volume location."""
    if src.is_relative_to(recovery) or recovery.is_relative_to(src):
        raise ValueError("A pasta de recuperação e os arquivos nela estão protegidos.")
    if src.resolve(strict=True) != src or linklike(src):
        raise ValueError("Links não podem ser movidos para a recuperação.")
    recovery.mkdir(parents=True, exist_ok=True)
    if linklike(recovery) or recovery.resolve(strict=True) != recovery:
        raise ValueError("A pasta de recuperação não pode ser um link.")
    if src.stat().st_dev != recovery.stat().st_dev:
        raise ValueError("Não é possível recuperar de outro disco. Nenhum arquivo foi removido.")
    records = recovery / uuid.uuid4().hex
    records.mkdir()
    container = records / "files"
    container.mkdir()
    destination = container / src.name
    manifest = records / "restore.json"
    with manifest.open("x", encoding="utf-8") as handle:
        json.dump({"version": 1, "original_path": str(src),
                   "stored_path": f"files/{src.name}", "kind": kind,
                   "moved_at": datetime.now(timezone.utc).isoformat()},
                  handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    # Do not copy across volumes or fall back to unlinking. An unsuccessful attempt
    # leaves the source unchanged. The recovery folder does not auto-purge.
    try:
        rename_no_replace(src, destination)
    except OSError as error:
        if error.errno == errno.EXDEV or getattr(error, "winerror", None) == 17:
            raise ValueError("Não é possível recuperar de outro disco. Nenhum arquivo foi removido.") from None
        raise
