"""Offline tests for the official Codex CLI app-server adapter and ChatHub integration."""
from pathlib import Path
import tempfile
import threading
import time
import unittest

from agent_chat import ChatHub
from agent_chat_services import AgentChatServices
from chat_codex import CodexAdapter, CodexError, _parse_codex_rate_limits
from chat_config import ChatConfig


class FakeCodexProcess:
    def __init__(self, script):
        self.script = script
        self.calls = []
        self.notifications = []
        self.replies = []
        self.closed = False

    def request(
        self,
        method,
        params=None,
        *,
        cancel=None,
        timeout=45.0,
        on_notify=None,
        on_server_request=None,
    ):
        self.calls.append((method, params))
        return self.script(
            method,
            params,
            on_notify=on_notify,
            on_server_request=on_server_request,
            cancel=cancel,
            replies=self.replies,
        )

    def pump(
        self,
        until,
        *,
        cancel=None,
        timeout=600.0,
        on_notify=None,
        on_server_request=None,
    ):
        return self.script(
            "__pump__",
            {"until": until},
            on_notify=on_notify,
            on_server_request=on_server_request,
            cancel=cancel,
            replies=self.replies,
        )

    def notify(self, method, params=None):
        self.notifications.append((method, params))

    def close(self):
        self.closed = True


class CodexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = ChatConfig(Path(tmp.name) / ".obscurecode")

    def test_cold_probe_never_spawns_process_when_disconnected(self):
        spawned = []
        adapter = CodexAdapter(
            self.config,
            which=lambda: "codex.exe",
            process_factory=lambda *a, **kw: spawned.append((a, kw)) or FakeCodexProcess(lambda *_, **__: {}),
        )
        self.assertEqual(adapter.status(), {"installed": True, "connected": False, "connecting": False})
        self.assertFalse(adapter.probe()["available"])
        self.assertFalse(self.config.path.exists())
        self.assertEqual(spawned, [])

        missing = CodexAdapter(self.config, which=lambda: None)
        self.assertFalse(missing.status()["installed"])
        with self.assertRaises(CodexError) as ctx:
            missing.connect()
        self.assertEqual(ctx.exception.code, "codex_cli_missing")

    def test_connect_via_chatgpt_browser_lists_models_and_disconnects(self):
        opened_urls = []
        state = {"authed": False, "logged_out": False}

        def script(method, params, *, on_notify=None, on_server_request=None, cancel=None, replies=None):
            if method == "initialize":
                return {"userAgent": "codex_cli_rs/0.179.0"}
            if method == "account/read":
                return {"account": {"type": "chatgpt", "planType": "plus"} if state["authed"] else None}
            if method == "account/login/start":
                self.assertEqual(params["type"], "chatgpt")
                return {"type": "chatgpt", "loginId": "login-1", "authUrl": "https://auth.openai.com/oauth/fake"}
            if method == "__pump__":
                state["authed"] = True
                if on_notify:
                    on_notify("account/login/completed", {"loginId": "login-1", "success": True, "error": None})
                return {}
            if method == "model/list":
                return {
                    "data": [
                        {
                            "id": "gpt-6.3-astra",
                            "model": "gpt-6.3-astra",
                            "displayName": "GPT-6.3-Astra",
                            "hidden": False,
                            "isDefault": True,
                            "defaultReasoningEffort": "medium",
                            "supportedReasoningEfforts": [
                                {"reasoningEffort": "low", "description": "Fast"},
                                {"reasoningEffort": "medium", "description": "Balanced"},
                                {"reasoningEffort": "high", "description": "Deep"},
                                {"reasoningEffort": "xhigh", "description": "Extra"},
                                {"reasoningEffort": "ultra", "description": "Ultra"},
                                {"reasoningEffort": "persistent", "description": "Persistent"},
                            ],
                            "serviceTiers": [
                                {"id": "priority", "name": "Fast", "description": "2x speed, increased usage"}
                            ],
                        },
                        {
                            "id": "hidden-model",
                            "model": "hidden-model",
                            "displayName": "Hidden",
                            "hidden": True,
                        },
                    ]
                }
            if method == "account/rateLimits/read":
                return {
                    "rateLimits": {
                        "limitId": "codex",
                        "planType": "plus",
                        "primary": {"usedPercent": 12, "windowDurationMins": 300, "resetsAt": 1800003600},
                        "secondary": {"usedPercent": 4, "windowDurationMins": 10080, "resetsAt": 1800500000},
                    }
                }
            if method == "account/logout":
                state["logged_out"] = True
                state["authed"] = False
                return {}
            return {}

        adapter = CodexAdapter(
            self.config,
            which=lambda: "codex.exe",
            process_factory=lambda binary, cwd: FakeCodexProcess(script),
            open_browser=opened_urls.append,
        )
        st = adapter.connect()
        self.assertTrue(st["connected"])
        self.assertFalse(st["connecting"])
        self.assertEqual(opened_urls, ["https://auth.openai.com/oauth/fake"])

        models = adapter.models(threading.Event())
        self.assertEqual(len(models), 1)
        m = models[0]
        self.assertEqual(m["id"], "gpt-6.3-astra")
        self.assertEqual(m["reasoningEfforts"], ["low", "medium", "high", "xhigh", "ultra", "persistent"])
        self.assertTrue(m["supportsFast"])
        self.assertEqual(m["fastMultiplier"], "2x")

        st2 = adapter.disconnect()
        self.assertFalse(st2["connected"])
        self.assertTrue(state["logged_out"])

    def test_usage_returns_plus_5h_weekly_and_pro_weekly_only(self):
        plus = _parse_codex_rate_limits({
            "rateLimits": {
                "limitId": "codex",
                "planType": "plus",
                "primary": {"usedPercent": 22.5, "windowDurationMins": 300, "resetsAt": 1800003600},
                "secondary": {"usedPercent": 10.0, "windowDurationMins": 10080, "resetsAt": 1800604800},
            },
            "rateLimitsByLimitId": {
                "codex": {
                    "limitId": "codex",
                    "planType": "plus",
                    "primary": {"usedPercent": 22.5, "windowDurationMins": 300, "resetsAt": 1800003600},
                    "secondary": {"usedPercent": 10.0, "windowDurationMins": 10080, "resetsAt": 1800604800},
                }
            },
        })
        self.assertTrue(plus["supported"])
        self.assertEqual(plus["planType"], "plus")
        self.assertEqual(len(plus["groups"]), 1)
        wins = {w["window"]: w for w in plus["windows"]}
        self.assertEqual(wins["5h"]["remainingPercent"], 77.5)
        self.assertEqual(wins["weekly"]["remainingPercent"], 90.0)
        self.assertTrue(wins["5h"]["resetAt"].endswith("Z"))

        weekly_only = _parse_codex_rate_limits({
            "rateLimits": {
                "limitId": "codex",
                "planType": "pro",
                "primary": None,
                "secondary": {"usedPercent": 35, "windowDurationMins": 10080, "resetsAt": 1800604800},
            }
        })
        self.assertTrue(weekly_only["supported"])
        self.assertEqual(weekly_only["planType"], "pro")
        self.assertEqual([w["window"] for w in weekly_only["windows"]], ["weekly"])
        self.assertEqual(weekly_only["windows"][0]["remainingPercent"], 65.0)

    def test_stream_approvals_telemetry_and_hub_integration(self):
        self.config.set_codex_connected(True)
        seen_turns = []

        def script(method, params, *, on_notify=None, on_server_request=None, cancel=None, replies=None):
            if method == "initialize":
                return {"userAgent": "codex_cli_rs/0.179.0"}
            if method == "account/read":
                return {"account": {"type": "chatgpt", "planType": "plus"}}
            if method == "model/list":
                return {
                    "data": [
                        {
                            "id": "gpt-6.3-astra",
                            "model": "gpt-6.3-astra",
                            "displayName": "GPT-6.3-Astra",
                            "defaultReasoningEffort": "medium",
                            "supportedReasoningEfforts": [
                                {"reasoningEffort": "medium"},
                                {"reasoningEffort": "ultra"},
                            ],
                            "serviceTiers": [{"id": "priority", "name": "Fast", "description": "1.5x speed"}],
                        }
                    ]
                }
            if method == "thread/start":
                return {"thread": {"id": "thr-1"}}
            if method == "turn/start":
                seen_turns.append(params)
                return {"turn": {"id": "turn-1"}}
            if method == "__pump__":
                if on_notify:
                    on_notify("turn/started", {"turn": {"id": "turn-1"}})
                    on_notify("item/reasoning/summaryTextDelta", {"delta": "Analisando o arquivo..."})
                    on_notify("turn/plan/updated", {"threadId":"thr-1","turnId":"turn-1",
                        "plan":[{"step":"Ler código","status":"inProgress"}]})
                    on_notify("turn/plan/updated", {"threadId":"thr-1","turnId":"stale-turn",
                        "plan":[{"step":"Plano velho","status":"completed"}]})
                    on_notify("turn/plan/updated", {"threadId":"unrelated","turnId":"turn-1",
                        "plan":[{"step":"Plano do outro agente","status":"completed"}]})
                    on_notify("item/started", {"item": {
                        "id": "cmd-1",
                        "type": "commandExecution",
                        "command": "python -V",
                        "cwd": ".",
                        "status": "inProgress",
                    }})
                if on_server_request:
                    replies.append(on_server_request(
                        "item/commandExecution/requestApproval",
                        {"command": "python -V", "cwd": ".", "reason": "Verify python"},
                    ))
                if on_notify:
                    on_notify("item/completed", {"item": {
                        "id": "cmd-1",
                        "type": "commandExecution",
                        "command": "python -V",
                        "cwd": ".",
                        "status": "completed",
                        "exitCode": 0,
                        "aggregatedOutput": "Python 3.13.0\n",
                    }})
                    on_notify("item/agentMessage/delta", {"delta": "Pronto via Codex!"})
                    on_notify("turn/completed", {"turn": {"id": "turn-1", "status": "completed", "error": None}})
                return {}
            return {}

        last_proc = []

        def factory(binary, cwd):
            proc = FakeCodexProcess(script)
            last_proc.append(proc)
            return proc

        adapter = CodexAdapter(self.config, which=lambda: "codex.exe", process_factory=factory)
        hub = ChatHub(config=self.config, adapters={}, codex=adapter)
        self.addCleanup(hub.close)

        ws_dir = tempfile.TemporaryDirectory()
        self.addCleanup(ws_dir.cleanup)
        ws_path = Path(ws_dir.name)

        svc = AgentChatServices()
        svc._gate = lambda: True
        svc._native = type(
            "Native", (), {
                "dialogs": type("Dialogs", (), {"locale": "pt", "confirm": staticmethod(lambda *a: True)})(),
                "roots": {ws_path},
                "entry": staticmethod(lambda rid, k: type("Entry", (), {"workspace": ws_path, "path": ws_path})()),
            },
        )()
        svc._init_agent_chat()
        svc._agent_hub = hub

        en = svc.agent_chat_workspace_enable("ws1", "codex", None, "full_access", confirmed=True)
        self.assertTrue(en["ok"], en)

        started = svc.agent_chat_start(
            "codex",
            "gpt-6.3-astra",
            [{"role": "user", "text": "Crie e teste"}],
            reasoningEffort="ultra",
            serviceTier="fast",
            workspaceGrant=en["data"]["token"],
            uiContext={"terminals": [{"id": "t1", "label": "PS", "output": "ok", "running": False}], "problems": []},
        )
        self.assertTrue(started["ok"], started)

        deadline = time.monotonic() + 3.0
        snap = {}
        while time.monotonic() < deadline:
            snap = hub.poll(started["data"]["id"], 0)
            if snap["status"] != "running":
                break
            time.sleep(0.02)

        self.assertEqual(snap["status"], "complete")
        self.assertEqual("".join(c["text"] for c in snap["chunks"]), "Pronto via Codex!")
        self.assertEqual(snap["thinking"], "Analisando o arquivo...")
        self.assertEqual(snap["plan_source"],"model")
        self.assertEqual(snap["plan"],[{"content":"Ler código","status":"in_progress"}])
        self.assertEqual(snap["workspace"]["plan_source"],"model")
        self.assertEqual(last_proc[-1].replies[-1], {"decision": "accept"})
        self.assertEqual(seen_turns[-1]["effort"], "ultra")
        self.assertEqual(seen_turns[-1]["serviceTier"], "priority")
        self.assertIn("Terminal [PS]", seen_turns[-1]["input"][0]["text"])


if __name__ == "__main__":
    unittest.main()
