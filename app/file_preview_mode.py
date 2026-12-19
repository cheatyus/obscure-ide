"""Recognize common binary documents from a bounded, non-executing peek."""
from codecs import BOM_UTF16_BE, BOM_UTF16_LE


DOCUMENT_PEEK = 4096
# Static libraries can have a purely ASCII archive header; PE/COFF object
# files carry NUL bytes (for example the optional-header size in a .obj).
_ARCHIVE_MAGICS = (b"!<arch>\n", b"!<thin>\n",
                   b"Microsoft C/C++ MSF 7.00\r\n\x1aDS", b"\x7fELF")


def has_binary_prefix(prefix: bytes) -> bool:
    # U+FEFF declares UTF-16, where ASCII text naturally contains NUL
    # bytes. The actual decoder can still reject malformed UTF-16.
    if prefix.startswith((BOM_UTF16_LE, BOM_UTF16_BE)):
        return False
    return b"\0" in prefix or prefix.startswith(_ARCHIVE_MAGICS)
