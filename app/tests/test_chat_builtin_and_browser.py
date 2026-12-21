from __future__ import annotations

import http.server
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest

from agent_chat import ChatHub
from bridge import NativeFiles
from chat_browser import BrowserSession, find_browser_executable, validate_browser_url
from chat_builtin_skills import list_builtin_skills, load_builtin_skill
from chat_config import ChatConfig
from chat_openai import OpenAIAdapter
from chat_workspace import ChatWorkspace
from chat_workspace_run import WorkspaceRun
from chat_workspace_tools import flat_function_tools, validate_tool_args, workspace_tools
from main import ChromeApi, Dialogs


class _FakeAdapter(OpenAIAdapter):
    def __init__(self):
        self.calls = []

    def probe(self):
        return {"available": True, "detail": "ok"}

    def models(self, cancel=None):
        return [{"id": "mock-model", "label": "Mock"}]

    def stream(self, history, model, emit, cancel, **opts):
        self.calls.append((model, history))
        emit("ok")


class BuiltinSkillsAndBrowserTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.config_dir = self.root / "cfg"
        self.ws_dir = self.root / "work"
        self.ws_dir.mkdir(parents=True)
        dialogs = Dialogs(SimpleNamespace(FileDialog=SimpleNamespace(OPEN=1)))
        native = NativeFiles(dialogs, self.root / "prefs")
        self.adapter = _FakeAdapter()
        self.api = ChromeApi(native, lambda: True)
        hub = ChatHub(ChatConfig(self.config_dir), adapters={"openai": self.adapter})
        self.api._chat_hub = hub
        self.hub = hub
        self.addCleanup(self.api._close_services)

    def test_builtin_skills_list_and_separate_local_catalog(self):
        res = self.api.agent_chat_builtin_skills()
        self.assertTrue(res["ok"], res)
        labels = {row["label"]: row for row in res["data"]}
        for expected in (
            "browser",
            "debugger",
            "code-review",
            "verifier",
            "plan",
            "simplify",
            "frontend-design",
            "security-review",
        ):
            self.assertIn(expected, labels)
            self.assertTrue(labels[expected]["builtin"])
            self.assertNotIn("text", labels[expected])
            full = load_builtin_skill(labels[expected]["id"])
            self.assertIsNotNone(full)
            self.assertTrue(len(full["text"]) > 100)

        local = self.api.agent_chat_local_catalog()
        self.assertTrue(local["ok"], local)
        self.assertEqual(local["data"]["skills"], [])

    def test_hub_plan_allows_up_to_eight_builtin_skills_and_only_injects_selected(self):
        all_ids = [row["id"] for row in list_builtin_skills()]
        self.assertEqual(len(all_ids), 8)
        plan = self.hub.plan("openai", "mock-model", [{"role": "user", "text": "teste"}], all_ids)
        prompt = plan.history[-1]["text"]
        self.assertIn("Browser Automation", prompt)
        self.assertIn("Systematic Debugger", prompt)

        no_skill = self.hub.plan("openai", "mock-model", [{"role": "user", "text": "teste"}], [])
        self.assertEqual(no_skill.history[-1]["text"], "teste")

        with self.assertRaisesRegex(ValueError, "oito"):
            self.hub.plan("openai", "mock-model", [{"role": "user", "text": "teste"}], [*all_ids, "extra-9"])

    def test_workspace_browser_tool_schema_and_validation(self):
        ns_names = {tool["name"] for tool in workspace_tools()[0]["tools"]}
        flat_names = {tool["function"]["name"] for tool in flat_function_tools()}
        self.assertIn("browser", ns_names)
        self.assertIn("workspace__browser", flat_names)

        valid = validate_tool_args(
            "browser",
            {"action": "OPEN", "url": "http://127.0.0.1:3000", "selector": "", "value": ""},
        )
        self.assertEqual(valid["action"], "open")

        with self.assertRaises(ValueError):
            validate_tool_args("browser", {"action": "open", "url": "", "selector": "", "value": ""})
        with self.assertRaises(ValueError):
            validate_tool_args("browser", {"action": "click", "url": "", "selector": "", "value": ""})
        with self.assertRaises(ValueError):
            validate_tool_args("browser", {"action": "screenshot", "url": "", "selector": "", "value": "../escape.png"})
        with self.assertRaises(Exception):
            validate_browser_url("file:///C:/Windows/win.ini")
        with self.assertRaises(Exception):
            validate_browser_url("javascript:alert(1)")

    def test_workspace_browser_blocks_when_request_approval_denied(self):
        broker = ChatWorkspace(self.ws_dir)
        self.addCleanup(broker.close)
        run = WorkspaceRun(broker, "request", lambda: True)
        cancel = threading.Event()
        run.attach(cancel)
        denied = []

        def reject_once():
            for _ in range(50):
                snap = run.snapshot()
                if snap["pending"] is not None:
                    denied.append(snap["pending"]["action"])
                    run.decide(snap["pending"]["id"], False)
                    return
                threading.Event().wait(0.02)

        t = threading.Thread(target=reject_once, daemon=True)
        t.start()
        res = run.call("browser", {"action": "open", "url": "http://127.0.0.1:8080", "selector": "", "value": ""})
        t.join(timeout=2)
        self.assertEqual(denied, ["browser"])
        self.assertEqual(res["status"], "blocked")

    def test_live_headless_browser_cdp_session_and_workspace_tool(self):
        if find_browser_executable() is None:
            self.skipTest("No headless Chromium/Chrome/Edge executable installed.")

        html = (
            b"<!doctype html><html><head><title>Obscure Browser Test</title></head>"
            b"<body><h1>Ready</h1><input id='name' placeholder='Name'>"
            b"<button id='go' onclick=\"document.querySelector('h1').textContent='Hi '+"
            b"document.querySelector('#name').value\">Go</button></body></html>"
        )

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(html)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
        srv_thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        broker = ChatWorkspace(self.ws_dir, allow_pc=True)
        self.addCleanup(broker.close)
        run = WorkspaceRun(broker, "full_access", lambda: True)
        run.attach(threading.Event())
        self.addCleanup(run.close_runtime)

        opened = run.call("browser", {"action": "open", "url": f"http://127.0.0.1:{port}/", "selector": "", "value": ""})
        self.assertEqual(opened["status"], "complete", opened)
        self.assertEqual(opened["result"]["title"], "Obscure Browser Test")

        typed = run.call("browser", {"action": "type", "url": "", "selector": "#name", "value": "Obscure"})
        self.assertEqual(typed["status"], "complete", typed)

        clicked = run.call("browser", {"action": "click", "url": "", "selector": "#go", "value": ""})
        self.assertEqual(clicked["status"], "complete", clicked)
        self.assertIn("Hi Obscure", clicked["result"]["text"])

        evaluated = run.call("browser", {"action": "eval", "url": "", "selector": "", "value": "document.querySelector('h1').textContent"})
        self.assertEqual(evaluated["status"], "complete", evaluated)
        self.assertEqual(evaluated["result"]["value"], "Hi Obscure")

        shot = run.call("browser", {"action": "screenshot", "url": "", "selector": "", "value": "capture.png"})
        self.assertEqual(shot["status"], "complete", shot)
        shot_file = self.ws_dir / "capture.png"
        self.assertTrue(shot_file.is_file())
        self.assertEqual(shot_file.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

        closed = run.call("browser", {"action": "close", "url": "", "selector": "", "value": ""})
        self.assertEqual(closed["status"], "complete", closed)
        snap = run.snapshot()
        self.assertTrue(any(act["kind"] == "browser" and act["status"] == "done" for act in snap["activities"]))


if __name__ == "__main__":
    unittest.main()
