"""Explicit, read-only searches of two official documentation MCP endpoints.

The native caller must confirm the provider and exact query with the user. This
is not an agent transport: no tool dispatch based on model or server output, no
workspace context, no credentials, and no general-purpose URL or command.
"""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import json
import re
import socket
import ssl
from threading import Event, Timer
from time import monotonic
from typing import Any
import unicodedata


_MAX_QUERY_BYTES = 512
_MAX_BODY_BYTES = 256 * 1024
_MAX_OUTPUT_CHARS = 8_000
_MAX_RESULTS = 5
_IO_TIMEOUT = 5.0
_TOTAL_TIMEOUT = 22.0
_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
_SESSION_ID = re.compile(r"[!-~]{1,256}\Z", re.ASCII)


class DocsQueryError(ValueError):
    """An invalid documentation query; the bridge can localize its own label."""


class DocsSearchError(RuntimeError):
    """A safe-to-display lookup failure without raw server messages or secrets."""


@dataclass(frozen=True)
class _Source:
    host: str
    tool: str


_OPENAI = _Source("developers.openai.com", "search_openai_docs")
_GOOGLE = _Source("developerknowledge.googleapis.com", "search_documents")


def validate_docs_query(query: str) -> str:
    """Return the exact query to show in confirmation and then submit."""
    if not isinstance(query, str) or len(query) > _MAX_QUERY_BYTES:
        raise DocsQueryError("Enter a short documentation search (up to 512 UTF-8 bytes).")
    query = query.strip()
    if (
        not query
        or any(unicodedata.category(ch).startswith("C") for ch in query)
        or len(query.encode("utf-8")) > _MAX_QUERY_BYTES
    ):
        raise DocsQueryError("Enter a single documentation search (up to 512 UTF-8 bytes).")
    return query


def search_openai_docs(query: str, cancel: Event | None = None) -> str:
    """Run the approved, public OpenAI documentation search; return plain text."""
    return _search(_OPENAI, validate_docs_query(query), cancel)


def search_google_docs(query: str, cancel: Event | None = None) -> str:
    """Run the approved, public Google Developer Knowledge excerpt search."""
    return _search(_GOOGLE, validate_docs_query(query), cancel)


def _check(cancel: Event | None, deadline: float) -> float:
    if cancel is not None and cancel.is_set():
        raise InterruptedError("Documentation search cancelled.")
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise DocsSearchError("The documentation server took too long to respond.")
    return remaining


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _invalid_constant(_value: str) -> Any:
    raise ValueError


def _parse(raw: bytes) -> Any:
    try:
        return json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_keys, parse_constant=_invalid_constant,
        )
    except (UnicodeError, ValueError, RecursionError):
        raise DocsSearchError("The documentation server returned invalid data.") from None


def _envelope(raw: bytes, expected_id: int, *, event_stream: bool = False) -> dict[str, Any] | None:
    message = _parse(raw)
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        raise DocsSearchError("The documentation server returned an invalid MCP response.")
    if "method" in message:
        # Never provide sampling, roots, client files or elicitation. An SSE POST
        # may include harmless progress/log notifications ahead of its response.
        if event_stream and "id" not in message and message["method"] in (
            "notifications/progress", "notifications/message",
        ):
            return None
        raise DocsSearchError("The documentation server requested an unsupported client action.")
    if type(message.get("id")) is not int or message["id"] != expected_id:
        raise DocsSearchError("The documentation server returned an unexpected MCP response.")
    if "error" in message or not isinstance(message.get("result"), dict):
        raise DocsSearchError("The documentation server rejected the request.")
    return message["result"]


