"""Read bounded Unicode text for the editor's explicit Paste command."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import time


MAX_BYTES = 2 * 1024 * 1024
CF_UNICODETEXT = 13


def decode_text(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ValueError("O texto da área de transferência excede o limite de 2 MiB.")
    # CF_UNICODETEXT ends at the first *aligned* UTF-16 NUL. Ignore allocation padding.
    units = memoryview(data)[:len(data) & ~1].cast("H")
    for index, unit in enumerate(units):
        if unit == 0:
            return data[:index * 2].decode("utf-16-le")
    raise ValueError("O texto da área de transferência não está completo.")


def clipboard_text() -> str:
    if os.name != "nt":
        raise RuntimeError("A leitura nativa da área de transferência é exclusiva do Windows.")
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(.012)
    else:
        raise RuntimeError("A área de transferência está ocupada. Tente colar novamente.")
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ""
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            raise RuntimeError("Não foi possível ler o texto da área de transferência.")
        size = kernel32.GlobalSize(handle)
        if not 1 < size <= MAX_BYTES:
            raise ValueError("O texto da área de transferência é inválido ou excede 2 MiB.")
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            raise RuntimeError("Não foi possível ler o texto da área de transferência.")
        try:
            return decode_text(ctypes.string_at(pointer, size))
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
