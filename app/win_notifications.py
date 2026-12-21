from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import math
import os
import pathlib
import struct
import subprocess
import zlib

if os.name == "nt":
    import winreg
    import winsound
else:  # pragma: no cover - non-Windows hosts
    winreg = None
    winsound = None

_AUMID = "Obscure.IDE"
_APP_DISPLAY_NAME = "Obscure"
_ICON_FILENAME = "obscure-toast-icon-v2.png"
_CHIME_PREFIX = "obscure-chime-v1"
_CREATE_NO_WINDOW = 0x08000000
_FLASHW_TRAY = 0x00000002
_FLASHW_TIMERNOFG = 0x0000000C
_GA_ROOT = 2

_IDENTITY_DONE = False
_CHIME_WAVS: dict[str, bytes] = {}
_CHIME_PATHS: dict[str, pathlib.Path] = {}


class _FLASHWINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("hwnd", wintypes.HWND),
        ("dwFlags", wintypes.DWORD),
        ("uCount", wintypes.UINT),
        ("dwTimeout", wintypes.DWORD),
    ]


_TOAST_PS_SCRIPT = "\n".join([
    "$ProgressPreference = 'SilentlyContinue'",
    "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null",
    "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null",
    "$aumid = $env:OBSCURE_TOAST_AUMID",
    "$title = [System.Security.SecurityElement]::Escape($env:OBSCURE_TOAST_TITLE)",
    "$body  = [System.Security.SecurityElement]::Escape($env:OBSCURE_TOAST_BODY)",
    "$xmlStr = \"<toast><visual><binding template='ToastGeneric'><text>$title</text><text>$body</text></binding></visual><audio silent='true'/></toast>\"",
    "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument",
    "$xml.LoadXml($xmlStr)",
    "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)",
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($aumid).Show($toast)",
])
_TOAST_PS_ENCODED = base64.b64encode(_TOAST_PS_SCRIPT.encode("utf-16le")).decode("ascii")


def _clean_text(value: object, limit: int, fallback: str = "") -> str:
    text = " ".join(str(value or "").split())
    if not text:
        text = fallback
    return text[:limit]


def _make_badge_png(size: int = 64) -> bytes:
    """Build a crisp transparent-background Obscure header emblem in RGBA PNG format."""
    rows: list[bytes] = []
    cx = cy = (size - 1) / 2.0
    r_outer = size * 0.36
    r_inner = size * 0.21
    for y in range(size):
        row = bytearray([0])
        dy = y - cy
        for x in range(size):
            dx = x - cx
            d = math.hypot(dx, dy)
            ring = min(
                max(0.0, min(1.0, r_outer - d + 0.75)),
                max(0.0, min(1.0, d - r_inner + 0.75)),
            )
            if ring <= 0.0:
                row.extend((0, 0, 0, 0))
                continue
            mix = max(0.0, min(1.0, 0.5 + (dx - dy) / max(1.0, size * 0.8)))
            r = int(round(135 + (235 - 135) * mix))
            g = int(round(182 + (242 - 182) * mix))
            b = int(round(255 - 8 * mix))
            a = int(round(ring * 255))
            row.extend((r, g, b, a))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def _data_dir() -> pathlib.Path | None:
    if os.name != "nt":
        return None
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if not base:
        return None
    target = pathlib.Path(base) / "ObscureProject"
    try:
        target.mkdir(parents=True, exist_ok=True)
        return target
    except Exception:
        return None


def _toast_icon_path() -> pathlib.Path | None:
    root = _data_dir()
    if root is None:
        return None
    try:
        target = root / _ICON_FILENAME
        if not target.is_file() or target.stat().st_size < 200:
            target.write_bytes(_make_badge_png(96))
        return target
    except Exception:
        return None


def _chime_wav_path(kind: str) -> pathlib.Path | None:
    cached = _CHIME_PATHS.get(kind)
    if cached is not None and cached.is_file():
        return cached
    root = _data_dir()
    if root is None:
        return None
    wav = _CHIME_WAVS.get(kind)
    if wav is None:
        wav = _build_chime_wav(kind)
        _CHIME_WAVS[kind] = wav
    try:
        target = root / f"{_CHIME_PREFIX}-{kind}.wav"
        if not target.is_file() or target.stat().st_size != len(wav):
            target.write_bytes(wav)
        _CHIME_PATHS[kind] = target
        return target
    except Exception:
        return None


def ensure_windows_identity() -> tuple[str, str]:
    """Register Obscure's AUMID and icon so Windows 11 toasts identify Obscure natively."""
    global _IDENTITY_DONE
    if os.name != "nt":
        return (_AUMID, "")
    icon_path = _toast_icon_path()
    icon_posix = icon_path.as_posix() if icon_path else ""
    if _IDENTITY_DONE:
        return (_AUMID, icon_posix)
    _IDENTITY_DONE = True
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_AUMID)
    except Exception:
        pass
    if winreg is not None:
        try:
            key_path = rf"Software\Classes\AppUserModelId\{_AUMID}"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, _APP_DISPLAY_NAME)
                winreg.SetValueEx(key, "ShowInSettings", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "IconBackgroundColor", 0, winreg.REG_SZ, "00000000")
                if icon_path:
                    winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(icon_path))
        except Exception:
            pass
    return (_AUMID, icon_posix)


