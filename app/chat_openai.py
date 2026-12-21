"""Official OpenAI Responses text client. No Codex CLI, local tools, or account imports."""
from __future__ import annotations

from contextlib import contextmanager
import http.client
import json
import os
import re
import time

from chat_http import ChatTransportCancelled, open_chat_response
from host_locale import LocalizedValueError


_HOST = "api.openai.com"
_MODELS = "/v1/models"
_RESPONSES = "/v1/responses"
_TIMEOUT = 18
_MODELS_DEADLINE = 25
_CHAT_DEADLINE = 300
_MAX_LIST = 1024 * 1024
_MAX_EVENT = 256 * 1024
_MAX_HISTORY = 64 * 1024
_MAX_MESSAGES = 64
_MAX_OUTPUT = 512 * 1024
_OUTPUT_TOKENS = 16384
_TOKEN = re.compile(r"[A-Za-z0-9._-]{8,512}\Z")
_MODEL = re.compile(r"(?:gpt-(?:[456](?:[.-][a-z0-9][a-z0-9.-]*)?|4o(?:-[a-z0-9.-]+)?)|o[1-9](?:-[a-z0-9.-]+)?)\Z")
_NOT_TEXT = {"audio", "image", "live", "realtime", "tts", "transcribe", "transcription", "embedding", "search",
             "whisper", "moderation", "cyber", "research", "computer"}
_ECONOMICAL = ("gpt-6-luna", "gpt-5-mini", "gpt-4.1-mini", "gpt-4o-mini")
_KEY_MESSAGE = "Defina OPENAI_API_KEY no ambiente antes de abrir o Obscure."
_BAD_RESPONSE = "A API da OpenAI enviou uma resposta inválida."
_TIMED_OUT = "A API da OpenAI demorou demais para responder."
_CONNECTION_FAILED = "Não foi possível conectar à API da OpenAI."
_TOOL_EVENT = "A API retornou uma ação inesperada; o chat de texto não executa ferramentas."


class _Cancelled(Exception):
    pass


def _checked(cancel):
    if cancel.is_set():
        raise _Cancelled()


def _eligible_id(value):
    return (isinstance(value, str) and len(value) <= 128 and bool(_MODEL.fullmatch(value))
            and not (_NOT_TEXT & set(value.replace(".", "-").split("-"))))


def _problem(status):
    if status == 401:
        return LocalizedValueError("A chave da API da OpenAI não foi aceita.")
    if status == 403:
        return LocalizedValueError("A chave da API da OpenAI não tem acesso a esta solicitação.")
    if status == 404:
        return LocalizedValueError("O modelo não está disponível para esta chave da API da OpenAI.")
    if status == 429:
        return LocalizedValueError("A API da OpenAI atingiu um limite de uso. Confira a cota ou tente mais tarde.")
    if status == 408:
        return LocalizedValueError(_TIMED_OUT)
    return LocalizedValueError("A API da OpenAI não concluiu a solicitação.")


def _expect_type(response, expected):
    if (response.getheader("Content-Type") or "").split(";", 1)[0].strip().casefold() != expected:
        raise LocalizedValueError(_BAD_RESPONSE)


def _messages(history):
    if not isinstance(history, list) or not 1 <= len(history) <= _MAX_MESSAGES:
        raise LocalizedValueError("O histórico do chat não é válido para a API da OpenAI.")
    current, total = [], 0
    for row in history:
        if not isinstance(row, dict):
            raise LocalizedValueError("O histórico do chat não é válido para a API da OpenAI.")
        role, content = row.get("role"), row.get("text")
        if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
            raise LocalizedValueError("O histórico do chat não é válido para a API da OpenAI.")
        try:
            if len(content) > _MAX_HISTORY:
                raise ValueError
            total += len(content.encode("utf-8"))
            if total > _MAX_HISTORY:
                raise ValueError
        except (ValueError, UnicodeError):
            raise LocalizedValueError("O histórico excede o limite do chat da OpenAI.") from None
        # Do not pass hidden/UI metadata, attachments, system messages, or
        # prebuilt API items supplied by a renderer.
        current.append({"role": role, "content": content})
    if current[-1]["role"] != "user":
        raise LocalizedValueError("O histórico do chat não é válido para a API da OpenAI.")
    return current


def _json_dict(raw):
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        raise LocalizedValueError(_BAD_RESPONSE) from None
    if not isinstance(data, dict):
        raise LocalizedValueError(_BAD_RESPONSE)
    return data


def _events(response, cancel):
    """Parse bounded SSE frames (including split multiline data and heartbeats)."""
    body = bytearray()
    names = None
    while True:
        _checked(cancel)
        line = response.readline(_MAX_EVENT + 1)
        _checked(cancel)
        if not line:
            return  # Only the Responses completion event can mark success.
        if len(line) > _MAX_EVENT or not line.endswith(b"\n"):
            raise LocalizedValueError(_BAD_RESPONSE)
        line = line.rstrip(b"\r\n")
        if not line:
            if body:
                if body.rstrip(b"\n") == b"[DONE]":
                    return
                data = _json_dict(body)
                if names is not None and data.get("type") != names:
                    raise LocalizedValueError(_BAD_RESPONSE)
                yield data
                body.clear()
            names = None
        elif line.startswith(b"data:"):
            value = line[5:].removeprefix(b" ")
            if len(body) + len(value) + 1 > _MAX_EVENT:
                raise LocalizedValueError(_BAD_RESPONSE)
            body.extend(value)
            body.extend(b"\n")
        elif line.startswith(b"event:"):
            try:
                names = line[6:].removeprefix(b" ").decode("ascii")
            except UnicodeError:
                raise LocalizedValueError(_BAD_RESPONSE) from None


