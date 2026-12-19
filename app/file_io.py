"""Decode and save supported source text, preserving its newline style."""
from __future__ import annotations

from codecs import BOM_UTF16_BE, BOM_UTF16_LE, BOM_UTF8
from pathlib import Path
import re
import tempfile

from syntax import C_FAMILY_SUFFIXES


WINDOWS_SCRIPT_SUFFIXES = {".bat", ".cmd", ".ps1", ".psm1", ".psd1"}
WINDOWS_ANSI_SUFFIXES = WINDOWS_SCRIPT_SUFFIXES | C_FAMILY_SUFFIXES
SOURCE_BINARY_CONTROLS = re.compile(rb"[\x00-\x08\x0e-\x1f\x7f]")
UTF16_BOMS = {"utf-16-le": BOM_UTF16_LE, "utf-16-be": BOM_UTF16_BE}


def detected_format(data: bytes, *, suffix: str = "") -> tuple[str, str, str]:
    extension = suffix.lower()
    for codec, bom in UTF16_BOMS.items():
        if data.startswith(bom):
            encoding = codec
            text = data[len(bom):].decode(encoding)
            break
    else:
        encoding = "utf-8-sig" if data.startswith(BOM_UTF8) else "utf-8"
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            if encoding != "utf-8" or extension not in WINDOWS_ANSI_SUFFIXES:
                raise
            # Classic Windows scripts and Visual Studio sources can use
            # Western Windows ANSI rather than UTF-8. Do not guess for
            # arbitrary extensions or for data containing binary controls.
            if extension in C_FAMILY_SUFFIXES and SOURCE_BINARY_CONTROLS.search(data):
                raise
            encoding = "cp1252"
            text = data.decode(encoding)
    if "\0" in text:
        raise ValueError("Arquivo binário não suportado.")
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    newline = "\r\n" if crlf > lf and crlf >= cr else "\r" if cr > lf else "\n"
    return text.replace("\r\n", "\n").replace("\r", "\n"), encoding, newline


def write_text(path: Path, text: str, encoding: str, newline: str) -> None:
    """Stage the save beside the target so a failed write preserves the original."""
    destination = path.resolve()
    contents = UTF16_BOMS.get(encoding, b"") + text.replace("\n", newline).encode(encoding)
    scratch: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".obscure-", dir=destination.parent, delete=False) as handle:
            scratch = Path(handle.name)
            handle.write(contents)
        if destination.exists():
            scratch.chmod(destination.stat().st_mode & 0o777)
        scratch.replace(destination)
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)