def is_window_focused(hwnd: int | None) -> bool:
    """Return True when hwnd (or any owned/child window in its process) is foreground."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        hw = wintypes.HWND(hwnd)
        if user32.IsIconic(hw):
            return False
        fg = user32.GetForegroundWindow()
        if not fg:
            return False
        if fg == hwnd or user32.GetAncestor(wintypes.HWND(fg), _GA_ROOT) == hwnd:
            return True
        fg_pid = wintypes.DWORD(0)
        hw_pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(wintypes.HWND(fg), ctypes.byref(fg_pid))
        user32.GetWindowThreadProcessId(hw, ctypes.byref(hw_pid))
        return bool(fg_pid.value and fg_pid.value == hw_pid.value)
    except Exception:
        return False


def flash_taskbar(hwnd: int | None) -> bool:
    """Subtly flash the Windows taskbar button when Obscure finishes work in background."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        if is_window_focused(hwnd):
            return False
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FlashWindowEx.argtypes = [ctypes.POINTER(_FLASHWINFO)]
        user32.FlashWindowEx.restype = wintypes.BOOL
        info = _FLASHWINFO(
            ctypes.sizeof(_FLASHWINFO),
            wintypes.HWND(hwnd),
            _FLASHW_TRAY | _FLASHW_TIMERNOFG,
            3,
            0,
        )
        user32.FlashWindowEx(ctypes.byref(info))
        return True
    except Exception:
        return False


def _chime_spec(kind: str) -> list[tuple[float, float, float]]:
    if kind == "error":
        return [(392.00, 0.00, 0.14), (311.13, 0.095, 0.24)]
    if kind == "attention":
        return [(523.25, 0.00, 0.13), (659.25, 0.090, 0.24)]
    return [(587.33, 0.00, 0.12), (880.00, 0.085, 0.26)]


def _build_chime_wav(kind: str) -> bytes:
    """Synthesize a gentle two-note PCM WAV cue in memory (never Windows default beep)."""
    sample_rate = 44100
    notes = _chime_spec(kind)
    total_sec = max(start + dur for _, start, dur in notes) + 0.02
    n_samples = int(sample_rate * total_sec)
    pcm = bytearray()
    attack_sec = 0.008
    amp = 0.18
    for i in range(n_samples):
        t = i / sample_rate
        val = 0.0
        for freq, start, dur in notes:
            dt = t - start
            if 0.0 <= dt < dur:
                env = min(1.0, dt / attack_sec) * math.exp(-7.2 * (dt / dur))
                wave = 0.85 * math.sin(2.0 * math.pi * freq * dt) + 0.15 * math.sin(
                    4.0 * math.pi * freq * dt
                )
                val += amp * env * wave
        sample = max(-32767, min(32767, int(val * 32767.0)))
        pcm.extend(struct.pack("<h", sample))
    data_size = len(pcm)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_size,
    )
    return header + bytes(pcm)


def play_app_chime(kind: str = "info") -> bool:
    """Play Obscure's own synthesized WAV chime asynchronously without OS sound fallback."""
    if os.name != "nt" or winsound is None:
        return False
    key = kind if kind in ("error", "attention") else "info"
    wav_path = _chime_wav_path(key)
    if wav_path is not None:
        try:
            winsound.PlaySound(
                str(wav_path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
            return True
        except Exception:
            pass
    wav = _CHIME_WAVS.get(key)
    if wav is None:
        wav = _build_chime_wav(key)
        _CHIME_WAVS[key] = wav
    try:
        import threading

        threading.Thread(
            target=winsound.PlaySound,
            args=(wav, winsound.SND_MEMORY | winsound.SND_NODEFAULT),
            daemon=True,
        ).start()
        return True
    except Exception:
        return False


def show_windows_toast(title: str = "Obscure", body: str = "", kind: str = "info") -> bool:
    """Show a silent native Windows 11 Action Center ToastNotification for Obscure."""
    if os.name != "nt":
        return False
    del kind  # visual framing comes cleanly from Windows Action Center
    clean_title = _clean_text(title, 80, _APP_DISPLAY_NAME)
    clean_body = _clean_text(body, 240, "")
    if not clean_body and clean_title == _APP_DISPLAY_NAME:
        return False
    aumid, icon_posix = ensure_windows_identity()
    env = os.environ.copy()
    env["OBSCURE_TOAST_AUMID"] = aumid
    env["OBSCURE_TOAST_TITLE"] = clean_title
    env["OBSCURE_TOAST_BODY"] = clean_body
    env["OBSCURE_TOAST_ICON"] = icon_posix
    try:
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-EncodedCommand",
                _TOAST_PS_ENCODED,
            ],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_CREATE_NO_WINDOW,
        )
        return True
    except Exception:
        return False


def notify_completion(
    hwnd: int | None = None,
    title: str = "Obscure",
    body: str = "",
    kind: str = "info",
    *,
    show_banner: bool = True,
    play_sound: bool = True,
) -> bool:
    """Deliver native completion feedback: silent Win11 Action Center toast + Obscure WAV cue."""
    if os.name != "nt":
        return False
    if is_window_focused(hwnd):
        return False
    ok = False
    if show_banner:
        ok = show_windows_toast(title, body, kind) or ok
        ok = flash_taskbar(hwnd) or ok
    if play_sound:
        ok = play_app_chime(kind) or ok
    return ok
