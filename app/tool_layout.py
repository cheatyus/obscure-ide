"""Persist the placement of built-in views, never editor contents or sessions."""
from __future__ import annotations

from math import floor, isfinite
import re

_DEFAULT = {
    "primary": ("tools-primary", ("explorer", "extensions")),
    "secondary": ("tools-secondary", ("outline", "timeline")),
    "panel": ("tools-main", ("problems", "output", "debug", "terminal", "ports")),
}
_ALLOWED = {view for _, views in _DEFAULT.values() for view in views}
_ID = re.compile(r"[a-z0-9-]{1,40}")
_MAX_DEPTH = 8


def _group(group_id, views):
    return {"kind": "group", "id": group_id, "views": list(views)}


def default_tool_layout():
    return {"version": 1, "regions": {region: _group(group_id, views)
                                     for region, (group_id, views) in _DEFAULT.items()}}


def _ratio(value):
    if type(value) not in (int, float) or (type(value) is float and not isfinite(value)):
        return .5
    constrained = max(.15, min(.85, value))
    return floor(constrained * 10_000 + .5) / 10_000


def clean_tool_layout(raw):
    if (not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1
            or not isinstance(raw.get("regions"), dict)):
        return default_tool_layout()
    used, seen = set(), set()

    def take_id(candidate):
        if not isinstance(candidate, str) or not _ID.fullmatch(candidate) or candidate in used:
            i = 1
            while f"dock-{i}" in used:
                i += 1
            candidate = f"dock-{i}"
        used.add(candidate)
        return candidate

    def visit(node, depth=0):
        if not isinstance(node, dict) or depth > _MAX_DEPTH:
            return None
        kind = node.get("kind")
        if kind == "group" and isinstance(node.get("views"), list):
            views = []
            for view in node["views"][:len(_ALLOWED)]:
                if isinstance(view, str) and view in _ALLOWED and view not in seen:
                    seen.add(view)
                    views.append(view)
            return _group(take_id(node.get("id")), views) if views else None
        axis = node.get("axis")
        if kind != "split" or axis not in ("rows", "columns"):
            return None
        first, second = visit(node.get("first"), depth + 1), visit(node.get("second"), depth + 1)
        if first is None or second is None:
            return first or second
        return {"kind": "split", "id": take_id(node.get("id")), "axis": axis,
                "ratio": _ratio(node.get("ratio")), "first": first, "second": second}

    regions = {region: visit(raw["regions"].get(region)) for region in _DEFAULT}
    for region, (group_id, views) in _DEFAULT.items():
        missing = [view for view in views if view not in seen]
        if not missing:
            continue
        existing = regions[region]
        if existing is None:
            regions[region] = _group(take_id(group_id), missing)
        else:
            while existing["kind"] == "split":
                existing = existing["first"]
            existing["views"].extend(missing)
    return {"version": 1, "regions": regions}