def _read_response(
    reply: http.client.HTTPResponse, expected_id: int, cancel: Event | None, deadline: float,
) -> dict[str, Any]:
    media_type = (reply.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
    if media_type not in ("application/json", "text/event-stream"):
        raise DocsSearchError("The documentation server returned an unsupported response type.")
    if (reply.getheader("Content-Encoding") or "identity").strip().lower() != "identity":
        raise DocsSearchError("The documentation server returned unsupported compression.")
    # HTTPResponse validates message framing; the independent total cap also
    # applies when the server sends neither a Content-Length nor a final event.
    length = reply.getheader("Content-Length")
    if length is not None and (
        not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > _MAX_BODY_BYTES
    ):
        raise DocsSearchError("The documentation response is too large or has invalid framing.")
    received = 0
    buf = b""
    fields: list[bytes] = []
    while True:
        _check(cancel, deadline)
        chunk = reply.read1(min(8192, _MAX_BODY_BYTES - received + 1))
        _check(cancel, deadline)
        received += len(chunk)
        if received > _MAX_BODY_BYTES:
            raise DocsSearchError("The documentation response is too large.")
        if not chunk:
            if media_type == "application/json":
                result = _envelope(buf, expected_id)
                assert result is not None
                return result
            raise DocsSearchError("The documentation stream ended without a response.")
        buf += chunk
        if media_type == "application/json":
            continue
        lines = buf.split(b"\n")
        buf = lines.pop()
        for line in lines:
            line = line.removesuffix(b"\r")
            if not line:
                if fields:
                    result = _envelope(b"\n".join(fields), expected_id, event_stream=True)
                    fields.clear()
                    if result is not None:
                        return result
            elif line.startswith(b"data:"):
                fields.append(line[5:].removeprefix(b" "))
            elif line == b"event: endpoint":
                # No switching to the legacy SSE-discovered transport or URL.
                raise DocsSearchError("The documentation server offered an unsupported transport.")


def _abort(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _post(
    source: _Source,
    message: dict[str, Any],
    version: str | None,
    session_id: str | None,
    cancel: Event | None,
    deadline: float,
) -> tuple[dict[str, Any], str | None]:
    body = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if version is not None:
        headers["MCP-Protocol-Version"] = version
    if session_id is not None:
        headers["Mcp-Session-Id"] = session_id
    # Direct TLS via http.client doesn't follow redirects, read HTTP proxy
    # settings, attach cookies/credentials, or permit an endpoint from JSON-RPC.
    timeout = min(_IO_TIMEOUT, _check(cancel, deadline))
    # Build an explicit verified TLS context; create_default_context() is also
    # verified, but would honor the inherited SSLKEYLOGFILE debug setting.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    conn = http.client.HTTPSConnection(source.host, port=443, timeout=timeout, context=context)
    watchdog: Timer | None = None
    try:
        conn.connect()
        assert conn.sock is not None
        # Even if a peer trickles headers or SSE data, close the exact socket at
        # the operation's deadline. DNS is fixed to the official hostname and is
        # subject to the operating system's resolver timeout before this point.
        watchdog = Timer(_check(cancel, deadline), _abort, args=(conn.sock,))
        watchdog.daemon = True
        watchdog.start()
        conn.request("POST", "/mcp", body=body, headers=headers)
        reply = conn.getresponse()
        with reply:
            _check(cancel, deadline)
            expected_id = message.get("id")
            if expected_id is None and reply.status == 202:
                return {}, None
            if reply.status == 429:
                raise DocsSearchError("The documentation service is rate-limited. Try again later.")
            if reply.status != 200 or expected_id is None:
                raise DocsSearchError(f"The documentation server rejected the request (HTTP {reply.status}).")
            received_id = reply.getheader("Mcp-Session-Id")
            if received_id is not None and (
                not _SESSION_ID.fullmatch(received_id)
                or (version is not None and received_id != session_id)
            ):
                raise DocsSearchError("The documentation server returned an invalid MCP session.")
            return _read_response(reply, expected_id, cancel, deadline), received_id
    except (OSError, http.client.HTTPException) as exc:
        _check(cancel, deadline)
        if isinstance(exc, TimeoutError):
            raise DocsSearchError("The documentation server took too long to respond.") from None
        raise DocsSearchError("Could not connect securely to the documentation server.") from None
    finally:
        if watchdog is not None:
            watchdog.cancel()
        conn.close()


def _search(source: _Source, query: str, cancel: Event | None) -> str:
    deadline = monotonic() + _TOTAL_TIMEOUT
    initialized, session_id = _post(source, {
        "id": 1, "method": "initialize", "params": {
            "protocolVersion": _VERSIONS[0], "capabilities": {},
            "clientInfo": {"name": "Obscure IDE Docs", "version": "1.0"},
        },
    }, None, None, cancel, deadline)
    version = initialized.get("protocolVersion")
    capabilities = initialized.get("capabilities")
    if version not in _VERSIONS or not isinstance(capabilities, dict) or "tools" not in capabilities:
        raise DocsSearchError("The documentation server doesn't support this MCP client.")
    _post(source, {"method": "notifications/initialized"}, version, session_id, cancel, deadline)
    listing, _ = _post(source, {"id": 2, "method": "tools/list", "params": {}}, version, session_id, cancel, deadline)
    catalog = listing.get("tools")
    if not isinstance(catalog, list):
        raise DocsSearchError("The documentation server returned an invalid tool list.")
    tools = [tool for tool in catalog if isinstance(tool, dict) and tool.get("name") == source.tool]
    if len(tools) != 1:
        raise DocsSearchError("The expected read-only documentation tool is unavailable.")
    tool = tools[0]
    annotations = tool.get("annotations", {})
    schema = tool.get("inputSchema")
    props = schema.get("properties") if isinstance(schema, dict) else None
    if (
        not isinstance(annotations, dict) or annotations.get("destructiveHint") is True
        or annotations.get("readOnlyHint") is False
        or not isinstance(props, dict) or not isinstance(props.get("query"), dict)
        or props["query"].get("type") != "string"
    ):
        raise DocsSearchError("The documentation server changed the search tool schema.")
    args: dict[str, Any] = {"query": query}
    limit = props.get("limit")
    if source == _OPENAI and isinstance(limit, dict) and limit.get("type") == "integer":
        args["limit"] = _MAX_RESULTS
    required = schema.get("required", [])
    if not isinstance(required, list) or any(not isinstance(name, str) or name not in args for name in required):
        raise DocsSearchError("The documentation server changed the search tool arguments.")
    result, _ = _post(source, {"id": 3, "method": "tools/call", "params": {
        "name": source.tool, "arguments": args,
    }}, version, session_id, cancel, deadline)
    _check(cancel, deadline)
    if result.get("isError", False) is not False:
        raise DocsSearchError("The documentation search could not be completed.")
    return _plain_result(source, result)


def _plain_result(source: _Source, result: dict[str, Any]) -> str:
    structured = result.get("structuredContent")
    content = result.get("content")
    blocks = [
        item["text"] for item in content
        if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str)
    ] if isinstance(content, list) else []
    if not isinstance(structured, dict) and len(blocks) == 1 and blocks[0].lstrip().startswith("{"):
        try:
            structured = _parse(blocks[0].encode("utf-8"))
        except (DocsSearchError, UnicodeError):
            pass
    result_key = "hits" if source == _OPENAI else "results"
    hits = structured.get(result_key) if isinstance(structured, dict) else None
    if isinstance(hits, list):
        fields = ("title", "url", "snippet", "content", "text") if source == _OPENAI else ("parent", "content")
        blocks = [
            "\n".join(row[key] for key in fields if isinstance(row.get(key), str))
            for row in hits[:_MAX_RESULTS] if isinstance(row, dict)
        ]
    text = "\n\n".join(blocks[:_MAX_RESULTS]).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or not unicodedata.category(ch).startswith("C")).strip()
    # This is text, not trusted HTML, markdown instructions or a link to open.
    return text[:_MAX_OUTPUT_CHARS] + ("…" if len(text) > _MAX_OUTPUT_CHARS else "")
