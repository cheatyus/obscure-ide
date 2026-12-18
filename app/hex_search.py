"""Literal, read-only, resumable search over a user-granted local file."""
from __future__ import annotations

from preview import open_regular_readonly

# Limits apply to candidate *starts*. At most MAX_PATTERN-1 trailing bytes
# of lookahead per block keep matches crossing a block or request boundary.
BLOCK = 256 * 1024
SCAN_BUDGET = 32 * 1024 * 1024
MAX_PATTERN = 4096
MAX_SAFE_INTEGER = (1 << 53) - 1


def _pattern(query, mode):
    if not isinstance(query, str) or not query:
        raise ValueError("Digite um texto ou uma sequência hexadecimal.")
    if mode == "hex":
        if len(query) > 4 * MAX_PATTERN:
            raise ValueError("Consulta hexadecimal longa demais.")
        try:
            # Accept compact or whitespace-separated whole bytes, not split nibbles.
            pattern = bytes.fromhex(query)
        except ValueError:
            raise ValueError("Use pares hexadecimais, por exemplo DE AD BE EF.") from None
    elif mode == "text":
        if len(query) > MAX_PATTERN:
            raise ValueError("O texto de busca é longo demais.")
        try:
            pattern = query.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("O texto de busca não é UTF-8 válido.") from None
    else:
        raise ValueError("Selecione a busca por bytes hexadecimais ou texto UTF-8.")
    if not 1 <= len(pattern) <= MAX_PATTERN:
        raise ValueError("A busca aceita de 1 a 4096 bytes por sequência.")
    return pattern


def find_bytes_in_file(path, query, mode, offset, direction):
    """offset is an inclusive candidate start. prev(size) starts at the last possible match.

    'scanned' is the number of candidate starts resolved in this call. On a
    miss, next_offset is the first unexamined start, or None at the real end.
    A match also returns None for next_offset: ask from match +/- 1 to
    search again, including overlapping occurrences.
    """
    if type(offset) is not int or not 0 <= offset <= MAX_SAFE_INTEGER:
        raise ValueError("Posição inicial de busca inválida.")
    if direction not in ("next", "prev"):
        raise ValueError("Direção de busca inválida.")
    pattern = _pattern(query, mode)
    length = len(pattern)
    forward = direction == "next"
    with open_regular_readonly(path) as (file, size):
        if offset > size or size > MAX_SAFE_INTEGER:
            raise ValueError("Posição ou tamanho de arquivo fora do intervalo permitido.")
        last = size - length
        cursor = offset if forward else min(offset, last)
        scanned = 0
        while 0 <= cursor <= last and scanned < SCAN_BUDGET:
            remaining = last - cursor + 1 if forward else cursor + 1
            count = min(BLOCK, SCAN_BUDGET - scanned, remaining)
            start = cursor if forward else cursor - count + 1
            file.seek(start)
            window = file.read(count + length - 1)
            if len(window) != count + length - 1:
                raise ValueError("O arquivo mudou de tamanho durante a busca. Reabra a aba.")
            index = window.find(pattern) if forward else window.rfind(pattern)
            if index >= 0:
                scanned += index + 1 if forward else count - index
                return {"offset": start + index, "length": length,
                        "next_offset": None, "scanned": scanned}
            scanned += count
            cursor += count if forward else -count
    return {"offset": None, "length": length,
            "next_offset": cursor if 0 <= cursor <= last else None, "scanned": scanned}
