"""Bounded, stateless Responses function loop wired to the desktop workspace/PC broker."""
from __future__ import annotations

import json
import re
from time import monotonic

try:
    from .siwc_oidc import SignInError
except ImportError:
    from siwc_oidc import SignInError


DOCUMENTED_FUNCTION_MODELS = frozenset(("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol"))
NAMESPACE = "workspace"
MAX_REQUESTS = 40
MAX_FILE_BYTES = 256 * 1024
MAX_RESULT_BYTES = 64 * 1024
MAX_TOTAL_RESULT_BYTES = 512 * 1024
MAX_COMMAND_CHARS = 16 * 1024
MAX_SECONDS = 600
_MAX_INVALID_ARG_ROUNDS = 2
_MAX_RECOVERABLE_ARG_BYTES = 8192
_RECOVERABLE_ARG_HINTS = {
    "list": "Pass path as a workspace-relative string, or an empty string for the opened root.",
    "read": "Pass path as a workspace-relative file path string.",
    "read_range": "Pass both path and the decimal offset string returned by the previous read.",
    "update_checklist": "Send your own task-specific entries as 1 to 8 objects with content, status, and evidence. Completed entries need observed evidence.",
    "spawn_subagent": "Pass role, task, provider, model, and effort as strings. Empty optional selections inherit the documented defaults.",
}

_ACTIONS = {
    "list": ("List files and folders. Empty path means the workspace root.", ("path",)),
    "read": ("Read the first page of a text file. If next_offset is present, use read_range to continue only as needed. A sha256 is supplied when the existing edit limits allow it.", ("path",)),
    "read_range": ("Read the next page of an authorized text file at the byte offset returned by read/read_range. If finishing a review, reply with the evidence gathered rather than repeatedly listing folders.", ("path", "offset")),
    "create": ("Create a new text file (and missing parent folders).", ("path", "text")),
    "update": ("Replace the full text of an existing file. Pass sha256 from read (or empty string in Full Access).", ("path", "text", "expected_hash")),
    "delete": ("Delete an existing file.", ("path",)),
    "run_command": ("Run a terminal command (PowerShell on Windows). Pass cwd (empty string for workspace root).", ("command", "cwd")),
    "read_terminal": ("Read the output logs of open Obscure terminal and run tabs.", ()),
    "read_problems": ("Read current syntax, semantic, and runtime errors shown in the Problems tab.", ()),
    "update_checklist": ("Publish your own checklist only when it helps the current task. Choose task-specific steps and order; never reuse a generic template. Update based on real progress. Each completed item requires an observed result.", ("entries",)),
    "spawn_subagent": ("Delegate a text-only independent task. Choose listed model and effort for this child. Empty provider means the current provider; auto effort selects the lowest supported effort. No filesystem, shell or browser access.", ("role", "task", "provider", "model", "effort")),
    "browser": ("Automate and inspect a headless Chromium browser ('open', 'read', 'click', 'type', 'eval', 'screenshot', 'close').", ("action", "url", "selector", "value")),
    "windows_version": ("Read the local Windows version only.", ()),
}
_FIELD_DESCRIPTION = {
    "path": "Workspace-relative path with '/' separators, or full local path in Full Access.",
    "text": "Full plain UTF-8 file content.",
    "offset": "Decimal byte offset given as next_offset by the previous page." ,
    "expected_hash": "SHA-256 hex string from read, or empty string in Full Access.",
    "command": "Command line to execute in the shell.",
    "cwd": "Working directory path (empty string for workspace root).",
    "entries": "Array of 1 to 8 model-authored, task-specific checklist items. Keep evidence empty for incomplete items; for completed items give a concrete observed result.",
    "role": "Short role label for the subagent, e.g. 'Researcher' or 'Verifier'.",
    "provider": "Exact connected provider id, or empty for the parent provider. Changing destination needs permission.",
    "model": "Exact model id from the provider catalog, or empty to keep the parent's model.",
    "effort": "Exact supported effort, 'auto' for none, minimal or low if supported, or empty for the model default.",
    "task": "Clear task prompt describing what the subagent must inspect or verify and return.",
    "action": "Browser action: open, read, click, type, eval, screenshot, or close.",
    "url": "Full http:// or https:// URL for 'open', otherwise empty string.",
    "selector": "CSS selector or 'text=...' label for 'click' or 'type', otherwise empty string.",
    "value": "Text for 'type', JS expression for 'eval', optional PNG path for 'screenshot', otherwise empty string.",
}