class OpenAIAdapter:
    def __init__(self, *, transport=open_chat_response):
        # Dependency injection is native-only and used solely by offline tests.
        self._transport = transport

    @staticmethod
    def _key():
        key = os.environ.get("OPENAI_API_KEY", "")
        return key if _TOKEN.fullmatch(key) else None

    def probe(self):
        # No file, account, subprocess, or network access for startup probing.
        available = self._key() is not None
        detail = ("A chave da API da OpenAI foi encontrada no ambiente."
                  if available else _KEY_MESSAGE)
        return {"available": available, "detail": detail}

    @contextmanager
    def _response(self, path, cancel, *, payload=None):
        _checked(cancel)
        key = self._key()
        if key is None:
            raise LocalizedValueError(_KEY_MESSAGE)
        if path not in (_MODELS, _RESPONSES):
            raise LocalizedValueError(_BAD_RESPONSE)
        # The transport uses verified direct TLS and never reads HTTP proxy
        # settings or follows redirects. Path/method remain provider-owned.
        headers = {"Authorization": "Bearer " + key,
                   "Accept": "application/json" if payload is None else "text/event-stream",
                   "Accept-Encoding": "identity"}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        deadline = time.monotonic() + (_MODELS_DEADLINE if payload is None else _CHAT_DEADLINE)
        try:
            with self._transport(
                _HOST, "GET" if payload is None else "POST", path, headers, body, cancel, deadline,
                io_timeout=_TIMEOUT,
            ) as response:
                _checked(cancel)
                if response.status != 200:
                    # Never expose raw upstream bodies or automatically retry
                    # (which could repeat a billed inference).
                    raise _problem(response.status)
                yield response
        except ChatTransportCancelled:
            raise _Cancelled() from None
        except LocalizedValueError:
            _checked(cancel)
            raise
        except TimeoutError:
            _checked(cancel)
            raise LocalizedValueError(_TIMED_OUT) from None
        except (OSError, http.client.HTTPException):
            _checked(cancel)
            raise LocalizedValueError(_CONNECTION_FAILED) from None

    def models(self, cancel):
        try:
            with self._response(_MODELS, cancel) as response:
                _expect_type(response, "application/json")
                raw = response.read(_MAX_LIST + 1)
                _checked(cancel)
                if len(raw) > _MAX_LIST:
                    raise LocalizedValueError(_BAD_RESPONSE)
                data = _json_dict(raw).get("data")
                if not isinstance(data, list):
                    raise LocalizedValueError(_BAD_RESPONSE)
                names = {item["id"] for item in data if isinstance(item, dict) and _eligible_id(item.get("id"))}
                # /models documents authenticated IDs, not per-endpoint
                # compatibility. Exclude obvious non-text specialty families.
                return [{"id": name, "label": name} for name in sorted(names)[:160]]
        except _Cancelled:
            return []

    def stream(self, history, model, emit, cancel, *, workspace_handler=None):
        try:
            _checked(cancel)
            messages = _messages(history)
            if model is None:
                names = {choice["id"] for choice in self.models(cancel)}
                _checked(cancel)
                model = next((choice for choice in _ECONOMICAL if choice in names), None)
            if not _eligible_id(model):
                raise LocalizedValueError("Selecione um modelo de texto disponível na API da OpenAI.")
            if workspace_handler is not None:
                from chat_workspace_tools import stream_workspace, workspace_tools
                from siwc_oidc import SignInError

                def request_round(items, allow_tools, check):
                    check()
                    payload = {
                        "model": model, "input": items, "stream": True, "store": False,
                        "max_output_tokens": _OUTPUT_TOKENS,
                        "tools": workspace_tools(),
                        "parallel_tool_calls": False,
                        "tool_choice": "auto" if allow_tools else "none",
                    }
                    collected = []
                    total = 0
                    think = getattr(emit, "thinking", None)
                    saw_reasoning_delta = False

                    def emit_reasoning_item(item: dict) -> None:
                        if not callable(think) or saw_reasoning_delta or item.get("type") != "reasoning":
                            return
                        parts = []
                        for field_name in ("summary", "content"):
                            entries = item.get(field_name)
                            if isinstance(entries, list):
                                for entry in entries:
                                    if isinstance(entry, dict) and isinstance(entry.get("text"), str) and entry["text"]:
                                        parts.append(entry["text"])
                        if parts:
                            think("\n\n".join(parts) + "\n")

                    with self._response(_RESPONSES, cancel, payload=payload) as response:
                        _expect_type(response, "text/event-stream")
                        for event in _events(response, cancel):
                            check()
                            kind = event.get("type")
                            if kind in ("response.reasoning_summary_text.delta", "response.reasoning_text.delta",
                                        "response.reasoning.delta", "response.reasoning_summary.delta"):
                                delta = event.get("delta")
                                if callable(think) and isinstance(delta, str) and delta:
                                    saw_reasoning_delta = True
                                    think(delta)
                            elif kind == "response.reasoning_summary_part.done":
                                if callable(think):
                                    if saw_reasoning_delta:
                                        think("\n\n")
                                    else:
                                        part = event.get("part")
                                        if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"]:
                                            think(part["text"] + "\n\n")
                            elif kind in ("response.reasoning_summary_text.done", "response.reasoning_text.done"):
                                if callable(think) and not saw_reasoning_delta:
                                    txt = event.get("text")
                                    if isinstance(txt, str) and txt:
                                        think(txt + "\n\n")
                            elif kind in ("response.output_text.delta", "response.refusal.delta"):
                                delta = event.get("delta")
                                if not isinstance(delta, str):
                                    raise LocalizedValueError(_BAD_RESPONSE)
                                total += len(delta.encode("utf-8"))
                                if total > _MAX_OUTPUT:
                                    raise LocalizedValueError("A saída excede o limite do chat da OpenAI.")
                                if delta:
                                    emit(delta)
                            elif kind == "response.output_item.done":
                                item = event.get("item")
                                if isinstance(item, dict):
                                    collected.append(item)
                                    emit_reasoning_item(item)
                            elif kind == "response.completed":
                                result = event.get("response")
                                if not isinstance(result, dict) or not isinstance(result.get("output"), list):
                                    raise LocalizedValueError(_BAD_RESPONSE)
                                return result["output"] or collected
                            elif kind in ("response.failed", "response.incomplete", "error"):
                                raise LocalizedValueError("A API da OpenAI não concluiu a solicitação.")
                        raise LocalizedValueError(_BAD_RESPONSE)

                try:
                    return stream_workspace(
                        messages, request_round, cancel, workspace_handler,
                        allow_pc=bool(getattr(workspace_handler, "allow_pc", False)),
                    )
                except SignInError as exc:
                    if str(exc) == "cancelled":
                        raise _Cancelled() from None
                    raise LocalizedValueError("A API da OpenAI não concluiu a operação do workspace.") from None
            payload = {"model": model, "input": messages, "stream": True, "store": False,
                       "max_output_tokens": _OUTPUT_TOKENS, "tools": []}
            total = 0
            think = getattr(emit, "thinking", None)
            saw_reasoning_delta = False
            with self._response(_RESPONSES, cancel, payload=payload) as response:
                _expect_type(response, "text/event-stream")
                for event in _events(response, cancel):
                    kind = event.get("type")
                    if kind in ("response.reasoning_summary_text.delta", "response.reasoning_text.delta",
                                "response.reasoning.delta", "response.reasoning_summary.delta"):
                        delta = event.get("delta")
                        if callable(think) and isinstance(delta, str) and delta:
                            saw_reasoning_delta = True
                            think(delta)
                    elif kind == "response.reasoning_summary_part.done":
                        if callable(think):
                            if saw_reasoning_delta:
                                think("\n\n")
                            else:
                                part = event.get("part")
                                if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"]:
                                    think(part["text"] + "\n\n")
                    elif kind in ("response.reasoning_summary_text.done", "response.reasoning_text.done"):
                        if callable(think) and not saw_reasoning_delta:
                            txt = event.get("text")
                            if isinstance(txt, str) and txt:
                                think(txt + "\n\n")
                    elif kind in ("response.output_text.delta", "response.refusal.delta"):
                        delta = event.get("delta")
                        if not isinstance(delta, str):
                            raise LocalizedValueError(_BAD_RESPONSE)
                        try:
                            total += len(delta.encode("utf-8"))
                        except UnicodeError:
                            raise LocalizedValueError(_BAD_RESPONSE) from None
                        if total > _MAX_OUTPUT:
                            raise LocalizedValueError("A saída excede o limite do chat da OpenAI.")
                        if delta:
                            emit(delta)
                    elif kind in ("response.output_item.added", "response.output_item.done"):
                        item = event.get("item")
                        if not isinstance(item, dict) or item.get("type") not in ("message", "reasoning"):
                            raise LocalizedValueError(_TOOL_EVENT)
                    elif isinstance(kind, str) and kind.startswith((
                            "response.function_call_arguments.", "response.mcp_", "response.file_search_call.",
                            "response.web_search_call.", "response.code_interpreter_call.", "response.computer_",
                            "response.image_generation_call.", "response.apply_patch_call.", "response.shell_call.",
                        )):
                        raise LocalizedValueError(_TOOL_EVENT)
                    elif kind == "response.completed":
                        return
                    elif kind in ("response.failed", "response.incomplete", "error"):
                        raise LocalizedValueError("A API da OpenAI não concluiu a solicitação.")
                raise LocalizedValueError(_BAD_RESPONSE)
        except _Cancelled:
            return
