"""Offline tests for the Antigravity ACP adapter and ChatHub integration."""
from pathlib import Path
import tempfile
import threading
import time
import unittest

from agent_chat import ChatHub
from chat_antigravity import AntigravityAdapter, AntigravityError
from chat_config import ChatConfig


class FakeAcpProcess:
    def __init__(self, script):
        self.script = script
        self.calls = []
        self.notifications = []
        self.closed = False

    def request(self, method, params=None, *, cancel=None, timeout=45.0, on_update=None, on_permission=None):
        self.calls.append((method, params))
        return self.script(method, params, on_update=on_update, on_permission=on_permission, cancel=cancel)

    def notify(self, method, params=None):
        self.notifications.append((method, params))

    def close(self):
        self.closed = True


class AntigravityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = ChatConfig(Path(tmp.name) / ".obscurecode")

    def test_cold_probe_never_spawns_process_when_disconnected(self):
        spawned = []
        adapter = AntigravityAdapter(
            self.config,
            which=lambda: "agy.exe",
            process_factory=lambda *a, **kw: spawned.append((a, kw)) or FakeAcpProcess(lambda *_: {}),
        )
        self.assertEqual(adapter.status(), {"installed": True, "connected": False, "connecting": False})
        self.assertFalse(adapter.probe()["available"])
        self.assertEqual(spawned, [])

        missing = AntigravityAdapter(self.config, which=lambda: None)
        self.assertFalse(missing.status()["installed"])
        with self.assertRaises(AntigravityError):
            missing.connect()

    def test_connect_lists_models_and_streams_with_permission_modes(self):
        state = {"authed": False, "permissions": [], "set_calls": []}

        def script(method, params, *, on_update=None, on_permission=None, cancel=None):
            if method == "initialize":
                return {"protocolVersion": 1, "authMethods": [{"id": "oauth-personal", "name": "Continue with Google"}]}
            if method == "authenticate":
                self.assertEqual(params["methodId"], "oauth-personal")
                state["authed"] = True
                return {}
            if method == "session/new":
                if not state["authed"]:
                    raise AntigravityError("antigravity_auth_required")
                return {
                    "sessionId": "sess-1",
                    "configOptions": [
                        {
                            "id": "model",
                            "category": "model",
                            "currentValue": "gemini-4-neon",
                            "options": [
                                {"value": "gemini-4-neon", "name": "Gemini 4 Neon"},
                                {"value": "gemini-4-hydrogen", "name": "Gemini 4 Hydrogen"},
                            ],
                        },
                        {
                            "id": "thought_level",
                            "category": "thought_level",
                            "currentValue": "medium",
                            "options": [
                                {"value": "low", "name": "Low"},
                                {"value": "medium", "name": "Medium"},
                                {"value": "high", "name": "High"},
                                {"value": "extra", "name": "Extra"},
                            ],
                        },
                        {
                            "id": "mode",
                            "category": "mode",
                            "currentValue": "default",
                            "options": [{"value": "default", "name": "Default"}, {"value": "auto", "name": "Auto"}],
                        },
                    ],
                }
            if method == "session/set_config_option":
                state["set_calls"].append(params)
                if params["configId"] == "model" and params["value"] == "gemini-4-hydrogen":
                    return {
                        "configOptions": [
                            {
                                "id": "thought_level",
                                "category": "thought_level",
                                "currentValue": "low",
                                "options": [{"value": "low", "name": "Low"}, {"value": "high", "name": "High"}],
                            }
                        ]
                    }
                return {"configOptions": []}
            if method == "session/prompt":
                if on_permission:
                    res = on_permission({
                        "sessionId": "sess-1",
                        "toolCall": {"toolCallId": "tc1", "kind": "execute", "title": "Run pytest", "rawInput": {"command": "pytest"}},
                        "options": [
                            {"optionId": "allow-once", "name": "Allow once", "kind": "allow_once"},
                            {"optionId": "reject-once", "name": "Reject", "kind": "reject_once"},
                        ],
                    })
                    state["permissions"].append(res)
                if on_update:
                    on_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Tudo certo!"}}})
                return {"stopReason": "end_turn"}
            if method == "logout":
                state["authed"] = False
                return {}
            return {}

        procs = []
        def factory(binary, cwd, *, skip_permissions=False):
            proc = FakeAcpProcess(script)
            procs.append((binary, cwd, skip_permissions, proc))
            return proc

        adapter = AntigravityAdapter(self.config, which=lambda: "agy.exe", process_factory=factory)
        hub = ChatHub(config=self.config, adapters={}, antigravity=adapter)
        self.addCleanup(hub.close)

        status = adapter.connect()
        self.assertTrue(status["connected"])
        by_id = {row["id"]: row for row in hub.providers()}
        self.assertTrue(by_id["antigravity"]["available"])

        models = hub.models("antigravity")
        self.assertEqual(models, [
            {
                "id": "gemini-4-neon",
                "label": "Gemini 4 Neon",
                "reasoningEfforts": ["low", "medium", "high", "xhigh"],
                "defaultReasoningEffort": "medium",
                "supportsWorkspaceTools": True,
            },
            {
                "id": "gemini-4-hydrogen",
                "label": "Gemini 4 Hydrogen",
                "reasoningEfforts": ["low", "high"],
                "defaultReasoningEffort": "low",
                "supportsWorkspaceTools": True,
            },
        ])

        chunks = []
        handler = type("Handler", (), {"mode": "full_access", "cwd": str(Path.home())})()
        adapter.stream(
            [{"role": "user", "text": "rode os testes"}],
            "gemini-4-neon",
            chunks.append,
            threading.Event(),
            reasoning_effort="xhigh",
            workspace_handler=handler,
        )
        self.assertEqual("".join(chunks), "Tudo certo!")
        self.assertTrue(procs[-1][2])  # skip_permissions=True for full_access
        self.assertEqual(state["permissions"], [{"outcome": {"outcome": "selected", "optionId": "allow-once"}}])
        self.assertIn({"sessionId": "sess-1", "configId": "thought_level", "value": "extra"}, state["set_calls"])

        adapter.disconnect()
        self.assertFalse(adapter.status()["connected"])

    def test_antigravity_captures_thoughts_plan_commands_and_disk_changes(self):
        from chat_workspace import ChatWorkspace
        from chat_workspace_run import WorkspaceRun
        import time

        tmp_ws = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_ws.cleanup)
        ws_root = Path(tmp_ws.name)
        (ws_root / "existing.py").write_text("x = 1\n", encoding="utf-8")

        def script(method, params, *, on_update=None, on_permission=None, cancel=None):
            if method == "initialize":
                return {"protocolVersion": 1}
            if method == "session/new":
                return {"sessionId": "sess-trace"}
            if method == "session/prompt":
                if on_update:
                    on_update({"update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "Planejando criação de módulo..."}}})
                    on_update({"sessionId":"other-session","update":{
                        "sessionUpdate":"plan","entries":[{"content":"Other plan","status":"completed"}],
                    }})
                    on_update({"sessionId":"sess-trace","update": {
                        "sessionUpdate": "plan",
                        "entries": [
                            {"content": "Inspect workspace", "status": "completed"},
                            {"content": "Write app.py", "status": "in_progress"},
                        ],
                    }})
                    on_update({"update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": "tc-write",
                        "kind": "edit",
                        "title": "Write new_script.py",
                        "status": "in_progress",
                        "rawInput": {"path": "new_script.py"},
                    }})
                    (ws_root / "new_script.py").write_text("print('ok')\nprint('done')\n", encoding="utf-8")
                    (ws_root / "existing.py").write_text("x = 2\ny = 3\n", encoding="utf-8")
                    on_update({"update": {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": "tc-write",
                        "kind": "edit",
                        "status": "completed",
                    }})
                    on_update({"update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": "tc-exec",
                        "kind": "execute",
                        "title": "python new_script.py",
                        "status": "completed",
                        "rawInput": {"command": "python new_script.py"},
                        "rawOutput": {"stdout": "ok\ndone\n", "exitCode": 0},
                    }})
                    on_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Scripts prontos."}}})
                return {"stopReason": "end_turn"}
            return {}

        self.config.set_antigravity_connected(True)
        adapter = AntigravityAdapter(
            self.config,
            which=lambda: "agy.exe",
            process_factory=lambda binary, cwd, *, skip_permissions=False: FakeAcpProcess(script),
        )
        hub = ChatHub(config=self.config, adapters={}, antigravity=adapter)
        self.addCleanup(hub.close)

        broker = ChatWorkspace(ws_root, allow_pc=True)
        self.addCleanup(broker.close)
        run = WorkspaceRun(broker, "full_access", lambda: True)
        plan = hub.plan("antigravity", "gemini-4-neon", [{"role": "user", "text": "crie new_script.py"}])
        from dataclasses import replace
        plan = replace(plan, workspace=run)
        started = hub.start(plan)
        turn_id = started["id"]

        snap = {}
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            snap = hub.poll(turn_id, 0)
            if snap["status"] != "running":
                break
            time.sleep(0.02)

        self.assertEqual(snap["status"], "complete")
        self.assertEqual(snap["thinking"], "Planejando criação de módulo...")
        self.assertEqual(snap["plan_source"],"model")
        self.assertEqual(len(snap["plan"]), 2)
        self.assertEqual(snap["plan"][0]["content"], "Inspect workspace")
        self.assertEqual(snap["workspace"]["plan_source"],"model")
        self.assertGreaterEqual(len(snap["activities"]), 2)
        by_path = {row["path"]: row for row in snap["workspace"]["changes"]}
        self.assertIn("new_script.py", by_path)
        self.assertEqual(by_path["new_script.py"]["added"], 2)
        self.assertEqual(by_path["new_script.py"]["removed"], 0)
        self.assertEqual(by_path["new_script.py"]["action"], "create")
        self.assertIn("+print('ok')", "\n".join(by_path["new_script.py"]["diff"]))
        self.assertIn("existing.py", by_path)
        self.assertEqual(by_path["existing.py"]["action"], "update")
        self.assertEqual(by_path["existing.py"]["before"], "x = 1\n")
        self.assertEqual(snap["workspace"]["commands"][0]["command"], "python new_script.py")
        self.assertEqual(snap["workspace"]["commands"][0]["exit_code"], 0)

    def test_clamps_stale_effort_and_allows_large_workbench_context(self):
        from agent_chat_services import AgentChatServices

        seen_sets = []
        seen_prompts = []

        def script(method, params, *, on_update=None, on_permission=None, cancel=None):
            if method == "initialize":
                return {"protocolVersion": 1}
            if method == "session/new":
                return {
                    "sessionId": "sess-clamp",
                    "configOptions": [
                        {
                            "id": "model",
                            "category": "model",
                            "currentValue": "claude-opus-5-5",
                            "options": [
                                {"value": "claude-opus-5-5", "name": "Claude Opus 5.5"},
                                {"value": "gemini-pro-orchestrator", "name": "Orchestrator"},
                            ],
                        },
                        {
                            "id": "thought_level",
                            "category": "thought_level",
                            "currentValue": "medium",
                            "options": [
                                {"value": "low", "name": "Low"},
                                {"value": "medium", "name": "Medium"},
                                {"value": "high", "name": "High"},
                            ],
                        },
                    ],
                }
            if method == "session/set_config_option":
                seen_sets.append(params)
                if params["configId"] == "model" and params["value"] == "gemini-pro-orchestrator":
                    return {"configOptions": [{"id": "model", "category": "model", "currentValue": "gemini-pro-orchestrator", "options": [{"value": "gemini-pro-orchestrator", "name": "Orchestrator"}]}]}
                if params["configId"] == "thought_level" and params["value"] not in ("low", "medium", "high"):
                    raise AntigravityError("antigravity_error", f"Unsupported effort {params['value']}")
                return {}
            if method == "session/prompt":
                seen_prompts.append(params["prompt"][0]["text"])
                if on_update:
                    on_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Ok!"}}})
                return {"stopReason": "end_turn"}
            return {}

        self.config.set_antigravity_connected(True)
        adapter = AntigravityAdapter(
            self.config,
            which=lambda: "agy.exe",
            process_factory=lambda binary, cwd, *, skip_permissions=False: FakeAcpProcess(script),
        )
        chunks = []
        adapter.stream([{"role": "user", "text": "oi"}], "claude-opus-5-5", chunks.append, threading.Event(), reasoning_effort="xhigh")
        self.assertEqual("".join(chunks), "Ok!")
        self.assertIn({"sessionId": "sess-clamp", "configId": "thought_level", "value": "high"}, seen_sets)

        seen_sets.clear()
        chunks.clear()
        adapter.stream([{"role": "user", "text": "oi"}], "gemini-pro-orchestrator", chunks.append, threading.Event(), reasoning_effort="high")
        self.assertFalse(any(call["configId"] == "thought_level" for call in seen_sets))

        # Ensure large workbench context is appended after hub.plan() (not exceeding MAX_TEXT=4000).
        hub = ChatHub(config=self.config, adapters={}, antigravity=adapter)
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
        en = svc.agent_chat_workspace_enable("ws1", "antigravity", None, "full_access", confirmed=True)
        self.assertTrue(en["ok"])
        started = svc.agent_chat_start(
            "antigravity",
            "claude-opus-5-5",
            [{"role": "user", "text": "Analise o terminal"}],
            reasoningEffort="xhigh",
            workspaceGrant=en["data"]["token"],
            uiContext={"terminals": [{"id": "t1", "label": "PowerShell", "output": "Z" * 5000, "running": False, "exitCode": 1}], "problems": []},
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
        self.assertIn("Terminal [PowerShell]", seen_prompts[-1])

    def test_acp_32000_only_disconnects_on_auth_error(self):
        from chat_antigravity import _AcpProcess

        proc = object.__new__(_AcpProcess)
        proc._next_id = 1
        proc.send = lambda payload: proc._queue.put({"id": payload["id"], "error": {"code": -32000, "message": "upstream quota temporarily exceeded"}})
        from queue import Queue
        proc._queue = Queue()
        with self.assertRaises(AntigravityError) as ctx:
            proc.request("session/prompt", {})
        self.assertEqual(ctx.exception.code, "antigravity_error")

        proc2 = object.__new__(_AcpProcess)
        proc2._next_id = 1
        proc2._queue = Queue()
        proc2.send = lambda payload: proc2._queue.put({"id": payload["id"], "error": {"code": -32000, "message": "Authentication required"}})
        with self.assertRaises(AntigravityError) as ctx2:
            proc2.request("session/prompt", {})
        self.assertEqual(ctx2.exception.code, "antigravity_auth_required")

    def test_usage_returns_dynamic_5h_and_weekly_windows_or_weekly_only(self):
        import json

        payloads = [
            json.dumps({
                "command": {
                    "name": "usage",
                    "data": {
                        "groups": [
                            {
                                "name": "Gemini Models",
                                "description": "Models within this group: Gemini Neon",
                                "buckets": [
                                    {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.4, "reset_time": "2026-12-27T00:00:00Z"},
                                    {"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.75, "reset_time": "2026-12-20T05:00:00Z"},
                                ],
                            }
                        ]
                    },
                }
            }),
            json.dumps({
                "command": {
                    "name": "usage",
                    "data": {
                        "plan_type": "pro",
                        "groups": [
                            {
                                "name": "Pro Tier",
                                "description": "Models within this group: Claude Opus 5.5",
                                "buckets": [
                                    {"id": "pro-weekly", "window": "weekly", "remaining_fraction": 0.85, "reset_time": "2026-12-27T00:00:00Z"},
                                ],
                            }
                        ],
                    },
                }
            }),
        ]
        self.config.set_antigravity_connected(True)
        calls = []
        adapter = AntigravityAdapter(
            self.config,
            which=lambda: "agy.exe",
            usage_runner=lambda b: (calls.append(b), (0, payloads[len(calls) - 1], ""))[1],
        )
        first = adapter.usage()
        self.assertTrue(first["supported"])
        self.assertEqual([w["window"] for w in first["windows"]], ["weekly", "5h"])
        self.assertEqual(first["windows"][0]["usedPercent"], 60.0)
        self.assertEqual(first["windows"][1]["usedPercent"], 25.0)
        self.assertEqual(first["groups"][0]["models"], ["Gemini Neon"])

        # Cached inside TTL unless force=True
        cached = adapter.usage()
        self.assertEqual(len(calls), 1)
        self.assertEqual(cached["windows"], first["windows"])

        second = adapter.usage(force=True)
        self.assertEqual(len(calls), 2)
        self.assertEqual(second["planType"], "pro")
        self.assertEqual([w["window"] for w in second["windows"]], ["weekly"])
        self.assertEqual(second["windows"][0]["usedPercent"], 15.0)


if __name__ == "__main__":
    unittest.main()
