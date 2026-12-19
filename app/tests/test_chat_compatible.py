from contextlib import contextmanager
import http.client
import json
import socket
import ssl
import threading
import unittest
from unittest.mock import Mock, patch

import chat_compatible as chat
from chat_http import use_chat_connection

_REAL_HTTP = http.client.HTTPConnection


class Response:
    def __init__(self, chunks=(), *, mime="application/json", status=200, extra=None):
        self.chunks = list(chunks)
        self.status = status
        self.headers = {"Content-Type": mime, **(extra or {})}
        self.closed = False
        self.reads = 0

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read1(self, n):
        self.reads += 1
        if not self.chunks:
            return b""
        data = self.chunks.pop(0)
        if isinstance(data, Exception):
            raise data
        if len(data) > n:
            self.chunks.insert(0, data[n:])
        return data[:n]

    def close(self):
        self.closed = True


class Connection:
    def __init__(self, response, request_error=None):
        self.response, self.error = response, request_error
        self.calls = []
        self.closed = False

    def request(self, method, path, *, body, headers):
        self.calls.append((method, path, body, headers))
        if self.error is not None:
            raise self.error

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


def delta(text=None, *, finish=None, **extra):
    message = {"role": "assistant", **extra}
    if text is not None:
        message["content"] = text
    return json.dumps({"choices": [{"delta": message, "finish_reason": finish}]},
                      ensure_ascii=False).encode()


def event(content, sep=b"\n"):
    return b"data: " + content + sep + sep


HISTORY = [{"role": "user", "text": "Olá"}, {"role": "assistant", "text": "Pode falar."},
           {"role": "user", "text": "Responda."}]


