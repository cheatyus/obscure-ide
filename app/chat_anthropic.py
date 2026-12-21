"""Native, opt-in text chat over Anthropic's public Messages and Models APIs."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from http.client import HTTPException
import json
import os
import re
from threading import Event
from time import monotonic
from typing import Protocol
from urllib.parse import urlencode

from chat_http import ChatTransportCancelled, open_chat_response


_HOST = "api.anthropic.com"
_API_VERSION = "2026-10-21"
_KEY_ENV = "ANTHROPIC_API_KEY"
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")

_MAX_MESSAGES = 128
_MAX_HISTORY_BYTES = 128 * 1024
_MAX_REQUEST_BYTES = 256 * 1024
_MAX_OUTPUT_TOKENS = 4096
_MAX_OUTPUT_CHARS = 128 * 1024
_MAX_STREAM_BYTES = 2 * 1024 * 1024
_MAX_EVENT_BYTES = 128 * 1024
_MAX_MODEL_PAGE_BYTES = 2 * 1024 * 1024
_MODEL_PAGE_SIZE = 100
_MAX_MODEL_PAGES = 5
_MODEL_TIMEOUT = 30.0
_STREAM_TIMEOUT = 120.0
_SOCKET_TIMEOUT = 20.0

_DETAILS = {
    "not_configured": "Set a Claude Developer API key in ANTHROPIC_API_KEY before opening Obscure.",
    "model_required": "Refresh the Claude model list and select a model before sending.",
    "invalid_request": "Claude requires a nonempty, bounded text conversation ending with a user message.",
    "authentication": "Claude rejected the Developer API key or its permissions.",
    "billing": "Claude API billing needs attention in the Claude Console.",
    "model_unavailable": "Claude did not find this model. Refresh the model list and select another model.",
    "rate_limited": "Claude API usage is temporarily rate-limited. Try again later.",
    "overloaded": "Claude is temporarily overloaded. Try again later.",
    "timeout": "The Claude request timed out.",
    "network": "Obscure could not connect to the Claude API.",
    "service_error": "The Claude API could not complete this request.",
    "invalid_response": "The Claude API returned an unexpected response.",
    "interrupted": "The Claude response ended before it was complete.",
    "response_too_large": "The Claude response exceeded Obscure's size limit.",
    "empty_response": "Claude completed the request without returning text.",
    "cancelled": "The Claude request was cancelled.",
}

_STATUS_CODES = {
    401: "authentication", 402: "billing", 403: "authentication",
    404: "model_unavailable", 408: "timeout", 429: "rate_limited",
    504: "timeout", 529: "overloaded",
}
_EVENT_ERRORS = {
    "authentication_error": "authentication", "permission_error": "authentication",
    "billing_error": "billing", "not_found_error": "model_unavailable",
    "rate_limit_error": "rate_limited", "overloaded_error": "overloaded",
    "timeout_error": "timeout",
}
_TEXT_EVENTS = {"content_block_start", "content_block_delta", "message_stop", "error"}
_TOOL_EVENTS = _TEXT_EVENTS | {"content_block_stop", "message_delta"}


class AnthropicChatError(RuntimeError):
    """A stable provider error with a message safe to expose in the desktop UI."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(_DETAILS[code])


class _Response(Protocol):
    status: int

    def read(self, amount: int) -> bytes: ...
    def readline(self, limit: int) -> bytes: ...
    def getheader(self, name: str, default: str = "") -> str: ...


_Transport = Callable[
    [str, str, dict[str, str], bytes | None, Event, float],
    AbstractContextManager[_Response],
]


def _check(cancel: Event, deadline: float | None = None) -> None:
    if cancel.is_set():
        raise AnthropicChatError("cancelled")
    if deadline is not None and monotonic() >= deadline:
        raise AnthropicChatError("timeout")


def _https(method, path, headers, body, cancel, deadline):
    return open_chat_response(_HOST, method, path, headers, body, cancel, deadline,
                              io_timeout=_SOCKET_TIMEOUT)