def _field_schema(key):
    if key == "entries":
        return {"type":"array","description":_FIELD_DESCRIPTION[key],
                "items":{"type":"object","additionalProperties":False,
                         "required":["content","status","evidence"],
                         "properties":{
                             "content":{"type":"string","description":"Short independent checklist step."},
                             "status":{"type":"string","enum":["pending","in_progress","completed"]},
                             "evidence":{"type":"string","description":"Observed result for completed steps, otherwise empty."},
                         }}}
    return {"type":"string","description":_FIELD_DESCRIPTION[key]}


def workspace_tools():
    return [{"type": "namespace", "name": NAMESPACE, "description": "Editor workspace and terminal tools.",
             "tools": [
                 {"type": "function", "name": action, "description": description, "strict": True,
                  "parameters": {"type": "object", "additionalProperties": False, "required": list(fields),
                                 "properties": {key: _field_schema(key) for key in fields}}}
                 for action, (description, fields) in _ACTIONS.items()
             ]}]


def flat_function_tools():
    """OpenAI Chat Completions / standard function declarations (without namespace wrapper)."""
    return [
        {
            "type": "function",
            "function": {
                "name": f"{NAMESPACE}__{action}",
                "description": description,
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": list(fields),
                    "properties": {key: _field_schema(key) for key in fields},
                },
            },
        }
        for action, (description, fields) in _ACTIONS.items()
    ]


def _unique(values):
    result = {}
    for k, v in values:
        if k in result:
            raise ValueError("duplicate JSON field")
        result[k] = v
    return result


def _validate_path_arg(value, *, allow_empty: bool, allow_pc: bool) -> None:
    if len(value) > 1024 or any(ord(c) < 32 for c in value) or "\x00" in value:
        raise ValueError()
    if not value:
        if allow_empty:
            return
        raise ValueError()
    if not allow_pc:
        if "\\" in value or ":" in value or any(part in ("", ".", "..") for part in value.split("/")):
            raise ValueError()


def validate_tool_args(action: str, args: dict, *, allow_pc: bool = False) -> dict:
    valid_fields = isinstance(args, dict) and (set(args)==set(_ACTIONS[action][1]) or
                   (action=="spawn_subagent" and set(args)=={"role","task"}))
    if not valid_fields or any(not isinstance(value,str) for key,value in args.items() if key!="entries"):
        raise ValueError()
    if "path" in args:
        _validate_path_arg(args["path"], allow_empty=(action == "list"), allow_pc=allow_pc)
    if "offset" in args and not re.fullmatch(r"(?:0|[1-9][0-9]{0,14})", args["offset"]):
        raise ValueError()
    if "cwd" in args:
        _validate_path_arg(args["cwd"], allow_empty=True, allow_pc=allow_pc)
    if "text" in args and ("\x00" in args["text"] or len(args["text"].encode("utf-8")) > MAX_FILE_BYTES):
        raise ValueError()
    if "command" in args:
        cmd = args["command"]
        if not cmd.strip() or "\x00" in cmd or len(cmd) > MAX_COMMAND_CHARS:
            raise ValueError()
    if "expected_hash" in args:
        digest = args["expected_hash"]
        if digest == "" and allow_pc:
            pass
        elif not re.fullmatch(r"[A-Fa-f0-9]{64}", digest):
            raise ValueError()
    if "role" in args:
        role = args["role"]
        if not role.strip() or len(role) > 100 or not role.isprintable() or "\x00" in role:
            raise ValueError()
    if "task" in args:
        task = args["task"]
        if not task.strip() or len(task) > 4000 or "\x00" in task:
            raise ValueError()
    if action == "update_checklist":
        parse_checklist(args["entries"])
    if action == "spawn_subagent":
        for key, bound in (("provider",96),("model",200),("effort",32)):
            value=args.get(key,"")
            if len(value)>bound or value.strip()!=value or (value and not value.isprintable()):
                raise ValueError()
    if action == "browser":
        op = args["action"].strip().lower()
        if op not in ("open", "read", "click", "type", "eval", "screenshot", "close"):
            raise ValueError()
        args = {**args, "action": op}
        url = args["url"].strip()
        selector = args["selector"].strip()
        value = args["value"]
        if len(url) > 2048 or any(ord(c) < 32 for c in url):
            raise ValueError()
        if len(selector) > 500 or any(ord(c) < 32 for c in selector):
            raise ValueError()
        if len(value) > MAX_COMMAND_CHARS or "\x00" in value:
            raise ValueError()
        if op == "open" and not url:
            raise ValueError()
        if op in ("click", "type") and not selector:
            raise ValueError()
        if op == "eval" and not value.strip():
            raise ValueError()
        if op == "screenshot" and value.strip():
            _validate_path_arg(value.strip(), allow_empty=False, allow_pc=allow_pc)
    return args


