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


def write_clipboard_text(text: str) -> bool:
    if os.name != "nt":
        raise RuntimeError("A gravação nativa da área de transferência é exclusiva do Windows.")
    if not isinstance(text, str):
        raise ValueError("Conteúdo inválido para copiar.")
    raw = (text + "\0").encode("utf-16-le")
    if len(raw) > MAX_BYTES:
        raise ValueError("O texto da área de transferência excede o limite de 2 MiB.")
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    gmem_moveable = 0x0002
    handle = kernel32.GlobalAlloc(gmem_moveable, len(raw))
    if not handle:
        raise RuntimeError("Não foi possível alocar memória para copiar.")
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        raise RuntimeError("Não foi possível gravar na área de transferência.")
    try:
        ctypes.memmove(ptr, raw, len(raw))
    finally:
        kernel32.GlobalUnlock(handle)

    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(.012)
    else:
        kernel32.GlobalFree(handle)
        raise RuntimeError("A área de transferência está ocupada. Tente copiar novamente.")
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            raise RuntimeError("Não foi possível gravar na área de transferência.")
        return True
    finally:
        user32.CloseClipboard()
