
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from threading import Event, RLock
from types import SimpleNamespace
from unittest.mock import patch

from agent_chat_services import AgentChatServices
from chat_sessions import ChatSessionsStore
from chat_workspace_tools import parse_checklist

@dataclass
class Plan:
    id: str
    model: str
    adapter: object
    history: list
    workspace: object = None

class LocalHub:
    def __init__(self):
        self._lock=RLock()
        self.plans=[]
        self.turns={}
        self.sent=[]
    def plan(self,provider,model,history,*_):
        adapter=SimpleNamespace(stream=lambda *a,**kw:self.sent.append((a,kw)))
        return Plan(provider,model,adapter,[dict(row) for row in history])
    def start(self,p):
        self.plans.append(p)
        ident=str(len(self.plans))
        self.turns[ident]=SimpleNamespace(status="complete",chunks=["# Plano\n\n- Alterar arquivo A"])
        return {"id":ident}
    def _turn(self,ident):return self.turns[ident]
    def run_subagent(self,prepared,cancel):raise AssertionError("Must not execute a subagent in a plan test")

class LocalService(AgentChatServices):
    def __init__(self):
        self._init_agent_chat()
        self.fake=LocalHub()
        self.fake_root=Path("C:/synthetic-plan-workspace")
        self.other_root=Path("C:/synthetic-other-workspace")
        self.subdir=self.fake_root/"nested"
        entries={
            "root-a":SimpleNamespace(path=self.fake_root,workspace=self.fake_root),
            "root-b":SimpleNamespace(path=self.other_root,workspace=self.other_root),
            "subdir":SimpleNamespace(path=self.subdir,workspace=self.fake_root),
        }
        self._native=SimpleNamespace(roots={self.fake_root,self.other_root},entry=lambda handle,kind:entries[handle])

        self._chat_attachments=SimpleNamespace(select=lambda values:list(values),remove=lambda _:None)
    def _chat(self,fn):return fn(self.fake,None)
    def _active_workspace(self,token,provider,scope):
        if scope!="account-a" or token not in {"scoped","other","full"}:
            raise ValueError("workspace nonauthorized")
        return {
            "mode":"full_access" if token=="full" else "automatic",
            "broker":object(),
            "handle":"root-b" if token=="other" else "root-a",
            "path":self.other_root if token=="other" else self.fake_root,
        }