def parse_checklist(raw):
    if isinstance(raw,str):
        # Keep old recorded calls and older clients compatible.
        if len(raw)>4800:
            raise ValueError("Checklist inválido.")
        try:
            data=json.loads(raw,object_pairs_hook=_unique)
        except RecursionError:
            raise ValueError("Checklist inválido.") from None
    elif isinstance(raw,list):
        data=raw
    else:
        raise ValueError("Checklist inválido.")
    if not isinstance(data,list) or not 1<=len(data)<=8:
        raise ValueError("Checklist precisa de uma a oito etapas.")
    seen=set()
    for row in data:
        if not isinstance(row,dict) or set(row)!={"content","status","evidence"}:
            raise ValueError("Etapa inválida.")
        content,status,evidence=(row[k] for k in ("content","status","evidence"))
        if (not isinstance(content,str) or not content.strip() or len(content)>240
            or not isinstance(evidence,str) or len(evidence)>220
            or status not in ("pending","in_progress","completed")
            or (status=="completed" and not evidence.strip()) or content in seen):
            raise ValueError("Etapa concluída precisa de um resultado verificável.")
        seen.add(content)
    if not isinstance(raw,str) and len(json.dumps(data,ensure_ascii=False,separators=(",",":")))>4800:
        raise ValueError("Checklist inválido.")
    return data


def _checked_call(item, *, allow_pc: bool = False, recover_arguments: bool = False):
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
            or not isinstance(encoded, str) or len(encoded) > 512 * 1024):
        raise SignInError("workspace_tool_invalid")
    try:
        encoded_size = len(encoded.encode("utf-8"))
    except UnicodeError:
        raise SignInError("workspace_tool_invalid") from None
    if encoded_size > 512 * 1024:
        raise SignInError("workspace_tool_invalid")
    try:
        args = validate_tool_args(action, json.loads(encoded, object_pairs_hook=_unique), allow_pc=allow_pc)
    except (ValueError, UnicodeError, RecursionError):
        if recover_arguments and action in _RECOVERABLE_ARG_HINTS and encoded_size<=_MAX_RECOVERABLE_ARG_BYTES:
            # Only the arguments are malformed; validated protocol framing and
            # call ID can receive a normal (non-executing) function result.
            return action, call_id, None
        raise SignInError("workspace_tool_invalid") from None
    return action, call_id, args


def _invalid_batch_result(action, invalid, retry):
    if invalid:
        return {"status":"invalid_arguments","ok":False,"code":"workspace_tool_invalid_arguments",
                "retry":retry,"message":_RECOVERABLE_ARG_HINTS[action] +
                (" No tool in this batch ran. Retry once with valid arguments, or answer directly."
                 if retry else " No tool in this batch ran. Answer directly without more tools.")}
    return {"status":"blocked","ok":False,"code":"workspace_tool_batch_blocked","retry":retry,
            "message":"Not executed because another call in the same batch had invalid arguments."}


