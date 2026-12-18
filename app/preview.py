"""Read-only, bounded inspection of local files granted by the native picker."""
from __future__ import annotations

from base64 import b64encode
from contextlib import contextmanager
import os
import stat
from struct import Struct
import zlib


HEX_PAGE = 4096
IMAGE_LIMIT = 6 * 1024 * 1024
IMAGE_MAX_SIDE = 4096
IMAGE_MAX_PIXELS = 8 * 1024 * 1024
IMAGE_MAX_ROWS = 48 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_UINT32 = Struct(">I")
_IHDR = Struct(">IIBBBBB")
_COLOR_DEPTHS = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_PASSES = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
           (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


@contextmanager
def open_regular_readonly(path):
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        st = os.fstat(handle.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("Selecione um arquivo comum.")
        yield handle, st.st_size


def hex_page(path, offset):
    if type(offset) is not int or not 0 <= offset <= (1 << 53) - 1:
        raise ValueError("Posição inválida para a visualização hexadecimal.")
    with open_regular_readonly(path) as (file, size):
        if offset > size:
            raise ValueError("Posição fora do arquivo.")
        file.seek(offset)
        raw = file.read(HEX_PAGE)
    return {"size": size, "offset": offset, "hex": raw.hex(),
            "next_offset": offset + len(raw) if raw and offset + len(raw) < size else None}


def _expected_scanlines(width, height, bits, interlace):
    passes = _PASSES if interlace else ((0, 0, 1, 1),)
    total = 0
    for x, y, dx, dy in passes:
        cols = (width - x + dx - 1) // dx
        rows = (height - y + dy - 1) // dy
        if cols > 0 and rows > 0:
            total += rows * (1 + (cols * bits + 7) // 8)
    return total


def validated_png(raw):
    """Validate a static PNG and strip ancillary metadata; keep only display chunks."""
    if not raw.startswith(PNG_SIGNATURE):
        raise ValueError("A prévia de imagem só aceita PNG válido. Use Hex para outros formatos.")
    view = memoryview(raw)
    result = bytearray(PNG_SIGNATURE)
    cursor = len(PNG_SIGNATURE)
    width = height = depth = color = palette = expected = written = 0
    decoder = zlib.decompressobj()
    saw_idat = ended_idat = saw_transparency = False
    for index in range(2048):
        start = cursor
        if start + 12 > len(raw):
            break
        length = _UINT32.unpack_from(raw, start)[0]
        cursor = start + length + 12
        if cursor > len(raw):
            break
        kind = raw[start + 4:start + 8]
        if not all(65 <= c <= 90 or 97 <= c <= 122 for c in kind):
            break
        data = view[start + 8:cursor - 4]
        if zlib.crc32(data, zlib.crc32(kind)) != _UINT32.unpack_from(raw, cursor - 4)[0]:
            break
        if saw_idat and kind != b"IDAT":
            ended_idat = True
        if kind in (b"acTL", b"fcTL", b"fdAT"):
            raise ValueError("A prévia não abre PNG animado. Use a visualização Hex.")
        if index == 0:
            if kind != b"IHDR" or length != _IHDR.size:
                break
            width, height, depth, color, comp, filt, interlace = _IHDR.unpack(data)
            if depth not in _COLOR_DEPTHS.get(color, ()) or comp != 0 or filt != 0 or interlace not in (0, 1):
                break
            if not (1 <= width <= IMAGE_MAX_SIDE and 1 <= height <= IMAGE_MAX_SIDE and width * height <= IMAGE_MAX_PIXELS):
                raise ValueError("Dimensões do PNG acima do limite de prévia.")
            expected = _expected_scanlines(width, height, depth * _CHANNELS[color], interlace)
            if expected > IMAGE_MAX_ROWS:
                raise ValueError("PNG grande demais para a prévia.")
        elif kind == b"PLTE":
            if palette or saw_idat or saw_transparency or color in (0, 4) or not 3 <= length <= 768 or length % 3:
                break
            palette = length // 3
            if color == 3 and palette > (1 << depth):
                break
        elif kind == b"tRNS":
            valid = ((color == 0 and length == 2) or (color == 2 and length == 6)
                     or (color == 3 and 1 <= length <= palette))
            if not valid or saw_transparency or saw_idat:
                break
            saw_transparency = True
        elif kind == b"IDAT":
            if ended_idat or (color == 3 and not palette):
                break
            saw_idat = True
            pending = data
            while pending:
                try:
                    written += len(decoder.decompress(pending, min(65536, expected - written + 1)))
                except zlib.error:
                    raise ValueError("Dados de imagem PNG inválidos.") from None
                if written > expected or decoder.unused_data:
                    raise ValueError("Dados de imagem PNG acima do limite esperado.")
                pending = decoder.unconsumed_tail
        elif kind == b"IEND":
            if length == 0 and saw_idat and decoder.eof and written == expected and cursor == len(raw):
                result.extend(view[start:cursor])
                return width, height, result
            break
        elif kind[0] & 0x20 == 0:  # Unexpected critical chunk, including a second IHDR.
            break
        if kind in (b"IHDR", b"PLTE", b"IDAT", b"tRNS"):
            result.extend(view[start:cursor])
    raise ValueError("Estrutura PNG incompleta ou incompatível.")


def image_preview(path):
    with open_regular_readonly(path) as (file, size):
        if size > IMAGE_LIMIT:
            raise ValueError("A prévia PNG aceita arquivos até 6 MiB. Use Hex para ver os bytes.")
        raw = file.read(IMAGE_LIMIT + 1)
    if len(raw) > IMAGE_LIMIT:
        raise ValueError("A prévia PNG aceita arquivos até 6 MiB. Use Hex para ver os bytes.")
    width, height, clean = validated_png(raw)
    return {"mime": "image/png", "base64": b64encode(clean).decode("ascii"),
            "width": width, "height": height}
