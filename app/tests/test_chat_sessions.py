"""Tests for persistent saved chat sessions storage."""
from pathlib import Path
import tempfile
import unittest

import chat_sessions
from chat_sessions import ChatSessionsStore


class ChatSessionsStoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / ".obscurecode"
        self.store = ChatSessionsStore(self.root)

    def test_partial_subagent_and_approved_plan_reference_survive_reopen(self):
        self.store.save({"id":"chat_subagent_partial","title":"Simulated",
                         "turns":[{"id":"turn-parent", "flow":"apply-plan", "sourcePlanId":"plan-origin-01",
                         "prompt":"Run approved", "response":"Partial", "status":"failed",
                         "activities":[{"id":"child-1","kind":"subagent","title":"Checar arquivos","status":"running",
                           "subagent_task":"Confira o contrato","subagent_response":"Recebi um trecho",
                           "subagent_progress":"responding"},
                           {"id":"other","kind":"run","title":"Testes","status":"running",
                            "subagent_response":"not a child"}]}]})
        row=self.store.get("chat_subagent_partial")["turns"][0]
        self.assertEqual(row["sourcePlanId"],"plan-origin-01")
        self.assertEqual(row["activities"][0]["subagent_progress"],"interrupted")
        self.assertEqual(row["activities"][0]["subagent_response"],"Recebi um trecho")
        self.assertEqual(row["activities"][0]["status"],"error")
        self.assertNotIn("subagent_response",row["activities"][1])

    def test_only_marked_model_checklists_are_retained(self):
        task_a=[{"content":"Inspecionar duração dos áudios","status":"completed","evidence":"Duração lida do WAV."}]
        task_b=[{"content":"Ordenar colunas da planilha","status":"pending"}]
        self.store.save({"id":"model_todo_check","title":"Proveniência", "turns":[
            {"id":"a","prompt":"Analisar áudios","response":"ok","status":"complete","planSource":"model","plan":task_a},
            {"id":"b","prompt":"Melhorar planilha","response":"ok","status":"complete","planSource":"model","plan":task_b},
            {"id":"c","prompt":"Consulta simples","response":"ok","status":"complete","plan":task_a}]})
        a,b,c=self.store.get("model_todo_check")["turns"]
        self.assertEqual((a["planSource"],a["plan"]),("model",task_a))
        self.assertEqual((b["planSource"],b["plan"]),("model",task_b))
        self.assertNotIn("plan",c)
        self.assertNotIn("planSource",c)

    def test_cold_init_and_list_never_create_directory(self):
        self.assertFalse(self.root.exists())
        self.assertEqual(self.store.list(), [])
        self.assertFalse(self.store.root.exists())

    def test_save_get_sanitize_and_delete_roundtrip(self):
        saved = self.store.save({
            "id": "chat_test_01",
            "title": "",
            "workspaceId": "ws-1",
            "workspaceName": "Projeto A",
            "provider": "chatgpt-plan",
            "model": "gpt-5.4",
            "turns": [
                {
                    "id": "t1",
                    "prompt": "Crie um script Python chamado hello.py\nCom testes",
                    "response": "Arquivo criado.",
                    "status": "running",
                    "provider": "chatgpt-plan",
                    "model": "gpt-5.4",
                    "thinking": "Analisando o diretório...",
                    "elapsedMs": 4200,
                    "createdAt": 1797755000123,
                    "feedback": "up",
                    "activities": [
                        {"id": "a1", "kind": "create", "title": "Criar arquivo", "target": "hello.py", "status": "running", "detail": "+10 -0"},
                    ],
                    "plan": [{"content": "Criar hello.py", "status": "completed"}],
                    "workspace": {
                        "changes": [
                            {
                                "id": "chg-1",
                                "path": "hello.py",
                                "added": 2,
                                "removed": 0,
                                "action": "create",
                                "before": "",
                                "after": "print('oi')\nprint('tchau')\n",
                                "diff": ["--- /dev/null", "+++ b/hello.py", "@@ -0,0 +1,2 @@", "+print('oi')", "+print('tchau')"],
                            }
                        ],
                        "commands": [
                            {"id": "cmd-1", "command": "python hello.py", "cwd": "C:/proj", "shell": "powershell", "exit_code": 0, "stdout": "oi\n", "stderr": "", "status": "done"},
                        ],
                    },
                }
            ],
        })
        self.assertEqual(saved["id"], "chat_test_01")
        self.assertEqual(saved["title"], "Crie um script Python chamado hello.py")
        self.assertEqual(saved["turnCount"], 1)

        listed = self.store.list()
        self.assertEqual([row["id"] for row in listed], ["chat_test_01"])

        loaded = self.store.get("chat_test_01")
        turn = loaded["turns"][0]
        # Stale running state must normalize safely to cancelled on restore.
        self.assertEqual(turn["status"], "cancelled")
        self.assertEqual(turn["thinking"], "Analisando o diretório...")
        self.assertEqual(turn["elapsedMs"], 4200)
        self.assertEqual(turn["createdAt"], 1797755000123)
        self.assertEqual(turn["feedback"], "up")
        self.assertEqual(turn["activities"][0]["status"], "error")
        self.assertEqual(turn["workspace"]["changes"][0]["diff"][-1], "+print('tchau')")

        self.assertTrue(self.store.delete("chat_test_01"))
        self.assertFalse(self.store.delete("chat_test_01"))
        self.assertEqual(self.store.list(), [])

    def test_plan_card_metadata_roundtrips_without_live_authority(self):
        def row(tid, flow, decision=None, status="complete"):
            return {
                "id": tid, "prompt": "Synthetic request", "response": "Synthetic proposal",
                "status": status, "flow": flow, "planDecision": decision,
                "workspaceGrantToken": "never-persist",
                "approvedPlanId": "not-an-approval",
                "workspace": {"pending": {"id": "stale", "action": "update"}},
            }

        self.store.save({
            "id": "chat_plan_001",
            "turns": [
                row("proposal", "plan", "approved"),
                row("rejected", "plan", "rejected"),
                row("apply", "apply-plan", "approved"),
                row("research", "research"),
                row("advisor", "advisor"),
                row("interrupted", "plan", "approved", "running"),
                row("unknown", ["plan"], {"approved": True}),
            ],
        })
        reopened = ChatSessionsStore(self.root).get("chat_plan_001")["turns"]
        self.assertEqual(
            [(turn.get("flow"), turn.get("planDecision")) for turn in reopened],
            [("plan", "approved"), ("plan", "rejected"), ("apply-plan", None),
             ("research", None), ("advisor", None), ("plan", None), (None, None)],
        )
        self.assertEqual(reopened[0]["response"], "Synthetic proposal")
        self.assertEqual(reopened[5]["status"], "cancelled")
        for turn in reopened:
            self.assertNotIn("workspaceGrantToken", turn)
            self.assertNotIn("approvedPlanId", turn)
            self.assertNotIn("pending", turn.get("workspace", {}))


    def test_rejects_path_traversal_and_prunes_oldest(self):
        for bad in ("../outside", "bad id", "short", "a/b/c"):
            with self.assertRaises(ValueError):
                self.store.get(bad)
            with self.assertRaises(ValueError):
                self.store.delete(bad)

        original_max = chat_sessions._MAX_SESSIONS
        chat_sessions._MAX_SESSIONS = 3
        self.addCleanup(setattr, chat_sessions, "_MAX_SESSIONS", original_max)
        for i in range(4):
            self.store.save({
                "id": f"chat_prune_{i}",
                "title": f"Chat {i}",
                "turns": [{"id": f"t{i}", "prompt": f"Oi {i}", "response": "Ok", "status": "complete", "provider": "openai", "model": "gpt-5.4"}],
            })
        self.assertEqual(len(self.store.list()), 3)


if __name__ == "__main__":
    unittest.main()
