"""Protocol and cancellation fixtures: no live credentials or external requests."""
from contextlib import contextmanager
from http.client import HTTPConnection
from io import BytesIO
import json
import socket
import ssl
from threading import Event, Thread
import unittest
from unittest.mock import patch

from chat_anthropic import AnthropicAdapter, AnthropicChatError


KEY = "sk-ant-fixture-not-a-real-key"
HISTORY = [
    {"role": "user", "text": "Olá, Claude", "file": "keep-local.py"},
    {"role": "assistant", "text": "Oi!"},
    {"role": "user", "text": "E agora?", "path": "C:/never-upload.py"},
]
MODEL = "claude-from-fixture-1"


def event(kind, **payload):
    raw = json.dumps({"type": kind, **payload}, ensure_ascii=False)
    return f"event: {kind}\r\ndata: {raw}\r\n\r\n".encode()


def text(value):
    return event("content_block_delta", index=0, delta={"type": "text_delta", "text": value})


class Response(BytesIO):
    def __init__(self, data, *, status=200, mimetype=None):
        self.status = status
        self.mimetype = mimetype or ("application/json" if isinstance(data, dict) else "text/event-stream")
        super().__init__(json.dumps(data, ensure_ascii=False).encode() if isinstance(data, dict) else data)

    def getheader(self, name, default=""):
        return self.mimetype + "; charset=utf-8" if name.lower() == "content-type" else default


class Transport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    @contextmanager
    def __call__(self, method, path, headers, body, cancel, deadline):
        self.requests.append((method, path, headers, body))
        with self.responses.pop(0) as response:
            yield response