def _model_id(value: object) -> bool:
    return isinstance(value, str) and _MODEL_ID.fullmatch(value) is not None


def _request_messages(history: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
    if not isinstance(history, (tuple, list)) or not 1 <= len(history) <= _MAX_MESSAGES:
        raise AnthropicChatError("invalid_request")
    result: list[dict[str, str]] = []
    total = 0
    for item in history:
        if not isinstance(item, Mapping):
            raise AnthropicChatError("invalid_request")
        role, text = item.get("role"), item.get("text")
        if role not in ("user", "assistant") or not isinstance(text, str) or len(text) > _MAX_HISTORY_BYTES:
            raise AnthropicChatError("invalid_request")
        if not text.strip():
            raise AnthropicChatError("invalid_request")
        try:
            total += len(text.encode("utf-8"))
        except UnicodeError:
            raise AnthropicChatError("invalid_request") from None
        if total > _MAX_HISTORY_BYTES:
            raise AnthropicChatError("invalid_request")
        result.append({"role": role, "content": text})
    if result[0]["role"] != "user" or result[-1]["role"] != "user":
        raise AnthropicChatError("invalid_request")
    return result


def _json_object(raw: bytes) -> dict:
    try:
        decoded = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise AnthropicChatError("invalid_response") from None
    if not isinstance(decoded, dict):
        raise AnthropicChatError("invalid_response")
    return decoded


def _events(response: _Response, cancel: Event, deadline: float, allowed: set[str] | None = None) -> Iterator[tuple[str, dict]]:
    valid_events = allowed or _TEXT_EVENTS
    event, parts, event_bytes, stream_bytes = "", [], 0, 0
    while True:
        _check(cancel, deadline)
        line = response.readline(_MAX_EVENT_BYTES + 1)
        _check(cancel, deadline)
        if not line:
            raise AnthropicChatError("interrupted")
        stream_bytes += len(line)
        event_bytes += len(line)
        if stream_bytes > _MAX_STREAM_BYTES or event_bytes > _MAX_EVENT_BYTES:
            raise AnthropicChatError("response_too_large")
        line = line.rstrip(b"\r\n")
        if not line:
            if parts and (not event or event in valid_events):
                payload = _json_object(b"\n".join(parts))
                kind = payload.get("type")
                if not isinstance(kind, str) or (event and event != kind):
                    raise AnthropicChatError("invalid_response")
                if kind in valid_events:
                    yield kind, payload
            event, parts, event_bytes = "", [], 0
        elif line.startswith(b"event:"):
            event = line[6:].strip().decode("ascii", errors="replace")
        elif line.startswith(b"data:"):
            field = line[5:]
            parts.append(field[1:] if field.startswith(b" ") else field)


class AnthropicAdapter:
    """Exposes only environment presence, model listing, and explicitly requested text."""

    def __init__(
        self,
        *,
        transport: _Transport = _https,
        getenv: Callable[[str], str | None] = os.getenv,
    ) -> None:
        self._transport = transport
        self._getenv = getenv

    def _key(self) -> str:
        # This adapter only uses a Developer API key. Never inspect Claude Code
        # credentials, start a login CLI, or accept a credential via the bridge.
        key = (self._getenv(_KEY_ENV) or "").strip()
        if not re.fullmatch(r"[!-~]{1,2048}", key) or key.lower().startswith("sk-ant-oat"):
            raise AnthropicChatError("not_configured")
        return key

    def probe(self) -> dict[str, bool | str]:
        """No network, even when a valid-looking environment value exists."""
        try:
            self._key()
        except AnthropicChatError as error:
            return {"available": False, "detail": str(error)}
        return {"available": True, "detail": "Claude Developer API key is configured."}

    @contextmanager
    def _request(
        self,
        method: str,
        path: str,
        key: str,
        cancel: Event,
        deadline: float,
        *,
        body: bytes | None = None,
        accept: str = "application/json",
    ) -> Iterator[_Response]:
        _check(cancel, deadline)
        headers = {
            "x-api-key": key,
            "anthropic-version": _API_VERSION,
            "accept": accept,
            "accept-encoding": "identity",
            "connection": "close",
            "user-agent": "Obscure-IDE",
        }
        if body is not None:
            headers["content-type"] = "application/json"
        try:
            with self._transport(method, path, headers, body, cancel, deadline) as response:
                _check(cancel, deadline)
                if response.status != 200:
                    # Never forward provider error bodies, retry charges, or follow redirects.
                    raise AnthropicChatError(_STATUS_CODES.get(response.status, "service_error"))
                if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() != accept:
                    raise AnthropicChatError("invalid_response")
                yield response
        except ChatTransportCancelled:
            raise AnthropicChatError("cancelled") from None
        except TimeoutError:
            _check(cancel)
            raise AnthropicChatError("timeout") from None
        except (OSError, HTTPException, ValueError):
            _check(cancel, deadline)
            raise AnthropicChatError("network") from None

    def models(self, cancel: Event) -> list[dict[str, str]]:
        _check(cancel)
        key, deadline = self._key(), monotonic() + _MODEL_TIMEOUT
        result: list[dict[str, str]] = []
        seen: set[str] = set()
        cursors: set[str] = set()
        query: dict[str, str | int] = {"limit": _MODEL_PAGE_SIZE}
        for _ in range(_MAX_MODEL_PAGES):
            with self._request("GET", f"/v1/models?{urlencode(query)}", key, cancel, deadline) as response:
                raw = response.read(_MAX_MODEL_PAGE_BYTES + 1)
                _check(cancel, deadline)
                if len(raw) > _MAX_MODEL_PAGE_BYTES:
                    raise AnthropicChatError("response_too_large")
                page = _json_object(raw)
            if not isinstance(page.get("data"), list) or type(page.get("has_more")) is not bool:
                raise AnthropicChatError("invalid_response")
            if len(page["data"]) > _MODEL_PAGE_SIZE:
                raise AnthropicChatError("invalid_response")
            for model in page["data"]:
                if not isinstance(model, dict) or not _model_id(model.get("id")):
                    raise AnthropicChatError("invalid_response")
                model_id = model["id"]
                if model_id in seen or key in model_id or model.get("lifecycle") == "retired":
                    continue
                seen.add(model_id)
                label = model.get("display_name")
                label = label.replace(key, "")[:160] if isinstance(label, str) else ""
                label = "".join(char for char in label if char.isprintable()).strip()
                result.append({"id": model_id, "label": label or model_id})
            if not page["has_more"]:
                return result
            cursor = page.get("last_id")
            if not _model_id(cursor) or cursor in cursors or key in cursor:
                raise AnthropicChatError("invalid_response")
            cursors.add(cursor)
            query["after_id"] = cursor
        raise AnthropicChatError("response_too_large")

    def stream(
        self,
        history: Sequence[Mapping[str, str]],
        model: str | None,
        emit: Callable[[str], None],
        cancel: Event,
        *,
        workspace_handler=None,
    ) -> None:
        _check(cancel)
        if not _model_id(model):
            raise AnthropicChatError("model_required")
        key = self._key()
        messages = _request_messages(history)
        if key in model or any(key in item["content"] for item in messages):
            raise AnthropicChatError("invalid_request")
        if workspace_handler is not None:
            return self._stream_workspace(key, model, messages, emit, cancel, workspace_handler)
        body = json.dumps({
            "model": model, "messages": messages, "stream": True, "max_tokens": _MAX_OUTPUT_TOKENS,
        }, ensure_ascii=False).encode("utf-8")
        if len(body) > _MAX_REQUEST_BYTES:
            raise AnthropicChatError("invalid_request")
        deadline = monotonic() + _STREAM_TIMEOUT
        output, pending = 0, ""
        think = getattr(emit, "thinking", None)
        with self._request("POST", "/v1/messages", key, cancel, deadline, body=body,
                           accept="text/event-stream") as response:
            for kind, payload in _events(response, cancel, deadline):
                if kind == "error":
                    error = payload.get("error")
                    tag = error.get("type") if isinstance(error, dict) else None
                    code = _EVENT_ERRORS.get(tag, "service_error") if isinstance(tag, str) else "service_error"
                    raise AnthropicChatError(code)
                if kind == "message_stop":
                    _check(cancel, deadline)
                    if pending:
                        emit(pending)
                    if output == 0:
                        raise AnthropicChatError("empty_response")
                    return
                block = payload.get("content_block" if kind == "content_block_start" else "delta")
                if isinstance(block, dict) and block.get("type") == "thinking_delta" and callable(think):
                    tchunk = block.get("thinking")
                    if isinstance(tchunk, str) and tchunk:
                        think(tchunk.replace(key, "[redacted]"))
                    continue
                block_type = "text" if kind == "content_block_start" else "text_delta"
                if not isinstance(block, dict) or block.get("type") != block_type:
                    continue  # No tools, attachments, or private thinking.
                delta = block.get("text")
                if not isinstance(delta, str):
                    raise AnthropicChatError("invalid_response")
                try:
                    delta.encode("utf-8")
                except UnicodeError:
                    raise AnthropicChatError("invalid_response") from None
                output += len(delta)
                if output > _MAX_OUTPUT_CHARS:
                    raise AnthropicChatError("response_too_large")
                # Only buffer a trailing partial API-key match, never a whole
                # response. Also redact if the key straddles two SSE events.
                ready = (pending + delta).replace(key, "[redacted]")
                minimum = max(0, len(ready) - len(key) + 1)
                start = ready.rfind(key[0], minimum)
                while start >= 0 and not key.startswith(ready[start:]):
                    start = ready.rfind(key[0], minimum, start)
                pending, ready = (ready[start:], ready[:start]) if start >= 0 else ("", ready)
                _check(cancel, deadline)
                if ready:
                    emit(ready)

    def _stream_workspace(self, key: str, model: str, messages: list[dict], emit: Callable[[str], None], cancel: Event, handler) -> None:
        from chat_workspace_tools import MAX_REQUESTS, MAX_SECONDS, NAMESPACE, _ACTIONS, _FIELD_DESCRIPTION, sanitize_tool_result, validate_tool_args
        allow_pc = bool(getattr(handler, "allow_pc", False))
        tools = [
            {
                "name": f"{NAMESPACE}__{action}",
                "description": description,
                "input_schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": list(fields),
                    "properties": {k: {"type": "string", "description": _FIELD_DESCRIPTION[k]} for k in fields},
                },
            }
            for action, (description, fields) in _ACTIONS.items()
        ]
        convo: list[dict] = list(messages)
        deadline = monotonic() + max(_STREAM_TIMEOUT, MAX_SECONDS)
        output_chars = 0
        for round_index in range(MAX_REQUESTS):
            _check(cancel, deadline)
            req_obj = {"model": model, "messages": convo, "stream": True, "max_tokens": _MAX_OUTPUT_TOKENS}
            if round_index < MAX_REQUESTS - 1:
                req_obj["tools"] = tools
            body = json.dumps(req_obj, ensure_ascii=False).encode("utf-8")
            if len(body) > 1024 * 1024:
                raise AnthropicChatError("invalid_request")
            blocks: dict[int, dict] = {}
            stop_reason = None
            pending = ""
            with self._request("POST", "/v1/messages", key, cancel, deadline, body=body,
                               accept="text/event-stream") as response:
                for kind, payload in _events(response, cancel, deadline, _TOOL_EVENTS):
                    if kind == "error":
                        error = payload.get("error")
                        tag = error.get("type") if isinstance(error, dict) else None
                        code = _EVENT_ERRORS.get(tag, "service_error") if isinstance(tag, str) else "service_error"
                        raise AnthropicChatError(code)
                    if kind == "content_block_start":
                        idx = payload.get("index")
                        blk = payload.get("content_block")
                        if isinstance(idx, int) and isinstance(blk, dict):
                            if blk.get("type") == "text":
                                blocks[idx] = {"type": "text", "text": blk.get("text", "")}
                            elif blk.get("type") == "thinking":
                                blocks[idx] = {"type": "thinking", "thinking": blk.get("thinking", "")}
                            elif blk.get("type") == "tool_use":
                                blocks[idx] = {
                                    "type": "tool_use",
                                    "id": blk.get("id", ""),
                                    "name": blk.get("name", ""),
                                    "raw_input": "",
                                    "input": blk.get("input") if isinstance(blk.get("input"), dict) else {},
                                }
                    elif kind == "content_block_delta":
                        idx = payload.get("index")
                        delta_obj = payload.get("delta")
                        if isinstance(idx, int) and isinstance(delta_obj, dict) and idx in blocks:
                            if delta_obj.get("type") == "thinking_delta":
                                tchunk = delta_obj.get("thinking", "")
                                if isinstance(tchunk, str) and tchunk:
                                    think = getattr(emit, "thinking", None)
                                    if callable(think):
                                        think(tchunk.replace(key, "[redacted]"))
                            elif delta_obj.get("type") == "text_delta":
                                txt = delta_obj.get("text", "")
                                if isinstance(txt, str) and txt:
                                    output_chars += len(txt)
                                    if output_chars > _MAX_OUTPUT_CHARS:
                                        raise AnthropicChatError("response_too_large")
                                    blocks[idx]["text"] += txt
                                    ready = (pending + txt).replace(key, "[redacted]")
                                    minimum = max(0, len(ready) - len(key) + 1)
                                    start = ready.rfind(key[0], minimum)
                                    while start >= 0 and not key.startswith(ready[start:]):
                                        start = ready.rfind(key[0], minimum, start)
                                    pending, ready = (ready[start:], ready[:start]) if start >= 0 else ("", ready)
                                    if ready:
                                        emit(ready)
                            elif delta_obj.get("type") == "input_json_delta":
                                part = delta_obj.get("partial_json", "")
                                if isinstance(part, str):
                                    blocks[idx]["raw_input"] += part
                    elif kind == "message_delta":
                        delta_obj = payload.get("delta")
                        if isinstance(delta_obj, dict) and isinstance(delta_obj.get("stop_reason"), str):
                            stop_reason = delta_obj["stop_reason"]
                    elif kind == "message_stop":
                        if pending:
                            emit(pending)
                        break
            assistant_content = []
            tool_uses = []
            for idx in sorted(blocks):
                blk = blocks[idx]
                if blk["type"] == "text" and blk["text"]:
                    assistant_content.append({"type": "text", "text": blk["text"]})
                elif blk["type"] == "tool_use":
                    parsed = blk["input"]
                    if blk["raw_input"]:
                        try:
                            parsed = json.loads(blk["raw_input"])
                        except ValueError:
                            raise AnthropicChatError("invalid_response") from None
                    if not isinstance(parsed, dict):
                        raise AnthropicChatError("invalid_response")
                    item = {"type": "tool_use", "id": blk["id"], "name": blk["name"], "input": parsed}
                    assistant_content.append(item)
                    tool_uses.append(item)
            if not tool_uses or stop_reason != "tool_use":
                if output_chars == 0 and not assistant_content:
                    raise AnthropicChatError("empty_response")
                return
            tool_results = []
            prefix = f"{NAMESPACE}__"
            for call in tool_uses:
                name = call["name"]
                if not isinstance(name, str) or not name.startswith(prefix):
                    raise AnthropicChatError("invalid_response")
                action = name[len(prefix):]
                try:
                    args = validate_tool_args(action, call["input"], allow_pc=allow_pc)
                except ValueError:
                    raise AnthropicChatError("invalid_response") from None
                clean = sanitize_tool_result(action, handler(action, args))
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": call["id"],
                    "content": json.dumps(clean, ensure_ascii=False, separators=(",", ":")),
                })
            convo.append({"role": "assistant", "content": assistant_content})
            convo.append({"role": "user", "content": tool_results})
        raise AnthropicChatError("service_error")
