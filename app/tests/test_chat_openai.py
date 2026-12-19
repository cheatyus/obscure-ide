"""Offline tests: the only connection dependency is an in-memory HTTP fixture."""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import http.client
from io import BytesIO
import json
import os
import socket
import threading
import unittest
from unittest.mock import patch

from chat_openai import OpenAIAdapter


_KEY = "sk-fake-fixture-do-not-use-test-value"
_MODEL = "gpt-6.3-astra"
_HISTORY = [{"role":"user", "text":"Pergunta de teste"}]


def events(*rows):
    return b"".join(b"event: " + row["type"].encode() + b"\ndata: " +
                    json.dumps(row, ensure_ascii=False).encode() + b"\n\n" for row in rows)


class FakeResponse(BytesIO):
    def __init__(self, data, *, type="text/event-stream", status=200):
        super().__init__(data)
        self.type, self.status = type, status

    def getheader(self, header, fallback=None):
        return self.type if header.casefold()=="content-type" else fallback


class OpenAIChatTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"OPENAI_API_KEY": _KEY, "HTTPS_PROXY": "http://not-used.invalid",
                                      "OPENAI_BASE_URL": "https://not-used.invalid"}, clear=True)
        self.addCleanup(env.stop)
        env.start()
        self.provided = deque()
        self.calls = []
        self.responses = []
        self.requests = []
        self.cancel = threading.Event()

        @contextmanager
        def transport(host, method, path, headers, body, cancel, deadline, **options):
            self.calls.append((host, options))
            with self.provided.popleft() as response:
                self.requests.append((method, path, body, headers))
                self.responses.append(response)
                yield response

        self.adapter = OpenAIAdapter(transport=transport)

    def response(self, *rows, **options):
        self.provided.append(FakeResponse(events(*rows), **options))

    def test_probe_and_invalid_key_never_connect_or_expose_credential(self):
        self.assertTrue(self.adapter.probe()["available"])
        self.assertNotIn(_KEY,repr(self.adapter.probe()))
        os.environ["OPENAI_API_KEY"] = "invalid\r\nX-Other: bad"
        self.assertFalse(self.adapter.probe()["available"])
        self.assertNotIn("X-Other",repr(self.adapter.probe()))
        with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
            self.adapter.models(self.cancel)
        self.assertEqual(self.calls, [])

    def test_models_authenticated_official_origin_filtered_without_owner_details(self):
        raw = {"data":[{"id":_MODEL,"owned_by":"should not be returned"},
                       {"id":"gpt-6-luna"},{"id":"gpt-5.6-cyber"},{"id":"gpt-4o-audio-preview"},
                       {"id":"gpt-image-2.6"},{"id":"gpt-4o-search-preview"},
                       {"id":"gpt-realtime"},{"id":"text-embedding-3-small"},{"id":_MODEL},None]}
        self.provided.append(FakeResponse(json.dumps(raw).encode(), type="application/json; charset=utf-8"))
        self.assertEqual(self.adapter.models(self.cancel), [{"id":"gpt-6-luna","label":"gpt-6-luna"},
                                                           {"id":_MODEL,"label":_MODEL}])
        self.assertEqual(self.calls[0], ("api.openai.com", {"io_timeout": 18}))
        self.assertEqual(self.requests, [("GET","/v1/models",None,
            {"Authorization":"Bearer "+_KEY,"Accept":"application/json","Accept-Encoding":"identity"})])
        self.assertTrue(self.responses[0].closed)

    def test_stream_only_emits_text_or_visible_refusal_and_sends_no_tools_or_store(self):
        self.response({"type":"response.created"},
                      {"type":"response.output_item.added","item":{"type":"reasoning"}},
                      {"type":"response.reasoning_text.delta","delta":"private paragraph"},
                      {"type":"response.output_text.delta","delta":"Olá "},
                      {"type":"response.refusal.delta","delta":"informe só texto"},
                      {"type":"response.completed"})
        output = []
        self.adapter.stream([{"role":"assistant","text":"Olá","file_path":"irrelevant/private"},
                             {"role":"user","text":"Dados para a conversa","metadata":{"token":"never send"}}],
                            _MODEL, output.append, self.cancel)
        self.assertEqual(output, ["Olá ","informe só texto"])
        method,path,body,headers=self.requests[0]
        self.assertEqual((method,path,headers["Accept"]), ("POST","/v1/responses","text/event-stream"))
        sent=json.loads(body)
        self.assertEqual(sent["input"], [{"role":"assistant","content":"Olá"},
                                       {"role":"user","content":"Dados para a conversa"}])
        self.assertEqual(sent["model"],_MODEL)
        self.assertEqual(sent["tools"],[])
        self.assertIs(sent["store"],False)
        self.assertIs(sent["stream"],True)
        self.assertNotIn("private",repr(sent))
        self.assertNotIn("never send",repr(sent))

    def test_default_uses_only_a_discovered_economical_model(self):
        self.provided.append(FakeResponse(b'{"data":[{"id":"gpt-6-luna"},{"id":"gpt-6.3-astra"}]}',
                                          type="application/json"))
        self.response({"type":"response.output_text.delta","delta":"ok"},{"type":"response.completed"})
        output=[]
        self.adapter.stream(_HISTORY,None,output.append,self.cancel)
        self.assertEqual(output,["ok"])
        self.assertEqual(json.loads(self.requests[1][2])["model"],"gpt-6-luna")

    def test_unexpected_tool_item_and_http_error_do_not_leak_or_retry(self):
        self.response({"type":"response.output_item.added",
                       "item":{"type":"function_call","arguments":"secret tool input"}},
                      {"type":"response.completed"})
        output=[]
        with self.assertRaisesRegex(ValueError, "não executa ferramentas") as rejected:
            self.adapter.stream(_HISTORY,_MODEL,output.append,self.cancel)
        self.assertNotIn("secret",str(rejected.exception))
        self.assertEqual(output,[])
        for status in (302,401,403,404,429,502):
            with self.subTest(status=status):
                self.provided.append(FakeResponse(b'{"error":"sensitive server response"}',status=status))
                count=len(self.calls)
                with self.assertRaises(ValueError) as problem:
                    self.adapter.stream(_HISTORY,_MODEL,output.append,self.cancel)
                self.assertNotIn("sensitive",str(problem.exception))
                self.assertNotIn(_KEY,str(problem.exception))
                self.assertEqual(len(self.calls)-count,1)
                self.assertTrue(self.responses[-1].closed)

    def test_cancel_no_request_or_more_output(self):
        self.cancel.set()
        self.assertEqual(self.adapter.models(self.cancel),[])
        self.adapter.stream(_HISTORY,_MODEL,lambda _:self.fail("emitted on cancel"), self.cancel)
        self.assertFalse(self.calls)
        self.cancel.clear()
        self.response({"type":"response.output_text.delta","delta":"one"},
                      {"type":"response.output_text.delta","delta":"two"},
                      {"type":"response.completed"})
        output=[]
        def on_text(text):
            output.append(text)
            self.cancel.set()
        self.adapter.stream(_HISTORY,_MODEL,on_text,self.cancel)
        self.assertEqual(output,["one"])
        self.assertTrue(self.responses[0].closed)

    def socket_transport(self, wire):
        # Real sockets and stdlib HTTP framing; no outbound connection or
        # dependency on a provider. Force the same socket ownership path as HTTPS.
        client, peer = socket.socketpair()
        self.addCleanup(client.close)
        self.addCleanup(peer.close)
        contexts = []

        class DirectFixture(http.client.HTTPConnection):
            def __init__(self, host, *, timeout, context):
                super().__init__(host, timeout=timeout)
                contexts.append(context)

            def connect(self):
                self.sock = client

        factory = patch("chat_http.HTTPSConnection", DirectFixture)
        self.addCleanup(factory.stop)
        factory.start()
        peer.sendall(wire)
        return client, peer, contexts

    @staticmethod
    def http_chunk(body):
        return f"{len(body):x}\r\n".encode() + body + b"\r\n"

    def test_cancel_during_sse_with_unresponsive_owned_socket_and_no_shutdown(self):
        first = self.http_chunk(events({"type": "response.output_text.delta", "delta": "already shown"}))
        # Include a second partial HTTP chunk and keep the producing peer open.
        header = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
        client, peer, contexts = self.socket_transport(header + first + b"f\r\ndata:")
        delivered = threading.Event()
        output, issues = [], []

        def on_text(delta):
            output.append(delta)
            delivered.set()

        def work():
            try:
                OpenAIAdapter().stream(_HISTORY, _MODEL, on_text, self.cancel)
            except BaseException as error:
                issues.append(error)

        # Winsock may report shutdown success without waking another blocked
        # reader. Do not let simulated shutdown or server disconnect rescue it.
        with patch.object(socket.socket, "shutdown") as shutdown:
            worker = threading.Thread(target=work, daemon=True)
            worker.start()
            try:
                self.assertTrue(delivered.wait(2), issues)
                worker.join(0.15)
                self.assertTrue(worker.is_alive())
                self.cancel.set()
                worker.join(1)
                self.assertFalse(worker.is_alive())
                shutdown.assert_not_called()
                self.assertGreaterEqual(peer.fileno(), 0)
            finally:
                self.cancel.set()
                peer.close()
                worker.join(2)

        self.assertEqual(output, ["already shown"])
        self.assertEqual(issues, [])
        self.assertEqual(client.fileno(), -1)
        self.assertTrue(contexts[0].check_hostname)
        self.assertIsNone(contexts[0].keylog_filename)

    def test_socket_polls_preserve_partial_http_and_sse_utf8_boundaries(self):
        header = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
        body = self.http_chunk(events({"type": "response.output_text.delta", "delta": "Olá"},
                                      {"type": "response.completed"})) + b"0\r\n\r\n"
        split = body.index("á".encode()) + 1
        _, peer, _ = self.socket_transport(header + body[:split])
        output, issues = [], []

        def work():
            try:
                OpenAIAdapter().stream(_HISTORY, _MODEL, output.append, self.cancel)
            except BaseException as error:
                issues.append(error)

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        try:
            worker.join(0.25)  # More than two transport poll intervals.
            self.assertTrue(worker.is_alive(), issues)
            self.assertEqual(output, [])
            peer.sendall(body[split:])
            worker.join(2)
            self.assertFalse(worker.is_alive())
        finally:
            self.cancel.set()
            peer.close()
            worker.join(2)
        self.assertEqual(issues, [])
        self.assertEqual(output, ["Olá"])

    def test_partial_and_invalid_frames_fail_without_claiming_completion(self):
        good = {"type":"response.output_text.delta","delta":"already streamed"}
        malformed = [
            events(good) + b"data: [DONE]\n\n",
            b"event: response.completed\ndata: {\"type\":\"different\"}\n\n",
            b"data: " + b"x" * (300 * 1024) + b"\n\n",
            b"data: {\"type\":\"response.completed\"}",
        ]
        for data in malformed:
            with self.subTest(data=data[:60]):
                self.provided.append(FakeResponse(data))
                with self.assertRaisesRegex(ValueError,"resposta inválida"):
                    self.adapter.stream(_HISTORY,_MODEL,lambda _:None,self.cancel)
        data=b": heartbeat\n\n" + b"event: response.output_text.delta\ndata: {\"type\":\"response.output_text.delta\",\ndata: \"delta\":\"ok\"}\n\n" + events({"type":"response.completed"})
        self.provided.append(FakeResponse(data))
        output=[]
        self.adapter.stream(_HISTORY,_MODEL,output.append,self.cancel)
        self.assertEqual(output,["ok"])

    def test_reject_nontext_history_and_unlisted_family_before_sending(self):
        for history in ([], [{"role":"system","text":"inject metadata"}],
                        [{"role":"assistant","text":"no user turn"}],
                        [{"role":"user","text":"a" * (70 * 1024)}],
                        [{"role":"user","text":["link to credentials"]}]):
            with self.subTest(history=str(history)[:80]), self.assertRaises(ValueError):
                self.adapter.stream(history,_MODEL,lambda _:None,self.cancel)
        with self.assertRaisesRegex(ValueError,"modelo de texto"):
            self.adapter.stream(_HISTORY,"gpt-image-2",lambda _:None,self.cancel)
        self.assertFalse(self.calls)
