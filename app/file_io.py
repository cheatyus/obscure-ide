"""Decode and save supported source text, preserving its newline style."""
from __future__ import annotations

from pathlib import Path
import tempfile


def detected_format(data: bytes) -> tuple[str, str, str]:
    encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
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
    contents = text.replace("\n", newline).encode(encoding)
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
