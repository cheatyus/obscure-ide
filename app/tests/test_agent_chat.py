"""Offline integration tests for explicit chat consent and protected storage."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agent_chat import ChatHub, MAX_OUTPUT, MAX_TEXT, public_error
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
        for name in ("chatgpt-plan","codex","antigravity"):
            self.assertFalse(rows[name]["available"])
        for removed in ("anthropic","claude-code"):
            self.assertNotIn(removed, rows)
        default_hub=ChatHub(ChatConfig(self.config.directory / "default_only"))
        self.addCleanup(default_hub.close)
        self.assertEqual([r["id"] for r in default_hub.providers()], ["antigravity", "codex", "chatgpt-plan"])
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
        for history in ([{"role":"system","text":"no"}],[{"role":"user","text":"X"*(MAX_TEXT+1)}],[]):
            self.assertFalse(self.bridge.agent_chat_start("openai","mock-model",history)["ok"])
        self.assertEqual(self.fixture.calls,[])
        self.assertFalse(self.config.path.exists())
        large_prompt="Y"*8000
        started=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":large_prompt}])
        self.assertTrue(started["ok"],started)
        done=self.wait_done(started["data"]["id"])
        self.assertEqual(done["status"],"complete")
        self.assertEqual(self.fixture.calls[-1][1][0]["text"],large_prompt)

    def test_streaming_many_small_deltas_coalesces_and_maps_limit_errors(self):
        from host_locale import LocalizedValueError

        def slow_tokens(history, model, emit, cancel):
            for idx in range(3000):
                emit(f"t{idx} ")

        self.fixture.stream=slow_tokens
        started=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":"long stream"}])
        self.assertTrue(started["ok"],started)
        chunks=[]
        cursor=0
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            snap=self.hub.poll(started["data"]["id"],cursor)
            chunks.extend(snap["chunks"])
            cursor=snap["next_cursor"]
            if snap["status"]!="running":
                break
            time.sleep(0.002)
        self.assertEqual(snap["status"],"complete")
        full="".join(c["text"] for c in chunks)
        self.assertIn("t2999 ",full)
        self.assertLess(len(chunks),250)

        def huge_output(history, model, emit, cancel):
            emit("Z" * (MAX_OUTPUT + 64))

        self.fixture.stream=huge_output
        over=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":"too big"}])
        self.assertTrue(over["ok"],over)
        over_done=self.wait_done(over["data"]["id"])
        self.assertEqual(over_done["status"],"failed")
        self.assertNotIn("Confira modelo, acesso e conexão.", over_done["message"])
        self.assertEqual(over_done["message"], "A resposta excede o limite de texto.")
        self.assertEqual(public_error(LocalizedValueError("A saída excede o limite do chat da OpenAI.")),
                         "A saída excede o limite do chat da OpenAI.")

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

    def test_full_access_without_open_folder_and_antigravity_bridge(self):
        self.dialogs.accept=True
        grant_reply=self.bridge.agent_chat_workspace_enable(None,"openai",None,"full_access")
        self.assertTrue(grant_reply["ok"],grant_reply)
        self.assertEqual(grant_reply["data"]["mode"],"full_access")
        token=grant_reply["data"]["token"]
        self.fixture.stream=lambda history,model,emit,cancel,workspace_handler=None: emit("ok-ws" if workspace_handler and workspace_handler.allow_pc else "no-ws")
        started=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":"teste"}],workspaceGrant=token)
        self.assertTrue(started["ok"],started)
        done=self.wait_done(started["data"]["id"])
        self.assertEqual("".join(c["text"] for c in done["chunks"]),"ok-ws")

        ag_status=self.bridge.agent_chat_antigravity_status()
        self.assertTrue(ag_status["ok"])
        self.assertIn("installed",ag_status["data"])

        self.dialogs.accept=False
        inline_reply=self.bridge.agent_chat_workspace_enable(None,"openai",None,"full_access",True)
        self.assertTrue(inline_reply["ok"],inline_reply)
        self.assertIsNotNone(inline_reply["data"])

    def test_large_agent_and_skills_up_to_512_kib(self):
        directory=self.config.directory
        (directory/"agents").mkdir(parents=True,exist_ok=True)
        (directory/"agents"/"large.md").write_text("A"*(160*1024),encoding="utf-8")
        for idx in range(3):
            target=directory/"skills"/f"s{idx}"/"SKILL.md"
            target.parent.mkdir(parents=True)
            target.write_text(f"S{idx}-"+"B"*((160*1024)-3),encoding="utf-8")
        catalog=self.bridge.agent_chat_local_catalog()["data"]
        agent_id=next(r["id"] for r in catalog["agents"])
        skill_ids=[r["id"] for r in catalog["skills"]]
        # ~480 KiB (< 512 KiB, >> old 8 KiB limit) succeeds
        started=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":"hi"}],skill_ids[:2],agent_id)
        self.assertTrue(started["ok"],started)
        self.wait_done(started["data"]["id"])
        # ~640 KiB > 512 KiB -> clean 512 KiB error
        from host_labels import LABELS
        self.dialogs.locale="en"
        too_big=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":"hi"}],skill_ids[:3],agent_id)
        self.assertEqual(too_big,{"ok":False,"error":LABELS["O agente e as skills selecionadas ultrapassam 512 KiB no total."][0]})

    def test_workspace_entry_and_dropped_file_attachments(self):
        from types import SimpleNamespace
        root_dir=self.config.directory.parent.parent/"ws"
        root_dir.mkdir(exist_ok=True)
        ws_file=root_dir/"sample.py"
        ws_file.write_text("print('from workspace')\n",encoding="utf-8")
        with patch.object(self.bridge._native,"entry",return_value=SimpleNamespace(path=ws_file),create=True) as mock_entry:
            attached=self.bridge.agent_chat_attach_workspace_entries(["entry-sample"])
            mock_entry.assert_called_once_with("entry-sample","file")
        self.assertTrue(attached["ok"],attached)
        self.assertEqual(attached["data"][0]["name"],"sample.py")
        dropped=self.bridge.agent_chat_attach_dropped([{"name":"dragged.ts","text":"export const x = 42;\n"}])
        self.assertTrue(dropped["ok"],dropped)
        self.assertEqual(dropped["data"][0]["name"],"dragged.ts")
        ids=[attached["data"][0]["id"],dropped["data"][0]["id"]]
        started=self.bridge.agent_chat_start("openai","mock-model",[{"role":"user","text":"review"}],attachmentIds=ids)
        self.assertTrue(started["ok"],started)
        self.wait_done(started["data"]["id"])
        sent=self.fixture.calls[-1][1][-1]["text"]
        self.assertIn("print('from workspace')",sent)
        self.assertIn("export const x = 42;",sent)

    def test_undo_turn_reverts_files_safely_and_preserves_manual_edits(self):
        from types import SimpleNamespace
        from chat_workspace import ChatWorkspace
        from chat_workspace_run import WorkspaceRun

        root_dir=self.config.directory.parent.parent/"undo_ws"
        root_dir.mkdir(exist_ok=True)
        long_before="\n".join(f"line_old_{i}" for i in range(340))+"\n"
        long_after="\n".join(f"line_new_{i}" for i in range(340))+"\n"
        existing=root_dir/"main.py"
        existing.write_text(long_before,encoding="utf-8")
        created=root_dir/"created.py"
        created.write_text("print('hi')\n",encoding="utf-8")
        manual=root_dir/"manual.py"
        manual.write_text("print('user edited later')\n",encoding="utf-8")
        deleted=root_dir/"removed.py"

        broker=ChatWorkspace(root_dir)
        self.addCleanup(broker.close)
        ws1=WorkspaceRun(broker,"full_access",lambda:True)
        ws1.record_external_change("main.py",before=long_before,after=long_after,action="update")
        existing.write_text(long_after,encoding="utf-8")
        ws1.record_external_change("created.py",before=None,after="print('hi')\n",action="create")
        ws1.record_external_change("manual.py",before=None,after="print('ai')\n",action="create")
        ws1.record_external_change("removed.py",before="old=1\n",after="",action="delete")

        with patch.object(self.bridge._native,"entry",return_value=SimpleNamespace(path=root_dir,workspace=root_dir),create=True):
            self.bridge._native.roots=[root_dir]
            with self.hub._lock:
                from agent_chat import Turn
                t1=Turn(id="turn-1",workspace=ws1,status="complete")
                self.hub._turns["turn-1"]=t1
            res=self.bridge.agent_chat_undo_turn("root-1",[
                {"turnId":"turn-1","id":ws1.receipts[1]["id"],"path":"created.py","action":"create","before":None,"after":"print('hi')\n"},
                {"turnId":"turn-1","id":ws1.receipts[0]["id"],"path":"main.py","action":"update","before":long_before[:500],"after":long_after[:500],"truncated":True},
                {"turnId":"turn-1","id":ws1.receipts[2]["id"],"path":"manual.py","action":"create","before":None,"after":"print('ai')\n"},
                {"turnId":"turn-1","id":ws1.receipts[3]["id"],"path":"removed.py","action":"delete","before":"old=1\n","after":""},
                {"turnId":"other","id":"ext-trav","path":"../escape.txt","action":"create","before":None,"after":"bad"},
            ])
        self.assertTrue(res["ok"],res)
        data=res["data"]
        reverted_paths={r["path"]:r["action"] for r in data["reverted"]}
        self.assertEqual(reverted_paths,{"created.py":"deleted","main.py":"restored","removed.py":"recreated"})
        self.assertEqual([c["path"] for c in data["conflicts"]],["manual.py"])
        self.assertEqual([s["path"] for s in data["skipped"]],["../escape.txt"])
        self.assertFalse(created.exists())
        self.assertEqual(existing.read_text(encoding="utf-8"),long_before)
        self.assertEqual(deleted.read_text(encoding="utf-8"),"old=1\n")
        self.assertEqual(manual.read_text(encoding="utf-8"),"print('user edited later')\n")


if __name__=="__main__":
    unittest.main()
