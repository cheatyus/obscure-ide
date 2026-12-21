"""Minimal, explicit OpenAI-compatible chat transport (no tools or storage)."""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import ssl
from time import monotonic
from urllib.parse import urlsplit

from chat_http import ChatTransportCancelled, use_chat_connection


_IO_TIMEOUT = 10.0
_PROBE_TIMEOUT = 20.0
_STREAM_TIMEOUT = 180.0
_CHUNK = 8192
_MAX_MODEL_BYTES = 1 << 20
_MAX_RESPONSE_BYTES = 2 << 20
_MAX_EVENT_BYTES = 64 << 10
_MAX_OUTPUT_BYTES = 512 << 10
_MAX_REQUEST_BYTES = 2048 << 10
_MAX_TURNS = 64
_MAX_TEXT = 1024 << 10
_MAX_MODELS = 512
_BASE_ERROR = "Informe uma URL base HTTPS ou HTTP no loopback local, sem chaves, parâmetros ou credenciais."
_MODEL_ERROR = "Informe um identificador de modelo válido."
_ERROR_MESSAGES = {
    "url": _BASE_ERROR,
    "model": _MODEL_ERROR,
    "history": "O histórico do chat é inválido ou excede o limite.",
    "credential": "Não foi possível usar a chave da API.",
    "timeout": "A API não respondeu dentro do limite de tempo.",
    "connection": "Não foi possível conectar à API de chat.",
    "redirect": "A API tentou redirecionar. Informe a URL base final.",
    "auth": "A API não aceitou a autenticação.",
    "not_supported": "A API não oferece essa rota.",
    "rate": "A API limitou as solicitações. Aguarde antes de tentar novamente.",
    "service": "A API de chat respondeu com um erro.",
    "response": "A resposta da API de chat não está no formato esperado.",
    "limited": "A resposta da API excedeu o limite permitido.",
    "incomplete": "A resposta foi interrompida antes de terminar.",
    "empty": "A API de chat não devolveu texto.",
    "cancelled": "A solicitação foi cancelada.",
}
_DNS_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_AUTHORITY = re.compile(r"([A-Za-z0-9.-]+)(?::([0-9]{1,5}))?")
_IPV6_AUTHORITY = re.compile(r"\[([A-Fa-f0-9:.]+)\](?::([0-9]{1,5}))?")
_PATH_SEGMENT = re.compile(r"[A-Za-z0-9_.~-]{1,128}")
_MODEL_ID = re.compile(r"[A-Za-z0-9@][A-Za-z0-9._:/@+\-]{0,255}")
# Never accept a common token format embedded in a base URL path. Secrets
# belong exclusively to the supplied native credential callback.
_CREDENTIAL_SEGMENT = re.compile(
    r"(?:sk[-_]|rk[-_]|pk[-_]|coa[_-]|gh[pousr]_)[A-Za-z0-9_.~-]{5,}", re.I
)