class TestNativeChatContinuity(unittest.TestCase):
    def setUp(self):
        self.s=LocalService()
        self.q=[{"role":"user","text":"Crie o arquivo A no workspace"}]

    def ask(self, flow, *, plan_id=None, model="gpt-6.2-astra", question=None, grant="scoped",root=None,scope="account-a"):
        return self.s.agent_chat_start("chatgpt-plan",model,question or self.q,
            expectedScope=scope,workspaceGrant=grant,
            uiContext={"flow":flow,"approvedPlanId":plan_id,"planWorkspaceId":root})

    def test_draft_cannot_use_workspace_and_approval_is_exact_and_single_use(self):
        pid=self.ask("plan")["id"]
        draft=self.s.fake.plans[-1]
        self.assertIsNone(draft.workspace)
        self.assertIn("SOMENTE",draft.history[-1]["text"])
        with self.assertRaises(ValueError):
            self.ask("apply-plan",plan_id=pid,model="gpt-6.2-sol")
        with self.assertRaises(ValueError):
            self.ask("apply-plan",plan_id=pid,grant=None)
        with patch("agent_chat_services.WorkspaceRun",return_value="SCOPED"):
            self.ask("apply-plan",plan_id=pid)
        actual=self.s.fake.plans[-1]
        self.assertEqual(actual.workspace,"SCOPED")
        self.assertIn("Alterar arquivo A",actual.history[-1]["text"])
        self.assertIn("Crie o arquivo A",actual.history[-1]["text"])
        self.assertIn("não a substituem",actual.history[-1]["text"])
        self.assertIn("aplique uma alteração funcional cedo",actual.history[-1]["text"])
        self.assertIn("implementação ficou pendente",actual.history[-1]["text"])
        with self.assertRaises(ValueError):
            self.ask("apply-plan",plan_id=pid)

    def test_draft_without_grant_can_only_apply_once_after_matching_workspace_authorization(self):
        pid=self.ask("plan",grant=None,root="root-a")["id"]
        self.assertIsNone(self.s.fake.plans[-1].workspace)
        with patch("agent_chat_services.WorkspaceRun",return_value="SCOPED") as workspace:
            for bad in (dict(grant=None),dict(grant="other"),dict(grant="full"),
                        dict(model="other-model"),dict(scope="account-b")):
                with self.subTest(**bad),self.assertRaises(ValueError):
                    self.ask("apply-plan",plan_id=pid,**bad)
            self.assertEqual(workspace.call_count,0)
            self.ask("apply-plan",plan_id=pid)
            self.assertEqual(self.s.fake.plans[-1].workspace,"SCOPED")
            self.assertIn("Alterar arquivo A",self.s.fake.plans[-1].history[-1]["text"])
            self.assertEqual(workspace.call_count,1)
            with self.assertRaises(ValueError):
                self.ask("apply-plan",plan_id=pid)

    def test_unbound_draft_and_nested_directory_never_gain_authority(self):
        with self.assertRaises(ValueError):
            self.ask("plan",grant=None,root="subdir")
        pid=self.ask("plan",grant=None)["id"]
        with self.assertRaises(ValueError):
            self.ask("apply-plan",plan_id=pid)
        # An explicit phrase in a new plan is not authorization to apply another.
        self.ask("plan",grant=None,root="root-a",plan_id=pid,
                 question=[{"role":"user","text":"faça"}])
        self.assertIsNone(self.s.fake.plans[-1].workspace)


    def test_approves_once_with_same_already_enabled_full_access(self):
        # Fake grant and runner only: no real unrestricted broker or access.
        self.s._active_workspace=lambda token,provider,scope: (
            {"mode":"full_access","broker":"EXISTING_FAKE"} if token=="existing" and scope=="account-a" else
            (_ for _ in ()).throw(ValueError("No grant")))
        pid=self.ask("plan",grant="existing")["id"]
        self.assertIsNone(self.s.fake.plans[-1].workspace)
        with patch("agent_chat_services.WorkspaceRun",return_value="TRANSFER_EXISTING") as run:
            self.ask("apply-plan",plan_id=pid,grant="existing")
            self.assertEqual(run.call_args.args[:2],("EXISTING_FAKE","full_access"))
            self.assertEqual(self.s.fake.plans[-1].workspace,"TRANSFER_EXISTING")
            with self.assertRaises(ValueError):
                self.ask("apply-plan",plan_id=pid,grant="existing")
            self.assertEqual(run.call_count,1)

    def test_saved_access_catalog_reuses_only_the_bound_plan_account(self):
        calls=[]
        self.s.fake._provider=lambda provider,scope:calls.append(("auth",provider,scope))
        self.s.fake.models=lambda provider,scope,*,reuse_fresh=False:calls.append(("models",provider,scope,reuse_fresh))
        root=Path("fixture-root").resolve()
        row=SimpleNamespace(path=root,workspace=root)
        self.s._native=SimpleNamespace(roots={root},entry=lambda ident,kind:row)
        with patch("agent_chat_services.ChatWorkspace",return_value=SimpleNamespace(close=lambda:None)):
            result=self.s.agent_chat_workspace_enable("fixture-root","chatgpt-plan","scope-one","automatic",True)
        self.assertEqual(result["mode"],"automatic")
        self.assertEqual(calls,[("auth","chatgpt-plan","scope-one"),("models","chatgpt-plan","scope-one",True)])
        self.assertEqual(self.s._workspace_grant["scope"],"scope-one")

    def test_research_starts_only_with_latest_explicit_question_and_no_workspace(self):
        self.ask("research",question=[{"role":"user","text":"Private test marker not for research"},
             {"role":"assistant","text":"yes"},{"role":"user","text":"Faça uma pesquisa profunda sobre mesas"}])
        p=self.s.fake.plans[-1]
        self.assertEqual(len(p.history),1)
        self.assertNotIn("Private",p.history[0]["text"])
        self.assertIsNone(p.workspace)
        p.adapter.stream(p.history,p.model,lambda _:None,object())
        self.assertIs(self.s.fake.sent[-1][1]["deep_research"],True)
        with self.assertRaises(ValueError):
            self.ask("research",model="unknown")

    def test_advisor_confirmation_preserves_exact_four_tasks(self):
        jobs=[dict(provider=f"provider-{n}",model=f"model-{n}",effort=None,task=f"task-{n}") for n in range(4)]
        transferred=[]
        def prepare(parent,role,task,*,provider,model,effort,expected_scope,authorized_providers):
            self.assertNotIn("private",str(parent.history))
            self.assertIn(provider,authorized_providers)
            return SimpleNamespace(provider_id=provider,provider_label=provider,destination="configured",
                model=model,reasoning_effort=effort,task=task)
        self.s.fake.providers=lambda:[dict(id=j["provider"],available=True) for j in jobs]
        self.s.fake.prepare_subagent=prepare
        def run(job,cancel):
            self.assertIs(job,cancel.approved_plan)
            transferred.append(job.task)
            cancel.on_text("trecho " + job.task)
            return "resposta " + job.task
        self.s.fake.run_subagent=run
        def ask():
            return self.s.agent_chat_start("chatgpt-plan","gpt-6.2-astra",
                [{"role":"user","text":"private old history"}], expectedScope="account-a",
                uiContext={"flow":"advisor","advisorJobs":jobs})
        with patch("agent_chat_services.confirm",return_value=False) as confirm:
            self.assertIsNone(ask())
            self.assertIn("task-3",confirm.call_args.kwargs["suffix"])
            self.assertNotIn("private",confirm.call_args.kwargs["suffix"])
            self.assertEqual(transferred,[])
            self.assertEqual(self.s.fake.plans,[])
        with patch("agent_chat_services.confirm",return_value=True):
            ask()
        turn=self.s.fake.plans[-1]
        self.assertIsNone(turn.workspace)
        messages=[]
        turn.adapter.stream(turn.history,turn.model,messages.append,Event())
        self.assertEqual(transferred,[j["task"] for j in jobs])
        self.assertIn("4/4",messages[-1])
        class Collect:
            def __init__(self):
                self.messages=[]
                self.events=[]
            def __call__(self,text): self.messages.append(text)
            def activity(self,ident,**event): self.events.append((ident,event))
        collect=Collect()
        turn.adapter.stream(turn.history,turn.model,collect,Event())
        self.assertEqual(len(collect.messages),1)
        self.assertNotIn("resposta task-",collect.messages[0])
        self.assertEqual(
            [e[1]["subagent_response"] for e in collect.events if e[1]["subagent_progress"]=="completed"],
            [f"resposta task-{i}" for i in range(4)])
        self.assertTrue(any(e[1]["subagent_progress"]=="responding" for e in collect.events))

    def test_model_checklists_allow_distinct_sizes_and_titles(self):
        first=[{"content":"Identificar sons na amostra","status":"pending","evidence":""}]
        second=[{"content":"Medir intervalo de vendas","status":"in_progress","evidence":""},
                {"content":"Ordenar colunas no arquivo CSV","status":"pending","evidence":""}]
        self.assertEqual(parse_checklist(first),first)
        self.assertEqual(parse_checklist(second),second)
        with self.assertRaises(ValueError):
            parse_checklist([])

    def test_goal_without_turns_and_checklist_requires_evidence(self):
        import json
        item={"content":"Rodar testes","status":"completed","evidence":""}
        with self.assertRaises(ValueError):
            parse_checklist(json.dumps([item,{"content":"Revisar","status":"pending","evidence":""}]))
        with tempfile.TemporaryDirectory(prefix="Obscure-goal-") as t:
            store=ChatSessionsStore(Path(t))
            payload={"id":"goal-test-001","turns":[],"goal":{"text":"Atualizar interface",
                "providerId":"chatgpt-plan","sessionScope":"account-a","workspaceId":"",
                "mission":{"state":"done","steps":[{"id":"1","text":"Testar","status":"done","attempts":1}]}}}
            store.save(payload)
            goal=store.get(payload["id"])["goal"]
            self.assertEqual(goal["text"],"Atualizar interface")
            self.assertEqual(goal["mission"]["steps"][0]["status"],"pending")
            payload["goal"]=None
            store.save(payload)
            self.assertIsNone(store.get(payload["id"])["goal"])

    def test_disk_retains_long_same_chat_scope_and_original(self):
        with tempfile.TemporaryDirectory(prefix="Obscure-chat-persist-") as t:
            store=ChatSessionsStore(Path(t))
            turns=[dict(id=f"t{i}",prompt=f"fato original {i}",response="resposta",status="complete",
                providerId="chatgpt-plan",sessionScope="opaque-account",agentId=f"agent-{i%3}",workspaceId="")
                for i in range(100)]
            store.save({"id":"test-retention-0001","title":"Continuity", "turns":turns})
            saved=store.get("test-retention-0001")["turns"]
            self.assertEqual(len(saved),100)
            self.assertEqual(saved[0]["prompt"],"fato original 0")
            self.assertEqual(saved[0]["sessionScope"],"opaque-account")
            self.assertEqual(saved[0]["workspaceId"],"")
            self.assertEqual(saved[99]["agentId"],"agent-0")
            with self.assertRaises(ValueError):
                store.save({"id":"test-retention-0001","turns":[turns[0]]*2001})
            self.assertEqual(len(store.get("test-retention-0001")["turns"]),100)
