"""Offline integration tests for explicit chat consent and protected storage."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agent_chat import ChatHub
from agent_chat_services import AgentChatServices
from chat_config import ChatConfig, protect_key, unprotect_key


class FakeProvider:
    def __init__(self):
        self.calls=[]
        self.start=threading.Event()
        self.hold=False

    def probe(self):
        return {"available":True,"detail":"Fixture"}

    def models(self,cancel):
        self.calls.append(("catalog",))
        return [{"id":"mock-model","label":"Mock Model"}]

    def stream(self,history,model,emit,cancel):
        self.calls.append((model,history))
        emit("resposta ")
        self.start.set()
        if self.hold:
            cancel.wait(2)
        if not cancel.is_set():
            emit("local")


class Dialogs:
    locale="en"

    def __init__(self):
        self.accept=False
        self.prompts=[]
        self.key_calls=0
        self.selected=()

    def confirm(self,title,body):
        self.prompts.append((title,body))
        return self.accept

    def pick_ai_api_key(self):
        self.key_calls+=1
        return "synthetic-test-secret"

    def pick_files(self):
        return self.selected


class Bridge(AgentChatServices):
    def __init__(self,hub,dialog):
        self.allowed=True
        self._gate=lambda:self.allowed
        self._native=type("Native",(),{"dialogs":dialog})()
        self._init_agent_chat()
        self._agent_hub=hub


class AgentChatTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config=ChatConfig(Path(directory.name)/".config"/"obscure")
        self.fixture=FakeProvider()
        self.hub=ChatHub(self.config,{"openai":self.fixture},custom=lambda row:self.fixture)
        self.addCleanup(self.hub.close)
        self.dialogs=Dialogs()
        self.bridge=Bridge(self.hub,self.dialogs)

    def wait_done(self,id):
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            data=self.hub.poll(id,0)
            if data["status"]!="running":
                return data
            time.sleep(.003)
        self.fail("Synthetic chat did not finish.")

    def test_cold_editor_reads_nothing_and_does_not_start_providers(self):
        reply=self.bridge.agent_chat_providers()
        self.assertTrue(reply["ok"])
        rows={r["id"]:r for r in reply["data"]}
        self.assertTrue(rows["openai"]["available"])
        for name in ("chatgpt-plan","codex","antigravity","claude-code"):
            self.assertFalse(rows[name]["available"])
        self.assertFalse(self.config.path.exists())
        self.assertEqual(self.fixture.calls,[])

    def test_explicit_send_has_no_native_confirmation(self):
        history=[{"role":"user","text":"synthetic fixture"}]
        self.assertEqual(self.fixture.calls,[])
        turn=self.bridge.agent_chat_start("openai","mock-model",history)["data"]["id"]
        result=self.wait_done(turn)
        self.assertEqual("".join(c["text"] for c in result["chunks"]),"resposta local")
        self.assertEqual(result["status"],"complete")
        self.assertEqual(self.fixture.calls,[("mock-model",history)])
        self.assertEqual(self.dialogs.prompts,[])

    def test_discovered_agent_and_only_selected_skill_are_sent_with_consent(self):
        directory=self.config.directory
        for name,marker in [("formatter","selected skill instruction"),("unused","private unused instruction")]:
            target=directory/"skills"/name/"SKILL.md"
            target.parent.mkdir(parents=True)
            target.write_text(marker,encoding="utf-8")
        agent=directory/"agents"/"QA.md"
        agent.parent.mkdir()
        agent.write_text("selected agent instruction",encoding="utf-8")
        result=self.bridge.agent_chat_local_catalog()
        self.assertTrue(result["ok"],result)
        catalog=result["data"]
        self.assertEqual(len(catalog["skills"]),2)
        self.assertEqual(len(catalog["agents"]),1)
        self.assertNotIn("text",catalog["skills"][0])
        chosen=next(row["id"] for row in catalog["skills"] if row["label"].casefold()=="formatter")
        agent_id=catalog["agents"][0]["id"]
        request=("openai","mock-model",[{"role":"user","text":"fixture"}],[chosen],agent_id)
        self.assertEqual(self.fixture.calls,[])
        started=self.bridge.agent_chat_start(*request)
        self.assertTrue(started["ok"],started)
        self.wait_done(started["data"]["id"])
        sent=self.fixture.calls[-1][1][-1]["text"]
        self.assertIn("selected agent instruction",sent)
        self.assertIn("selected skill instruction",sent)
        self.assertNotIn("private unused instruction",sent)
        self.assertFalse(self.config.path.exists())

    def test_legacy_custom_providers_are_preserved_on_profile_migration(self):
        home=self.config.directory.parent.parent
        old=self.config.add_provider("Local Fixture","http://127.0.0.1:8112/v1","fixture-id",None)
        before=self.config.path.read_bytes()
        with patch("chat_config.Path.home",return_value=home):
            new=ChatConfig()
            self.assertEqual(new.directory,home/".obscurecode")
            self.assertEqual(new.read()["providers"],[old])
            self.assertFalse(new.path.exists())
            new.set_docs(True)
            self.assertEqual(new.read()["providers"],[old])
            self.assertTrue(new.path.exists())
        self.assertEqual(self.config.path.read_bytes(),before)

    def test_attachment_is_native_opt_in_and_consumed_only_after_send(self):
        file=self.config.directory.parent.parent/"fixture.txt"
        file.write_text("synthetic attachment body",encoding="utf-8")
        self.dialogs.selected=(str(file),)
        reply=self.bridge.agent_chat_attach_files()
        self.assertTrue(reply["ok"],reply)
        row,=reply["data"]
        self.assertNotIn("text",row)
        self.assertNotIn("path",row)
        args=("openai","mock-model",[{"role":"user","text":"fixture"}],[],None,[row["id"]])
        self.assertEqual(self.fixture.calls,[])
        started=self.bridge.agent_chat_start(*args)
        self.assertTrue(started["ok"],started)
        self.wait_done(started["data"]["id"])
        self.assertIn("synthetic attachment body",self.fixture.calls[0][1][-1]["text"])
        self.assertEqual(self.dialogs.prompts,[])
        self.assertFalse(self.bridge.agent_chat_start(*args)["ok"])

    def test_renderer_gate_and_cancellation(self):
        self.dialogs.accept=True
        self.bridge.allowed=False
        self.assertFalse(self.bridge.agent_chat_models("openai")["ok"])
        self.assertFalse(self.bridge.agent_chat_start("openai","mock-model",[] )["ok"])
        self.bridge.allowed=True
        self.fixture.hold=True
        turn=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":"fixture"}])["data"]["id"]
        self.assertTrue(self.fixture.start.wait(1))
        self.assertEqual(self.bridge.agent_chat_cancel(turn)["data"],{"cancelled":True})
        status=self.wait_done(turn)
        self.assertEqual(status["status"],"cancelled")
        self.assertEqual(status["chunks"][0]["text"],"resposta ")

    def test_custom_key_never_returns_to_renderer_and_cancel_does_not_store(self):
        url="https://api.example.invalid/v1"
        self.assertEqual(self.bridge.agent_chat_add_provider("Fixture",url,"text-model",True),{"ok":True,"data":None})
        self.assertEqual(self.dialogs.key_calls,0)
        self.assertFalse(self.config.path.exists())
        self.dialogs.accept=True
        with patch("agent_chat_services.protect_key",return_value="dpapi:cHJvdGVjdGVk") as protect:
            row=self.bridge.agent_chat_add_provider("Fixture",url,"text-model",True)["data"]
            protect.assert_called_once_with("synthetic-test-secret")
        self.assertEqual(row["baseUrl"],url)
        self.assertNotIn("protected_key",row)
        self.assertNotIn("synthetic-test-secret",self.config.path.read_text(encoding="utf-8"))
        self.assertEqual(self.config.read()["providers"][0]["protected_key"],"dpapi:cHJvdGVjdGVk")

    def test_invalid_custom_url_or_history_cannot_send(self):
        self.dialogs.accept=True
        for url in ("http://example.org/v1","https://user:pwd@example.org/v1","https://example.org/v1?secret=test"):
            self.assertFalse(self.bridge.agent_chat_add_provider("Fixture",url,None,False)["ok"])
        for history in ([{"role":"system","text":"no"}],[{"role":"user","text":"X"*4001}],[]):
            self.assertFalse(self.bridge.agent_chat_start("openai","mock-model",history)["ok"])
        self.assertEqual(self.fixture.calls,[])
        self.assertFalse(self.config.path.exists())

    def test_skill_selected_file_is_optional_text_without_actions(self):
        p=self.config.directory.parent.parent/"Fixture"/"SKILL.md"
        p.parent.mkdir()
        p.write_text("Only this imported text",encoding="utf-8")
        self.dialogs.selected=(str(p),)
        self.assertEqual(self.bridge.agent_chat_add_skill(),{"ok":True,"data":None})
        self.dialogs.accept=True
        row=self.bridge.agent_chat_add_skill()["data"]
        self.assertEqual(row["label"],"Fixture")
        self.assertNotIn("text",row)
        self.assertEqual(self.bridge.agent_chat_skills()["data"],[row])
        no_skill=self.hub.plan("openai","mock-model",[{"role":"user","text":"hello"}])
        selected=self.hub.plan("openai","mock-model",[{"role":"user","text":"hello"}],[row["id"]])
        self.assertNotIn("Only this imported text",no_skill.history[-1]["text"])
        self.assertIn("Only this imported text",selected.history[-1]["text"])
        self.assertFalse(self.hub.config.read()["mcp"]["openai-docs"])

    def test_damaged_config_is_not_overwritten(self):
        self.config.directory.mkdir(parents=True)
        self.config.path.write_text('{"version":10}',encoding="utf-8")
        with self.assertRaises(ValueError):
            self.config.add_skill("Text","fixture")
        self.assertEqual(self.config.path.read_text(encoding="utf-8"),'{"version":10}')

    @unittest.skipUnless(os.name=="nt","Windows DPAPI")
    def test_dpapi_roundtrip_actual_windows_user_with_synthetic_value(self):
        raw="obscure-offline-synthetic-secret-197"
        protected=protect_key(raw)
        self.assertTrue(protected.startswith("dpapi:"))
        self.assertNotIn(raw,protected)
        self.assertEqual(unprotect_key(protected),raw)
        self.assertNotIn(raw,json.dumps({"protected_key":protected}))


if __name__=="__main__":
    unittest.main()