class CompatibleChatTests(unittest.TestCase):
    def setUp(self):
        # A test must opt into a mock connection; none can dial an endpoint.
        self.https = patch.object(http.client, "HTTPSConnection",
                                  side_effect=AssertionError("No network in tests")).start()
        self.http = patch.object(http.client, "HTTPConnection",
                                 side_effect=AssertionError("No network in tests")).start()
        @contextmanager
        def fixture_connection(conn,method,path,headers,body,cancel,deadline,*,io_timeout):
            try:
                conn.request(method,path,body=body,headers=headers)
                response=conn.getresponse()
                try:
                    yield response
                finally:
                    response.close()
            finally:
                conn.close()
        patch.object(chat,"use_chat_connection",side_effect=fixture_connection).start()
        self.addCleanup(patch.stopall)

    def client(self, response, secret_provider=None):
        client = chat.CompatibleChat("https://fixture.invalid/openai/v1/", secret_provider)
        fake = Connection(response)
        client._connection = Mock(return_value=fake)
        return client, fake

    def check_closed(self, fake):
        self.assertTrue(fake.closed)
        self.assertTrue(fake.response.closed)

    def test_canonical_url_keeps_config_origin_and_secure_endpoint_base(self):
        self.assertEqual(chat.validate_base_url("HTTPS://API.Example.test:443/api/v1/"),
                         "https://api.example.test/api/v1")
        self.assertEqual(chat.validate_base_url("http://localhost:11434/v1/"),
                         "http://localhost:11434/v1")
        self.assertEqual(chat.validate_base_url("http://127.0.0.42:9999/v1"),
                         "http://127.0.0.42:9999/v1")
        self.assertEqual(chat.validate_base_url("http://[0:0:0:0:0:0:0:1]:5000/v1"),
                         "http://[::1]:5000/v1")
        self.assertEqual(chat.validate_base_url("https://example.test/"), "https://example.test")
        self.https.assert_not_called()
        self.http.assert_not_called()

    def test_validation_rejects_non_endpoint_or_credentials_without_echo(self):
        for url in (
            "sk-test-fixture-only", "Bearer sk-test-fixture-only",
            "OpenAI-compatible base URL: https://fixture.invalid/v1",
            "https://name:sk-test-fixture-only@fixture.invalid/v1", "https://fixture.invalid?",
            "https://fixture.invalid/#", "https://fixture.invalid/v1?key=sk-test-fixture-only",
            "https://fixture.invalid/sk-test-fixture-only/v1",
            "https://fixture.invalid/coa_fixture-token/v1",
            "https://fixture.invalid/v1/models", "https://fixture.invalid/v1/chat/completions",
            "https://fixture.invalid/../chat", "https://fixture.invalid/v1/%2fchat",
            "https://fixture.invalid/v1//", "https://fixture.invalid:/v1", "https:///v1",
            "https://[::1]other/v1", "https://fixture.invalid:00000", "https://fixture.invalid:65536",
            "http://localhost.attacker.invalid/v1", "http://192.168.1.2/v1",
            "http://127.1/v1", "http://[::ffff:127.0.0.1]/v1",
            "file:///tmp/fixture", "ftp://fixture.invalid/v1", "https://fixture.invalid/\r\nfoo",
            "https://fixture.invalid\\other", "https://fixture.invalid\u200b/v1",
        ):
            with self.subTest(url=url), self.assertRaises(chat.CompatibleChatError) as cm:
                chat.validate_base_url(url)
            self.assertEqual(cm.exception.code, "url")
            self.assertNotIn(url, str(cm.exception))
            self.assertNotIn("test-fixture-only", str(cm.exception))

    def test_tls_validates_host_and_localhost_is_pinned_without_proxy(self):
        secure = Connection(Response([b'{"data":[]}']))
        local = Connection(Response([b'{"data":[]}']))
        self.https.side_effect, self.http.side_effect = None, None
        self.https.return_value, self.http.return_value = secure, local
        local_api = chat.CompatibleChat("http://localhost:1234/v1", lambda: "fixture-only-key")
        self.https.assert_not_called()
        self.http.assert_not_called()
        self.assertEqual(local_api.models(), [])
        self.http.assert_called_once()
        args, opts = self.http.call_args
        self.assertEqual(args, ("127.0.0.1", 1234))
        self.assertIn("timeout", opts)
        self.assertEqual(local.calls[0][3]["Host"], "localhost:1234")
        self.assertEqual(local.calls[0][3]["Authorization"], "Bearer fixture-only-key")
        self.assertEqual(chat.CompatibleChat("https://fixture.invalid/v1").models(), [])
        self.https.assert_called_once()
        args, opts = self.https.call_args
        self.assertEqual(args, ("fixture.invalid", None))
        self.assertEqual(opts["context"].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(opts["context"].check_hostname)
        self.assertIsNone(opts["context"].keylog_filename)
        self.check_closed(secure)
        self.check_closed(local)

    def test_models_network_explicit_deduplicates_actual_valid_ids(self):
        body = {"data": [{"id": "real/model-X7"}, {"id": "other:20b"},
                         {"id": "real/model-X7"}, {"id": "bad id"}, {"id": None}, None]}
        secret = Mock(return_value="fixture-only-key")
        api, conn = self.client(Response([json.dumps(body).encode()]), secret)
        secret.assert_not_called()
        self.assertEqual(api.models(threading.Event()),
                         [{"id": "real/model-X7", "label": "real/model-X7"},
                          {"id": "other:20b", "label": "other:20b"}])
        secret.assert_called_once_with()
        self.assertEqual(conn.calls,
                         [("GET", "/openai/v1/models", None,
                           {"Accept": "application/json", "Accept-Encoding": "identity",
                            "Authorization": "Bearer fixture-only-key"})])
        self.check_closed(conn)

    def test_probe_missing_models_distinguishes_manual_model_and_auth(self):
        no_list, n = self.client(Response([b"UPSTREAM SECRET"], status=404))
        self.assertTrue(no_list.probe()["available"])
        self.assertIn("manualmente", no_list.probe()["detail"])
        self.assertEqual(n.response.reads, 0)
        auth, a = self.client(Response([b"UPSTREAM SECRET"], status=401))
        self.assertEqual(auth.probe(), {"available": False, "detail": "A API não aceitou a autenticação."})
        self.assertEqual(a.response.reads, 0)

    def test_real_sse_framing_splits_unicode_filters_tool_metadata(self):
        raw = (b"\xef\xbb\xbf: keepalive\r\n\r\n"
               + event(delta("Ola ")) + event(delta("☕"), b"\r\n")
               + event(delta(tool_calls=[{"function": {"name": "tool-fixture", "arguments": "{hidden}"}}]), b"\r")
               + b"data: {\"choices\":\r\ndata: []}\r\n\r\n"
               + event(delta("fim", finish="stop")) + event(b"[DONE]"))
        api, conn = self.client(Response([raw[i:i+2] for i in range(0, len(raw), 2)], mime="text/event-stream; charset=utf-8"))
        chunks = []
        self.assertIsNone(api.stream(HISTORY, "@cf/provider/chosen:v2", chunks.append, threading.Event()))
        self.assertEqual(chunks, ["Ola ", "☕", "fim"])
        method, path, body, headers = conn.calls[0]
        self.assertEqual((method, path), ("POST", "/openai/v1/chat/completions"))
        self.assertEqual(json.loads(body), {"model": "@cf/provider/chosen:v2", "stream": True, "messages": [
            {"role": entry["role"], "content": entry["text"]} for entry in HISTORY]})
        self.assertNotIn("Authorization", headers)
        self.check_closed(conn)

    def test_optional_valid_json_response_emits_existing_content_only(self):
        payload = {"choices": [{"message": {"content": "Resposta textual"}}]}
        api, conn = self.client(Response([json.dumps(payload).encode()]))
        out = []
        api.stream(HISTORY, "chosen", out.append)
        self.assertEqual(out, ["Resposta textual"])
        self.check_closed(conn)

    def test_cancellation_has_no_network_before_start_and_closes_during_stream(self):
        cancel = threading.Event()
        cancel.set()
        key = Mock(return_value="fixture-only-key")
        api, conn = self.client(Response([], mime="text/event-stream"), key)
        with self.assertRaises(chat.CompatibleChatCancelled):
            api.stream(HISTORY, "real-model", lambda _: self.fail(), cancel)
        key.assert_not_called()
        api._connection.assert_not_called()
        with self.assertRaises(chat.CompatibleChatCancelled):
            api.models(cancel)
        api, conn = self.client(Response([event(delta("one")), event(delta("two")), event(b"[DONE]")],
                                         mime="text/event-stream"))
        cancel.clear()
        output = []
        def emit(text):
            output.append(text)
            cancel.set()
        with self.assertRaises(chat.CompatibleChatCancelled):
            api.stream(HISTORY, "model", emit, cancel)
        self.assertEqual(output, ["one"])
        self.assertEqual(conn.response.reads, 1)
        self.check_closed(conn)

    def test_stop_interrupts_a_real_stalled_socket_without_shutdown(self):
        client, peer = socket.socketpair()
        self.addCleanup(client.close)
        self.addCleanup(peer.close)
        cancel, first = threading.Event(), threading.Event()
        chunks, errors = [], []

        class RealSocketFixture(_REAL_HTTP):
            def connect(self):
                self.sock = client

        row = event(delta("ready"))
        peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n" + row)

        def emit(text):
            chunks.append(text)
            first.set()

        api = chat.CompatibleChat("http://127.0.0.1:9999/v1")

        def run():
            try:
                api.stream(HISTORY, "fixture-model", emit, cancel)
            except chat.CompatibleChatError as error:
                errors.append(error.code)

        with patch.object(chat,"use_chat_connection",side_effect=use_chat_connection), \
             patch.object(api,"_connection",return_value=RealSocketFixture("127.0.0.1",timeout=10)):
            thread=threading.Thread(target=run,daemon=True)
            thread.start()
            try:
                self.assertTrue(first.wait(2))
                cancel.set()
                thread.join(1)
                self.assertFalse(thread.is_alive(), "silent connection did not cancel")
            finally:
                cancel.set()
                peer.close()
                thread.join(2)
        self.assertEqual(chunks,["ready"])
        self.assertEqual(errors,["cancelled"])

    def test_redirect_or_upstream_error_never_exposes_body_or_follows(self):
        for status, code in [(301, "redirect"), (307, "redirect"), (400, "service"),
                             (401, "auth"), (429, "rate"), (503, "service")]:
            with self.subTest(status=status):
                api, conn = self.client(Response([b"private input and key fixture-only-key"],
                    status=status, extra={"Location": "https://elsewhere.invalid/"}), lambda: "fixture-only-key")
                with self.assertRaises(chat.CompatibleChatError) as cm:
                    api.stream(HISTORY, "trusted-model", lambda _: self.fail())
                self.assertEqual(cm.exception.code, code)
                self.assertNotIn("fixture-only-key", str(cm.exception))
                self.assertNotIn("elsewhere", str(cm.exception))
                self.assertEqual(conn.response.reads, 0)
                api._connection.assert_called_once_with()
                self.check_closed(conn)

    def test_bad_secret_validates_first_and_non_standard_headers_unavailable(self):
        for secret in ("Bearer plain-value", "x\r\nX-Extra: nope", False):
            api, _ = self.client(Response(), lambda: secret)
            with self.assertRaises(chat.CompatibleChatError) as cm:
                api.models()
            self.assertEqual(cm.exception.code, "credential")
            api._connection.assert_not_called()
        def locked():
            raise RuntimeError("private-storage-path and fixture-key")
        api, _ = self.client(Response(), locked)
        with self.assertRaises(chat.CompatibleChatError) as cm:
            api.models()
        self.assertNotIn("fixture-key", str(cm.exception))

    def test_byte_budget_rejects_high_multibyte_history_without_sending(self):
        api, _ = self.client(Response())
        with patch.object(chat, "_MAX_REQUEST_BYTES", 50):
            with self.assertRaises(chat.CompatibleChatError) as cm:
                api.stream([{"role": "user", "text": "🎛" * 20}], "model", lambda _: self.fail())
        self.assertEqual(cm.exception.code, "history")
        api._connection.assert_not_called()

    def test_sse_finish_marker_closes_even_if_endpoint_keeps_connection_open(self):
        raw = [event(delta("done", finish="stop")), TimeoutError("slow upstream")]
        api, conn = self.client(Response(raw, mime="text/event-stream"))
        out = []
        api.stream(HISTORY, "model", out.append)
        self.assertEqual(out, ["done"])
        self.assertEqual(conn.response.reads, 1)
        self.check_closed(conn)

    def test_model_and_history_required_without_converting_tools_or_secrets(self):
        for history, model, code in (
            (HISTORY, None, "model"), (HISTORY, "", "model"), (HISTORY, "model\n", "model"),
            ([{"role": "tool", "text": "attempt"}], "model", "history"),
            ([{"role": "user", "text": "\ud800"}], "model", "history"),
            ([{"role": "assistant", "text": "no user"}], "model", "history"),
        ):
            api, _ = self.client(Response())
            with self.assertRaises(chat.CompatibleChatError) as cm:
                api.stream(history, model, lambda _: self.fail())
            self.assertEqual(cm.exception.code, code)
            api._connection.assert_not_called()

    def test_stream_limited_and_early_close(self):
        for setting, limit, raw in [
            ("_MAX_RESPONSE_BYTES", 70, [b"X" * 85]),
            ("_MAX_EVENT_BYTES", 40, [event(delta("x" * 43))]),
            ("_MAX_OUTPUT_BYTES", 3, [event(delta("abcd")), event(b"[DONE]")]),
        ]:
            with self.subTest(setting=setting), patch.object(chat, setting, limit):
                api, conn = self.client(Response(raw, mime="text/event-stream"))
                with self.assertRaises(chat.CompatibleChatError) as cm:
                    api.stream(HISTORY, "model", lambda _: self.fail())
                self.assertEqual(cm.exception.code, "limited")
                self.check_closed(conn)

    def test_incomplete_and_tool_only_never_report_success(self):
        for chunks, code, expected in (
            ([event(delta("part")), b"data: [DONE]"], "incomplete", ["part"]),
            ([event(delta(tool_calls=[{"opaque": "private"}])), event(b"[DONE]")], "empty", []),
            ([event(b'{"error":{"message":"secret contents"}}')], "response", []),
            ([b"data: {bad json}\n\n"], "response", []),
        ):
            with self.subTest(code=code):
                api, conn = self.client(Response(chunks, mime="text/event-stream"))
                out = []
                with self.assertRaises(chat.CompatibleChatError) as cm:
                    api.stream(HISTORY, "model", out.append)
                self.assertEqual(cm.exception.code, code)
                self.assertNotIn("secret contents", str(cm.exception))
                self.assertEqual(out, expected)
                self.check_closed(conn)

    def test_read_timeout_and_unsupported_content_encoding_sanitized(self):
        timeout, conn = self.client(Response([TimeoutError("DNS name or secret")], mime="text/event-stream"))
        with self.assertRaises(chat.CompatibleChatError) as cm:
            timeout.stream(HISTORY, "model", lambda _: self.fail())
        self.assertEqual(cm.exception.code, "timeout")
        self.assertNotIn("secret", str(cm.exception))
        self.check_closed(conn)
        zipped, conn = self.client(Response([b"opaque"], extra={"Content-Encoding": "gzip"}))
        with self.assertRaises(chat.CompatibleChatError) as cm:
            zipped.models()
        self.assertEqual(cm.exception.code, "response")
        self.assertEqual(conn.response.reads, 0)
        self.check_closed(conn)


if __name__ == "__main__":
    unittest.main()