class AnthropicChatTests(unittest.TestCase):
    def setUp(self):
        self.cancel = Event()

    def adapter(self, *responses, key=KEY):
        self.transport = Transport(*responses)
        self.env_calls = []

        def getenv(name):
            self.env_calls.append(name)
            return key

        return AnthropicAdapter(transport=self.transport, getenv=getenv)

    def result(self, adapter, model=MODEL, history=HISTORY, emit=None):
        chunks = []
        adapter.stream(history, model, emit or chunks.append, self.cancel)
        return chunks

    def error(self, code, fn):
        with self.assertRaises(AnthropicChatError) as raised:
            fn()
        self.assertEqual(raised.exception.code, code)
        self.assertNotIn(KEY, str(raised.exception))
        return str(raised.exception)

    def test_probe_is_local_and_uses_only_developer_key(self):
        for key, expected in [
            (None, False), ("", False), (KEY, True), ("sk-ant-oat-fixture", False),
            ("bad\r\nrequest-header", False), ("Bearer credential", False),
        ]:
            with self.subTest(expected=expected, key=key):
                adapter = self.adapter(key=key)
                self.assertEqual(adapter.probe()["available"], expected)
                self.assertNotIn(KEY, repr(adapter.probe()))
                self.assertEqual(self.env_calls, ["ANTHROPIC_API_KEY"] * 2)
                self.assertEqual(self.transport.requests, [])

    def test_models_are_real_paged_deduplicated_and_no_implicit_refresh(self):
        adapter = self.adapter(
            Response({"data": [
                {"type": "model", "id": MODEL, "display_name": "Modelo ✦"},
                {"type": "model", "id": "claude-retired", "lifecycle": "retired"},
            ], "has_more": True, "last_id": "claude-retired"}),
            Response({"data": [
                {"type": "model", "id": MODEL, "display_name": "Ignore duplicate"},
                {"type": "model", "id": "claude-fixture-2", "display_name": f"Claude\x00\u202e {KEY}"},
            ], "has_more": False, "last_id": "claude-fixture-2"}),
        )
        self.assertTrue(adapter.probe()["available"])
        self.assertFalse(self.transport.requests)
        self.assertEqual(adapter.models(self.cancel), [
            {"id": MODEL, "label": "Modelo ✦"}, {"id": "claude-fixture-2", "label": "Claude"},
        ])
        self.assertEqual([request[:2] for request in self.transport.requests], [
            ("GET", "/v1/models?limit=100"),
            ("GET", "/v1/models?limit=100&after_id=claude-retired"),
        ])
        for _, path, headers, body in self.transport.requests:
            self.assertEqual(headers["x-api-key"], KEY)
            self.assertNotIn("authorization", headers)
            self.assertEqual(headers["anthropic-version"], "2026-10-21")
            self.assertNotIn(KEY, path)
            self.assertIsNone(body)

    def test_empty_models_stays_empty_and_bad_cursor_cannot_leave_endpoint(self):
        adapter = self.adapter(Response({"data": [], "has_more": False}))
        self.assertEqual(adapter.models(self.cancel), [])
        adapter = self.adapter(Response({"data": [], "has_more": True, "last_id": "https://else.invalid"}))
        self.error("invalid_response", lambda: adapter.models(self.cancel))
        self.assertEqual(len(self.transport.requests), 1)
        page = {"data": [], "has_more": True, "last_id": MODEL}
        adapter = self.adapter(Response(page), Response(page))
        self.error("invalid_response", lambda: adapter.models(self.cancel))
        self.assertEqual(len(self.transport.requests), 2)

    def test_stream_copies_only_text_and_ignores_tools_thinking_and_future_events(self):
        response = Response(
            b": keepalive\r\n\r\n" + event("message_start")
            + event("future_extension", value={"text": "private"})
            + event("content_block_start", index=0, content_block={"type": "text", "text": "Olá"})
            + text(", tudo bem?")
            + event("content_block_delta", index=1, delta={"type": "thinking_delta", "thinking": "not display"})
            + event("content_block_delta", index=2, delta={"type": "input_json_delta", "partial_json": '["bad"]'})
            + b'event: content_block_delta\ndata: {"type":"content_block_delta",\ndata: "delta":{"type":"text_delta","text":" Sim."}}\n\n'
            + event("message_stop"),
        )
        adapter = self.adapter(response)
        self.assertEqual(self.result(adapter), ["Olá", ", tudo bem?", " Sim."])
        self.assertTrue(response.closed)
        method, path, headers, body = self.transport.requests[0]
        self.assertEqual((method, path, headers["accept"]), ("POST", "/v1/messages", "text/event-stream"))
        self.assertEqual(json.loads(body), {
            "model": MODEL, "stream": True, "max_tokens": 4096,
            "messages": [{"role": m["role"], "content": m["text"]} for m in HISTORY],
        })
        self.assertNotIn(KEY.encode(), body)

    def test_echoed_key_is_redacted_even_across_multiple_events(self):
        adapter = self.adapter(Response(text("start ") + text(KEY[:7]) + text(KEY[7:-9]) +
                                        text(KEY[-9:] + " finish") + event("message_stop")))
        self.assertEqual("".join(self.result(adapter)), "start [redacted] finish")
        adapter = self.adapter(Response(text("ordinary partial: " + KEY[:6]) + event("message_stop")))
        self.assertEqual("".join(self.result(adapter)), "ordinary partial: " + KEY[:6])

    def test_action_needs_model_text_and_a_key_before_network(self):
        adapter = self.adapter()
        self.error("model_required", lambda: self.result(adapter, model=None))
        self.error("model_required", lambda: self.result(adapter, model="https://else.invalid"))
        for invalid in (
            [], [{"role": "system", "text": "never"}], [{"role": "assistant", "text": "never"}],
            [{"role": "user", "text": "a" * 131073}], [{"role": "user", "text": "\ud800"}],
            [{"role": "user", "text": f"accidental paste: {KEY}"}], [None],
        ):
            self.error("invalid_request", lambda: self.result(adapter, history=invalid))
        self.assertFalse(self.transport.requests)
        adapter = self.adapter(key=None)
        self.error("not_configured", lambda: self.result(adapter))
        self.error("not_configured", lambda: adapter.models(self.cancel))
        self.assertFalse(self.transport.requests)

    def test_error_status_no_body_or_redirect_no_retry(self):
        for status, error in [(302, "service_error"), (401, "authentication"), (404, "model_unavailable"),
                              (429, "rate_limited"), (529, "overloaded")]:
            with self.subTest(status=status):
                response = Response(KEY.encode(), status=status)
                adapter = self.adapter(response)
                with patch.object(response, "read") as read, patch.object(response, "readline") as readline:
                    self.error(error, lambda: self.result(adapter))
                self.assertEqual(len(self.transport.requests), 1)
                read.assert_not_called()
                readline.assert_not_called()
                self.assertTrue(response.closed)

    def test_stream_truncation_errors_and_size_limits_are_reported_safely(self):
        variants = [
            (text("partial"), "interrupted"),
            (event("message_stop"), "empty_response"),
            (event("error", error={"type": "overloaded_error", "message": KEY}), "overloaded"),
            (b"event: content_block_delta\ndata: " + b"a" * (128 * 1024) + b"\n\n", "response_too_large"),
            (text("a" * 80000) + text("b" * 80000) + event("message_stop"), "response_too_large"),
            (b"event: message_stop\ndata: {broken\n\n", "invalid_response"),
        ]
        for body, error in variants:
            with self.subTest(error=error):
                adapter = self.adapter(Response(body))
                self.error(error, lambda: self.result(adapter))
        adapter = self.adapter(Response({"unexpected": "json"}))
        self.error("invalid_response", lambda: self.result(adapter))

    def test_cancellation_before_request_and_during_stream(self):
        adapter = self.adapter()
        self.cancel.set()
        self.error("cancelled", lambda: self.result(adapter))
        self.error("cancelled", lambda: adapter.models(self.cancel))
        self.assertFalse(self.transport.requests)

        self.cancel.clear()
        response = Response(text("first") + text("never") + event("message_stop"))
        adapter = self.adapter(response)
        chunks = []

        def emit(chunk):
            chunks.append(chunk)
            self.cancel.set()

        self.error("cancelled", lambda: self.result(adapter, emit=emit))
        self.assertEqual(chunks, ["first"])
        self.assertTrue(response.closed)

    def test_default_transport_interrupts_a_blocked_body_and_only_dials_the_official_tls_host(self):
        client, provider = socket.socketpair()
        self.addCleanup(client.close)
        self.addCleanup(provider.close)
        response = event("message_start") + text("ready")
        calls, chunks = [], []
        emitted = Event()

        class DirectFixture(HTTPConnection):
            def __init__(self, host, *, timeout, context):
                calls.append((host, timeout, context))
                super().__init__(host, timeout=timeout)

            def connect(self):
                self.sock = client

        provider.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n"
                         + b"\r\n" + response)

        def emit(chunk):
            chunks.append(chunk)
            emitted.set()

        errors = []
        adapter = AnthropicAdapter(getenv=lambda name: KEY)

        def worker():
            try:
                adapter.stream(HISTORY, MODEL, emit, self.cancel)
            except AnthropicChatError as error:
                errors.append(error.code)

        with patch("chat_http.HTTPSConnection", DirectFixture):
            action = Thread(target=worker, daemon=True)
            action.start()
            try:
                self.assertTrue(emitted.wait(2))
                self.cancel.set()
                action.join(1)
                self.assertFalse(action.is_alive(), "blocked network read did not cancel")
            finally:
                self.cancel.set()
                provider.close()
                action.join(2)
        self.assertEqual(errors, ["cancelled"])
        self.assertEqual(chunks, ["ready"])
        self.assertEqual(len(calls), 1)
        host, timeout, context = calls[0]
        self.assertEqual(host, "api.anthropic.com")
        self.assertLessEqual(timeout, 20)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertIsNone(context.keylog_filename)


if __name__ == "__main__":
    unittest.main()