class CompatibleChatError(RuntimeError):
    """The message is public and never includes network details or secrets."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(_ERROR_MESSAGES.get(code, _ERROR_MESSAGES["response"]))


class CompatibleChatCancelled(CompatibleChatError):
    def __init__(self):
        super().__init__("cancelled")


def validate_base_url(value: str) -> str:
    """Return a canonical base URL suitable as an exact native config key."""
    if (
        not isinstance(value, str) or not 1 <= len(value) <= 1024
        or any(not 33 <= ord(c) <= 126 for c in value)
        or any(c in value for c in "\\?#")
    ):
        raise CompatibleChatError("url")
    try:
        url = urlsplit(value)
        if url.scheme not in ("https", "http") or not url.netloc or "@" in url.netloc:
            raise ValueError
        if url.netloc.startswith("["):
            match = _IPV6_AUTHORITY.fullmatch(url.netloc)
            if match is None:
                raise ValueError
            local = ipaddress.IPv6Address(match[1])
            host, loopback = "[" + local.compressed + "]", local == ipaddress.IPv6Address("::1")
        else:
            match = _AUTHORITY.fullmatch(url.netloc)
            if match is None:
                raise ValueError
            host = match[1].lower()
            if host.endswith("."):
                raise ValueError
            if re.fullmatch(r"[0-9.]+", host):
                literal = ipaddress.IPv4Address(host)
                host, loopback = str(literal), literal.is_loopback
            else:
                if len(host) > 253 or not all(_DNS_LABEL.fullmatch(part) for part in host.split(".")):
                    raise ValueError
                loopback = host == "localhost"
        port = int(match[2]) if match[2] else None
        if port is not None and not 1 <= port <= 65535:
            raise ValueError
        if url.scheme == "http" and not loopback:
            raise ValueError
        path = url.path.rstrip("/")
        if "//" in url.path:
            raise ValueError
        if path and (
            path.casefold().endswith(("/chat/completions", "/models"))
            or not all(
                part not in (".", "..") and _PATH_SEGMENT.fullmatch(part)
                and not _CREDENTIAL_SEGMENT.fullmatch(part)
                for part in path[1:].split("/")
            )
        ):
            raise ValueError
        default = 443 if url.scheme == "https" else 80
        return f"{url.scheme}://{host}" + (f":{port}" if port is not None and port != default else "") + path
    except (ValueError, UnicodeError):
        raise CompatibleChatError("url") from None


def validate_model(value: str | None) -> str:
    if not isinstance(value, str) or _MODEL_ID.fullmatch(value) is None:
        raise CompatibleChatError("model")
    return value


def _check_cancel(cancel) -> None:
    if cancel is not None and (cancel() if callable(cancel) else cancel.is_set()):
        raise CompatibleChatCancelled()


def _status_error(status: int) -> CompatibleChatError:
    if 300 <= status < 400:
        return CompatibleChatError("redirect")
    if status in (401, 403):
        return CompatibleChatError("auth")
    if status in (404, 405, 501):
        return CompatibleChatError("not_supported")
    if status == 429:
        return CompatibleChatError("rate")
    return CompatibleChatError("service")


def _json(data: bytes):
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        raise CompatibleChatError("response") from None


def _payload(history, model) -> bytes:
    if not isinstance(history, (list, tuple)) or not 1 <= len(history) <= _MAX_TURNS:
        raise CompatibleChatError("history")
    messages = []
    text_size = 0
    for entry in history:
        if not isinstance(entry, dict):
            raise CompatibleChatError("history")
        role, content = entry.get("role"), entry.get("text")
        if role not in ("system", "user", "assistant") or not isinstance(content, str) or len(content) > _MAX_TEXT:
            raise CompatibleChatError("history")
        try:
            text_size += len(content.encode("utf-8"))
        except UnicodeError:
            raise CompatibleChatError("history") from None
        if text_size > _MAX_REQUEST_BYTES:
            raise CompatibleChatError("history")
        messages.append({"role": role, "content": content})
    if not any(item["role"] == "user" for item in messages):
        raise CompatibleChatError("history")
    try:
        body = json.dumps({"model": validate_model(model), "messages": messages, "stream": True},
                          ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except UnicodeError:
        raise CompatibleChatError("history") from None
    if len(body) > _MAX_REQUEST_BYTES:
        raise CompatibleChatError("history")
    return body


def _blocks(response, limit: int, end: float, cancel):
    total = 0
    while True:
        _check_cancel(cancel)
        if monotonic() >= end:
            raise CompatibleChatError("timeout")
        # Unlike read(n), read1 does not fill a large buffer before letting a
        # short SSE delta reach the interface.
        data = response.read1(min(_CHUNK, limit - total + 1))
        _check_cancel(cancel)
        if monotonic() >= end:
            raise CompatibleChatError("timeout")
        if not data:
            return
        total += len(data)
        if total > limit:
            raise CompatibleChatError("limited")
        yield data


def _events(blocks):
    """Split SSE lines, honoring CR/LF and arbitrarily split UTF-8 payloads."""
    buffer = bytearray()
    fields = []
    event_size = 0
    pending_cr = False
    first_line = True

    def line(data):
        nonlocal first_line, event_size
        if first_line:
            first_line = False
            data = data.removeprefix(b"\xef\xbb\xbf")
        if not data:
            if fields:
                event = b"\n".join(fields)
                fields.clear()
                event_size = 0
                return event
            return None
        if data == b"data" or data.startswith(b"data:"):
            content = data[5:] if data.startswith(b"data:") else b""
            if content.startswith(b" "):
                content = content[1:]
            event_size += len(content) + 1
            if event_size > _MAX_EVENT_BYTES or len(fields) >= 4096:
                raise CompatibleChatError("limited")
            fields.append(content)
        return None

    for data in blocks:
        if pending_cr:
            if data.startswith(b"\n"):
                data = data[1:]
            pending_cr = False
        start = 0
        for boundary in re.finditer(rb"[\r\n]", data):
            i = boundary.start()
            if i < start:
                continue
            buffer.extend(data[start:i])
            if len(buffer) > _MAX_EVENT_BYTES:
                raise CompatibleChatError("limited")
            event = line(bytes(buffer))
            buffer.clear()
            if event is not None:
                yield event
            start = i + 1
            if data[i:i + 1] == b"\r":
                if start == len(data):
                    pending_cr = True
                elif data[start:start + 1] == b"\n":
                    start += 1
        buffer.extend(data[start:])
        if len(buffer) > _MAX_EVENT_BYTES:
            raise CompatibleChatError("limited")
    # EOF alone is not final: do not report a truncated event as success.


def _parts(payload, *, streaming: bool) -> tuple[str | None, bool]:
    if not isinstance(payload, dict) or payload.get("error") is not None:
        raise CompatibleChatError("response")
    choices = payload.get("choices")
    if not isinstance(choices, list):
        raise CompatibleChatError("response")
    if not choices and streaming:  # Some endpoints send a final usage-only event.
        return None, False
    if not choices or not isinstance(choices[0], dict):
        raise CompatibleChatError("response")
    choice = choices[0]
    message = choice.get("delta" if streaming else "message")
    if not isinstance(message, dict):
        raise CompatibleChatError("response")
    content = message.get("content")
    if content is not None and not isinstance(content, str):
        raise CompatibleChatError("response")
    # Any tool calls/refusal metadata are not executed or re-sent.
    end_reason = choice.get("finish_reason")
    return content, not streaming or (isinstance(end_reason, str) and bool(end_reason))


class CompatibleChat:
    """One immutable origin; the key is requested only per explicit action."""

    def __init__(self, base_url: str, secret_provider=None):
        self.base_url = validate_base_url(base_url)
        if secret_provider is not None and not callable(secret_provider):
            raise CompatibleChatError("credential")
        self._secret_provider = secret_provider
        url = urlsplit(self.base_url)
        self._scheme, self._host, self._port, self._path = url.scheme, url.hostname, url.port, url.path

    def _credential(self) -> str | None:
        if self._secret_provider is None:
            return None
        try:
            value = self._secret_provider()
        except Exception:
            raise CompatibleChatError("credential") from None
        if value is None or isinstance(value, str) and not value:
            return None
        if not isinstance(value, str) or len(value) > 8192 or any(not 33 <= ord(c) <= 126 for c in value):
            raise CompatibleChatError("credential")
        return value

    def _connection(self):
        if self._scheme == "https":
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_default_certs(ssl.Purpose.SERVER_AUTH)
            return http.client.HTTPSConnection(self._host, self._port, context=context, timeout=_IO_TIMEOUT)
        # Pin the conventional localhost spelling instead of trusting DNS,
        # proxy env or hosts-file overrides for a cleartext credential.
        target = "127.0.0.1" if self._host == "localhost" else self._host
        return http.client.HTTPConnection(target, self._port, timeout=_IO_TIMEOUT)

    def _call(self, method, route, body, accept, end, cancel, consume):
        _check_cancel(cancel)
        headers = {"Accept": accept, "Accept-Encoding": "identity"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self._scheme == "http" and self._host == "localhost":
            headers["Host"] = "localhost" + (f":{self._port}" if self._port else "")
        key = self._credential()
        if key is not None:
            headers["Authorization"] = "Bearer " + key
        class CancelFlag:
            def is_set(self):
                return bool(cancel is not None and (cancel() if callable(cancel) else cancel.is_set()))
        try:
            _check_cancel(cancel)
            conn = self._connection()  # No proxy or redirect mechanism.
            with use_chat_connection(conn,method,self._path+route,headers,body,CancelFlag(),end,
                                     io_timeout=_IO_TIMEOUT) as response:
                _check_cancel(cancel)
                if response.status != 200:
                    raise _status_error(response.status)
                if response.getheader("Content-Encoding", "identity").strip().casefold() not in ("", "identity"):
                    raise CompatibleChatError("response")
                return consume(response)
        except ChatTransportCancelled:
            raise CompatibleChatCancelled() from None
        except TimeoutError:
            _check_cancel(cancel)
            raise CompatibleChatError("timeout") from None
        except (OSError, http.client.HTTPException):
            _check_cancel(cancel)
            raise CompatibleChatError("connection") from None

    def probe(self) -> dict:
        """Explicit connection test. Unsupported model discovery is not a model guess."""
        try:
            choices = self.models(None)
        except CompatibleChatError as exc:
            if exc.code == "not_supported":
                return {"available": True, "detail": "A API respondeu, mas não oferece lista de modelos. Informe um modelo manualmente."}
            return {"available": False, "detail": str(exc)}
        detail = ("A API respondeu e forneceu a lista de modelos." if choices
                  else "A API respondeu sem listar modelos. Informe um modelo manualmente.")
        return {"available": True, "detail": detail}

    def models(self, cancel=None) -> list[dict[str, str]]:
        end = monotonic() + _PROBE_TIMEOUT

        def parse(response):
            payload = _json(b"".join(_blocks(response, _MAX_MODEL_BYTES, end, cancel)))
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list) or payload.get("error") is not None:
                raise CompatibleChatError("response")
            result = []
            ids = set()
            for row in payload["data"]:
                _check_cancel(cancel)
                if not isinstance(row, dict):
                    continue
                try:
                    model = validate_model(row.get("id"))
                except CompatibleChatError:
                    continue
                if model not in ids:
                    ids.add(model)
                    result.append({"id": model, "label": model})
                if len(result) >= _MAX_MODELS:
                    break
            return result

        return self._call("GET", "/models", None, "application/json", end, cancel, parse)

    def stream(self, history, model: str | None, emit, cancel=None, *, workspace_handler=None) -> None:
        """Send chat messages, optionally executing workspace/PC tools when authorized."""
        _check_cancel(cancel)
        if workspace_handler is not None:
            return self._stream_workspace(history, model, emit, cancel, workspace_handler)
        body = _payload(history, model)
        end = monotonic() + _STREAM_TIMEOUT
        size = 0

        def publish(text):
            nonlocal size
            if not text:
                return
            _check_cancel(cancel)
            try:
                size += len(text.encode("utf-8"))
            except UnicodeError:
                raise CompatibleChatError("response") from None
            if size > _MAX_OUTPUT_BYTES:
                raise CompatibleChatError("limited")
            emit(text)

        def emit_thinking_from(payload: dict):
            think = getattr(emit, "thinking", None)
            if not callable(think) or not isinstance(payload, dict):
                return
            choices = payload.get("choices")
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                return
            msg = choices[0].get("delta") or choices[0].get("message")
            if isinstance(msg, dict):
                for key in ("reasoning_content", "reasoning"):
                    val = msg.get(key)
                    if isinstance(val, str) and val:
                        think(val)

        def consume(response):
            mime = response.getheader("Content-Type", "").split(";", 1)[0].strip().casefold()
            blocks = _blocks(response, _MAX_RESPONSE_BYTES, end, cancel)
            if mime in ("application/json", "application/problem+json"):
                parsed = _json(b"".join(blocks))
                emit_thinking_from(parsed)
                text, _ = _parts(parsed, streaming=False)
                publish(text)
            elif mime == "text/event-stream":
                finished = False
                for event in _events(blocks):
                    _check_cancel(cancel)
                    if event.strip() == b"[DONE]":
                        finished = True
                        break
                    if event:
                        parsed = _json(event)
                        emit_thinking_from(parsed)
                        text, ended = _parts(parsed, streaming=True)
                        publish(text)
                        if ended:
                            finished = True
                            break
                if not finished:
                    raise CompatibleChatError("incomplete")
            else:
                raise CompatibleChatError("response")
            _check_cancel(cancel)
            if not size:
                raise CompatibleChatError("empty")

        self._call("POST", "/chat/completions", body, "text/event-stream, application/json", end, cancel, consume)

    def _stream_workspace(self, history, model: str | None, emit, cancel, handler) -> None:
        from chat_workspace_tools import MAX_REQUESTS, MAX_SECONDS, NAMESPACE, flat_function_tools, sanitize_tool_result, validate_tool_args
        allow_pc = bool(getattr(handler, "allow_pc", False))
        base = json.loads(_payload(history, model).decode("utf-8"))
        messages = list(base["messages"])
        tools = flat_function_tools()
        end = monotonic() + max(_STREAM_TIMEOUT, MAX_SECONDS)
        size = 0

        def publish(text):
            nonlocal size
            if not text:
                return
            _check_cancel(cancel)
            size += len(text.encode("utf-8"))
            if size > _MAX_OUTPUT_BYTES:
                raise CompatibleChatError("limited")
            emit(text)

        for round_index in range(MAX_REQUESTS):
            _check_cancel(cancel)
            req = {"model": base["model"], "messages": messages, "stream": True}
            if round_index < MAX_REQUESTS - 1:
                req["tools"] = tools
                req["tool_choice"] = "auto"
            body = json.dumps(req, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(body) > 1024 * 1024:
                raise CompatibleChatError("history")
            round_text = []
            calls_by_index: dict[int, dict] = {}
            finish_reason = None

            def consume(response):
                nonlocal finish_reason
                mime = response.getheader("Content-Type", "").split(";", 1)[0].strip().casefold()
                blocks = _blocks(response, _MAX_RESPONSE_BYTES, end, cancel)
                if mime in ("application/json", "application/problem+json"):
                    payload = _json(b"".join(blocks))
                    choices = payload.get("choices") or []
                    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                        raise CompatibleChatError("response")
                    msg = choices[0].get("message") or {}
                    finish_reason = choices[0].get("finish_reason") or "stop"
                    think = getattr(emit, "thinking", None)
                    if callable(think):
                        for rkey in ("reasoning_content", "reasoning"):
                            if isinstance(msg.get(rkey), str) and msg[rkey]:
                                think(msg[rkey])
                    if isinstance(msg.get("content"), str) and msg["content"]:
                        round_text.append(msg["content"])
                        publish(msg["content"])
                    for idx, tc in enumerate(msg.get("tool_calls") or []):
                        if isinstance(tc, dict):
                            fn = tc.get("function") or {}
                            calls_by_index[idx] = {
                                "id": tc.get("id") or f"call_{idx}",
                                "type": "function",
                                "function": {"name": fn.get("name", ""), "arguments": fn.get("arguments", "")},
                            }
                elif mime == "text/event-stream":
                    finished = False
                    for event in _events(blocks):
                        _check_cancel(cancel)
                        if event.strip() == b"[DONE]":
                            finished = True
                            break
                        if not event:
                            continue
                        payload = _json(event)
                        choices = payload.get("choices")
                        if not isinstance(choices, list):
                            raise CompatibleChatError("response")
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta") or {}
                        think = getattr(emit, "thinking", None)
                        if callable(think):
                            for rkey in ("reasoning_content", "reasoning"):
                                if isinstance(delta.get(rkey), str) and delta[rkey]:
                                    think(delta[rkey])
                        if isinstance(delta.get("content"), str) and delta["content"]:
                            round_text.append(delta["content"])
                            publish(delta["content"])
                        for tc in delta.get("tool_calls") or []:
                            if not isinstance(tc, dict):
                                continue
                            idx = tc.get("index", 0)
                            slot = calls_by_index.setdefault(
                                idx,
                                {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                            )
                            if isinstance(tc.get("id"), str) and tc["id"]:
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if isinstance(fn.get("name"), str) and fn["name"]:
                                slot["function"]["name"] += fn["name"]
                            if isinstance(fn.get("arguments"), str) and fn["arguments"]:
                                slot["function"]["arguments"] += fn["arguments"]
                        if isinstance(choice.get("finish_reason"), str) and choice["finish_reason"]:
                            finish_reason = choice["finish_reason"]
                            finished = True
                    if not finished:
                        raise CompatibleChatError("incomplete")
                else:
                    raise CompatibleChatError("response")

            self._call("POST", "/chat/completions", body, "text/event-stream, application/json", end, cancel, consume)
            ordered_calls = [calls_by_index[k] for k in sorted(calls_by_index)]
            if not ordered_calls:
                if not size and not round_text:
                    raise CompatibleChatError("empty")
                return
            messages.append({
                "role": "assistant",
                "content": "".join(round_text) or None,
                "tool_calls": ordered_calls,
            })
            prefix = f"{NAMESPACE}__"
            for tc in ordered_calls:
                fn_name = tc["function"]["name"]
                if not isinstance(fn_name, str) or not fn_name.startswith(prefix):
                    raise CompatibleChatError("response")
                action = fn_name[len(prefix):]
                try:
                    raw_args = json.loads(tc["function"]["arguments"] or "{}")
                    args = validate_tool_args(action, raw_args, allow_pc=allow_pc)
                except ValueError:
                    raise CompatibleChatError("response") from None
                clean = sanitize_tool_result(action, handler(action, args))
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps(clean, ensure_ascii=False, separators=(",", ":")),
                })
        raise CompatibleChatError("service")
