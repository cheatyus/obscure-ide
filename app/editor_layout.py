"""Validate geometry-only editor-group preferences at the native boundary."""
from __future__ import annotations

from math import isfinite
import re

from host_locale import LocalizedValueError


MAX_GROUPS = 16
RATIO_FLOOR = 1e-8
_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_RESERVED = {"constructor", "prototype", "hasOwnProperty", "isPrototypeOf",
             "propertyIsEnumerable", "toString", "valueOf", "toLocaleString"}


def _valid_id(value):
    return isinstance(value, str) and _ID_PATTERN.fullmatch(value) is not None and value not in _RESERVED


def _invalid():
    return LocalizedValueError("Valor inválido para {key}.", key="editorLayout")


def _sizes(value, count):
    equal = [1 / count] * count
    if not isinstance(value, list) or len(value) != count:
        return equal
    numbers = []
    for size in value:
        if type(size) not in (int, float):
            return equal
        try:
            number = float(size)
        except OverflowError:
            return equal
        if not isfinite(number) or number <= 0:
            return equal
        numbers.append(number)
    largest = max(numbers)
    scaled = [max(RATIO_FLOOR, n / largest) for n in numbers]
    total = sum(scaled)
    return [n / total for n in scaled]


def clean_editor_layout(value):
    """Copy fixed fields only. No file/session identifiers, tabs, or arbitrary metadata."""
    if value is None:
        return None
    if not isinstance(value, dict) or type(value.get("version")) is not int or value["version"] != 1:
        raise _invalid()
    ids, seen = set(), set()
    groups = []

    def parse(node, depth):
        if (not isinstance(node, dict) or depth >= MAX_GROUPS or len(seen) >= 2 * MAX_GROUPS - 1
                or id(node) in seen or not _valid_id(node.get("id")) or node["id"] in ids):
            raise _invalid()
        node_id = node["id"]
        seen.add(id(node))
        ids.add(node_id)
        kind = node.get("kind")
        if kind == "group":
            groups.append(node_id)
            if len(groups) > MAX_GROUPS:
                raise _invalid()
            return {"kind": "group", "id": node_id}
        axis, children = node.get("axis"), node.get("children")
        if (kind != "split" or axis not in ("columns", "rows")
                or not isinstance(children, list) or not 1 <= len(children) <= MAX_GROUPS):
            raise _invalid()
        normalized = [parse(child, depth + 1) for child in children]
        if len(normalized) == 1:
            return normalized[0]
        return {"kind": "split", "id": node_id, "axis": axis,
                "children": normalized, "sizes": _sizes(node.get("sizes"), len(normalized))}

    root = parse(value.get("root"), 0)
    focus = value.get("focus")
    return {"version": 1, "root": root, "focus": focus if _valid_id(focus) and focus in groups else groups[0]}
