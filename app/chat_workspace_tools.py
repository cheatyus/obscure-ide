"""Bounded, stateless Responses function loop; no file or shell authority."""
from __future__ import annotations

import json
import re
from time import monotonic

try:
    from .siwc_oidc import SignInError
except ImportError:
    from siwc_oidc import SignInError


# Official Responses function-calling model cards. Exact ids only, and the
# selected account's live SIWC catalog must also list the id.
DOCUMENTED_FUNCTION_MODELS = frozenset(("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol"))
NAMESPACE = "workspace"
MAX_REQUESTS = 6
MAX_FILE_BYTES = 24 * 1024
MAX_RESULT_BYTES = 28 * 1024
MAX_TOTAL_RESULT_BYTES = 64 * 1024
MAX_SECONDS = 85

_ACTIONS = {
    "list": ("List a small page in the user's authorized workspace. Empty path means the root.", ("path",)),
    "read": ("Read a small authorized text file. The result includes a hash for a later proposal.", ("path",)),
    "create": ("Propose a new text file for user review. This does not write it.", ("path", "text")),
    "update": ("Propose the full replacement text for a reviewed file. Use the hash returned by read. This does not write it.", ("path", "text", "expected_hash")),
    "windows_version": ("Read the local Windows version only. This does not run a terminal or shell.", ()),
}
_FIELD_DESCRIPTION = {
    "path": "Workspace-relative path, with '/' separators.",
    "text": "Full plain UTF-8 file content.",
    "expected_hash": "SHA-256 hex string from read.",
}


def workspace_tools():
    return [{"type": "namespace", "name": NAMESPACE, "description": "Scoped editor workspace tools.",
             "tools": [
                 {"type": "function", "name": action, "description": description, "strict": True,
                  "parameters": {"type": "object", "additionalProperties": False, "required": list(fields),
                                 "properties": {key: {"type": "string", "description": _FIELD_DESCRIPTION[key]}
                                                for key in fields}}}
                 for action, (description, fields) in _ACTIONS.items()
             ]}]


def _unique(values):
    result = {}
    for k, v in values:
        if k in result:
            raise ValueError("duplicate JSON field")
        result[k] = v
    return result


def _checked_call(item):
    action = item.get("name")
    caller = item.get("caller")
    if (not isinstance(action, str) or action not in _ACTIONS
            or item.get("namespace", NAMESPACE) != NAMESPACE
            or item.get("status") not in (None, "completed")
            or item.get("async") not in (None, False)
            or caller not in (None, {"type": "direct"})):
        raise SignInError("workspace_tool_invalid")
    call_id, encoded = item.get("call_id"), item.get("arguments")
    if (not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", call_id)
            or not isinstance(encoded, str) or len(encoded) > 64 * 1024):
        raise SignInError("workspace_tool_invalid")
    try:
        args = json.loads(encoded, object_pairs_hook=_unique)
        if (not isinstance(args, dict) or set(args) != set(_ACTIONS[action][1])
                or any(not isinstance(v, str) for v in args.values())):
            raise ValueError()
        if "path" in args:
            path = args["path"]
            if (len(path) > 512 or any(ord(c) < 32 for c in path) or "\\" in path or ":" in path
                    or (not path and action != "list")
                    or (path and any(part in ("", ".", "..") for part in path.split("/")))):
                raise ValueError()
        if "text" in args and ("\x00" in args["text"] or len(args["text"].encode("utf-8")) > MAX_FILE_BYTES):
            raise ValueError()
        if "expected_hash" in args and not re.fullmatch(r"[A-Fa-f0-9]{64}", args["expected_hash"]):
            raise ValueError()
    except (ValueError, UnicodeError, RecursionError):
        raise SignInError("workspace_tool_invalid") from None
    return action, call_id, args


def stream_workspace(initial, request_round, cancel, handler, *, guard=None):
    if not callable(handler):
        raise SignInError("workspace_tools_unavailable")
    deadline = monotonic() + MAX_SECONDS
    history = list(initial)
    seen = set()
    total = 0

    def check():
        if cancel.is_set():
            raise SignInError("cancelled")
        if monotonic() > deadline:
            raise SignInError("workspace_tool_limit")

    for index in range(MAX_REQUESTS):
        check()
        if guard is not None:
            guard()
        # Reserve the last round for a final response after the last tool result.
        output = request_round(history, index < MAX_REQUESTS - 1, check)
        check()
        if (not isinstance(output, list) or len(output) > 24 or any(
                not isinstance(item, dict) or item.get("type") not in ("message", "reasoning", "function_call")
                for item in output)):
            raise SignInError("workspace_tool_invalid")
        calls = [item for item in output if item["type"] == "function_call"]
        if not calls:
            return
        if len(calls) != 1 or index == MAX_REQUESTS - 1:
            raise SignInError("workspace_tool_limit")
        action, call_id, args = _checked_call(calls[0])
        if call_id in seen:
            raise SignInError("workspace_tool_invalid")
        seen.add(call_id)
        if guard is not None:
            guard()
        check()
        result = handler(action, args)
        check()
        if type(result) is not dict:
            raise SignInError("workspace_tool_invalid")
        if action in ("create", "update"):
            # Review ids, snapshots, and undo handles belong to the trusted UI.
            raw_status = result.get("status")
            detail = result.get("result")
            if raw_status == "complete" and isinstance(detail, dict):
                result = {"status": "unchanged" if detail.get("changed") is False else "applied", "ok": True}
            else:
                result = {"status": "blocked", "ok": False}
        try:
            encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            size = len(encoded.encode("utf-8"))
        except (ValueError, UnicodeError, TypeError, RecursionError):
            raise SignInError("workspace_tool_invalid") from None
        if size > MAX_RESULT_BYTES or total + size > MAX_TOTAL_RESULT_BYTES:
            raise SignInError("workspace_tool_limit")
        total += size
        # A stateless Responses round needs all completed output items, including
        # the provider's opaque reasoning item, followed by the exact call id.
        history = [*history, *output, {"type": "function_call_output", "call_id": call_id, "output": encoded}]
    raise SignInError("workspace_tool_limit")