def sanitize_tool_result(action: str, result: dict) -> dict:
    if type(result) is not dict:
        raise SignInError("workspace_tool_invalid")
    if action in ("create", "update", "delete"):
        # Review ids, snapshots, and undo handles belong to the trusted UI.
        raw_status = result.get("status")
        detail = result.get("result")
        if raw_status == "complete" and isinstance(detail, dict):
            return {"status": "unchanged" if detail.get("changed") is False else "applied", "ok": True,
                    **({"path": detail["path"]} if isinstance(detail.get("path"), str) else {})}
        msg = result.get("message")
        return {"status": "blocked", "ok": False, **({"message": msg} if isinstance(msg, str) and msg else {})}
    if action in ("run_command", "browser"):
        raw_status = result.get("status")
        detail = result.get("result")
        if raw_status == "complete" and isinstance(detail, dict):
            return {"status": "complete", "ok": True, "result": detail}
        msg = result.get("message")
        return {"status": "blocked", "ok": False, **({"message": msg} if isinstance(msg, str) and msg else {})}
    return result


def stream_workspace(initial, request_round, cancel, handler, *, guard=None, allow_pc: bool = False, max_requests: int = MAX_REQUESTS):
    if not callable(handler):
        raise SignInError("workspace_tools_unavailable")
    rounds = max(1, int(max_requests))
    deadline = monotonic() + (MAX_SECONDS * 2 if rounds > MAX_REQUESTS else MAX_SECONDS)
    history = list(initial)
    seen = set()
    total = 0
    summarize = False
    invalid_arg_rounds = 0

    def check():
        if cancel.is_set():
            raise SignInError("cancelled")
        if monotonic() > deadline:
            raise SignInError("workspace_tool_limit")

    for index in range(rounds):
        check()
        if guard is not None:
            guard()
        # Reserve the last round for a final response after the last tool result.
        output = request_round(history, index < rounds - 1 and not summarize, check)
        check()
        if (not isinstance(output, list) or len(output) > 48 or any(
                not isinstance(item, dict) or item.get("type") not in ("message", "reasoning", "function_call")
                for item in output)):
            raise SignInError("workspace_tool_invalid")
        calls = [item for item in output if item["type"] == "function_call"]
        if not calls:
            return
        if index == rounds - 1 or summarize:
            raise SignInError("workspace_tool_limit")
        # Prevent any earlier or later peer call from executing in a mixed
        # malformed batch, including a well-formed write or subprocess action.
        prepared = []
        for call in calls:
            action, call_id, args = _checked_call(call, allow_pc=allow_pc,recover_arguments=True)
            if call_id in seen:
                raise SignInError("workspace_tool_invalid")
            seen.add(call_id)
            prepared.append((action,call_id,args))
        invalid_batch = any(args is None for _action,_id,args in prepared)
        retry = False
        if invalid_batch:
            invalid_arg_rounds += 1
            retry = invalid_arg_rounds<_MAX_INVALID_ARG_ROUNDS and index<rounds-2
            if not retry:
                summarize = True
        outputs = []
        for action, call_id, args in prepared:
            if guard is not None:
                guard()
            check()
            if invalid_batch:
                clean = _invalid_batch_result(action,args is None,retry)
            else:
                raw_result = handler(action, args)
                check()
                clean = sanitize_tool_result(action, raw_result)
            try:
                encoded = json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                size = len(encoded.encode("utf-8"))
            except (ValueError, UnicodeError, TypeError, RecursionError):
                raise SignInError("workspace_tool_invalid") from None
            if size > MAX_RESULT_BYTES:
                encoded = json.dumps({"status":"limited","message":"This tool result is too large to return in one piece. For files, use read and read_range. Otherwise narrow the query."})
                size = len(encoded.encode("utf-8"))
            if total + size > MAX_TOTAL_RESULT_BYTES - 2048:
                summarize = True
                encoded = json.dumps({"status":"limited","message":"The tool context for this turn is full. Answer the user directly now using what was read, and identify any remaining work."})
                size = len(encoded.encode("utf-8"))
            total += size
            outputs.append({"type": "function_call_output", "call_id": call_id, "output": encoded})
        # A stateless Responses round needs all completed output items, including
        # the provider's opaque reasoning item, followed by the exact call outputs.
        history = [*history, *output, *outputs]
    raise SignInError("workspace_tool_limit")
