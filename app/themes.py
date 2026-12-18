"""Load the included Code - OSS theme without depending on a VS Code runtime."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys


PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
SOURCE_THEME = PROJECT_ROOT / "code-oss/extensions/theme-defaults/themes/dark_plus.json"
FALLBACK = {
    "editor.background": "#1e1e1e",
    "editor.foreground": "#d4d4d4",
    "editor.selectionBackground": "#264f78",
    "editorLineNumber.foreground": "#858585",
    "sideBar.background": "#252526",
    "statusBar.background": "#007acc",
    "statusBar.foreground": "#ffffff",
    "tab.inactiveBackground": "#2d2d2d",
    "tab.activeBackground": "#1e1e1e",
}
_JSONC = re.compile(r'("(?:\\.|[^"\\])*")|(/\*.*?\*/|//[^\n]*)', re.S)
_TRAILING_COMMA = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])')


def load_theme(path: Path, seen: frozenset[Path] = frozenset()) -> dict[str, str]:
    """Load VS Code's palette (including parent theme links), not its runtime."""
    path = path.resolve()
    if path in seen:
        raise ValueError("Theme include cycle")
    raw = path.read_text(encoding="utf-8-sig")
    content = _JSONC.sub(lambda m: m[1] if m[1] else " ", raw)
    data = json.loads(_TRAILING_COMMA.sub(lambda m: m[1] or "", content))
    if not isinstance(data, dict):
        raise ValueError("Expected a theme object")
    include = data.get("include")
    palette = load_theme(path.parent / include, seen | {path}) if isinstance(include, str) else {}
    for key, value in data.get("colors", {}).items():
        if isinstance(value, str) and re.fullmatch(r"#[\da-fA-F]{6}(?:[\da-fA-F]{2})?", value):
            palette[key] = value[:7]  # Tk does not accept alpha.
    return palette


def choose_theme() -> tuple[dict[str, str], bool]:
    try:
        return {**FALLBACK, **load_theme(SOURCE_THEME)}, True
    except (OSError, ValueError, TypeError, AttributeError):
        return FALLBACK.copy(), False
