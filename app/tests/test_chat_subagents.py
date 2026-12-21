from dataclasses import replace
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from agent_chat import ChatHub, ChatPlan
from chat_workspace_run import WorkspaceRun


class SubagentTests(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory(prefix="Obscure-text-child-fixture-")
        self.addCleanup(scratch.cleanup)
        config=Mock(directory=Path(scratch.name))
        config.read.return_value={"providers":[]}
        self.bound=Mock(_account_id="first-account")
        self.bound.models.return_value=[
            {"id":"parent","label":"Parent"},
            {"id":"child","label":"Worker","reasoningEfforts":["low","none","xhigh","ultra"]},
            {"id":"deep","label":"Deep","reasoningEfforts":["high"]},
        ]
        self.bound.stream.side_effect=lambda _input,_model,emit,_stop,**_:emit("resultado")
        self.plan_adapter=Mock()
        self.plan_adapter.bound.return_value=self.bound
        self.direct=Mock()
        self.direct.probe.return_value={"available":True}
        self.direct.models.return_value=[{"id":"text-worker","label":"Text Worker"}]
        self.direct.stream.side_effect=lambda _input,_model,emit,_stop,**_:emit("outro destino")
        self.hub=ChatHub(config=config,adapters={"openai":self.direct},subscription=self.plan_adapter,
                         antigravity=Mock(),codex=Mock(),voice=Mock())
        self.parent=ChatPlan(self.bound,"chatgpt-plan","Plano","api.openai.com","parent",
                             [{"role":"user","text":"history NOT inherited"}],0,"parent-agent","xhigh","fast")
        self.hub.models("chatgpt-plan","first-account")

    def prepared(self,**kwargs):
        return self.hub.prepare_subagent(self.parent,"Verificador","Resuma esta subtarefa.",
                                          expected_scope="first-account",**kwargs)

    def test_exact_model_and_explicit_quick_effort_without_inherited_tools(self):
        prepared=self.prepared(model="child",effort="auto")
        self.assertEqual((prepared.provider_id,prepared.model,prepared.reasoning_effort),("chatgpt-plan","child","none"))
        cancel=threading.Event()
        self.assertEqual(self.hub.run_subagent(prepared,cancel),"resultado")
        self.bound.models.assert_called_once()
        self.bound.stream.assert_called_once()
        args, kwargs=self.bound.stream.call_args
        self.assertEqual((args[1],args[3],kwargs),("child",cancel,{"reasoning_effort":"none","catalog_required":True}))
        self.assertEqual(len(args[0]),1)
        self.assertIn("Resuma esta subtarefa.",args[0][0]["text"])
        self.assertNotIn("history NOT inherited",args[0][0]["text"])
        self.assertEqual(self.bound.validate_catalog_model.call_count,2)

    def test_default_effort_text_model_does_not_require_workspace_tools(self):
        self.bound.models.return_value.append({"id":"text-only","label":"Text-only","supportsWorkspaceTools":False})
        self.hub.models("chatgpt-plan","first-account")
        self.bound.validate_workspace.side_effect=ValueError("This model has no tools")
        prepared=self.prepared(model="text-only")
        self.assertIsNone(prepared.reasoning_effort)
        self.assertEqual(self.hub.run_subagent(prepared,threading.Event()),"resultado")
        self.bound.validate_workspace.assert_not_called()
        self.assertEqual(self.bound.validate_catalog_model.call_args.args,("text-only",))
        self.assertEqual(self.bound.stream.call_args.kwargs,{"catalog_required":True})

    def test_fail_closed_for_missing_model_heavy_auto_synthetic_effort_and_expired_catalog(self):
        for options in ({"model":"unknown"},{"model":"deep","effort":"auto"},{"model":"child","effort":"ultra"}):
            with self.subTest(options=options),self.assertRaises(ValueError):
                self.prepared(**options)
        plan=self.prepared(model="child",effort="none")
        with patch("agent_chat.monotonic",return_value=time.monotonic()+1000),self.assertRaises(ValueError):
            self.hub.run_subagent(plan,threading.Event())
        self.bound.models.assert_called_once()
        self.bound.stream.assert_not_called()

    def test_account_switch_and_cancel_are_revalidated_before_inference(self):
        plan=self.prepared(model="child",effort="none")
        flag=threading.Event()
        flag.set()
        with self.assertRaises(InterruptedError):
            self.hub.run_subagent(plan,flag)
        self.plan_adapter.bound.side_effect=ValueError("Conta mudou")
        with self.assertRaisesRegex(ValueError,"Conta mudou"):
            self.hub.run_subagent(plan,threading.Event())
        self.bound.stream.assert_not_called()

    def test_other_provider_requires_trusted_authorized_set_and_a_catalogued_model(self):
        self.hub.models("openai")
        with self.assertRaises(ValueError):
            self.prepared(provider="openai",model="text-worker")
        with self.assertRaises(ValueError):
            self.prepared(provider="openai",model="other",authorized_providers={"openai":None})
        worker=self.prepared(provider="openai",model="text-worker",authorized_providers={"openai":None})
        self.assertTrue(worker.requires_approval)
        with self.assertRaises(ValueError):
            self.hub.run_subagent(worker,threading.Event())
        self.direct.stream.assert_not_called()
        approved=threading.Event()
        approved.approved_plan=worker
        self.assertEqual(self.hub.run_subagent(worker,approved),"outro destino")
        self.direct.stream.assert_called_once()
        self.assertEqual(self.direct.stream.call_args.kwargs,{})
        self.bound.stream.assert_not_called()
        self.direct.models.assert_called_once()

    def test_native_cli_never_launched_as_child(self):
        for provider in ("codex","antigravity"):
            fake=replace(self.parent,id=provider)
            with self.subTest(provider=provider),self.assertRaises(ValueError):
                self.hub.prepare_subagent(fake,"Revisor","Só texto",model="a")
        self.hub.codex.stream.assert_not_called()
        self.hub.antigravity.stream.assert_not_called()

    def test_workspace_native_approval_refusal_and_result_metadata(self):
        outer=threading.Event()
        broker=Mock()
        broker.changes.return_value=broker.commands.return_value=[]
        run=WorkspaceRun(broker,"request",lambda:True,subagent_prepare=lambda role, task, **options:
                         self.hub.prepare_subagent(self.parent,role,task,expected_scope="first-account",**options),
                         subagent_runner=self.hub.run_subagent)
        run.attach(outer)
        args={"role":"Revisor","task":"Tarefa A e última linha.", "model":"child","effort":"auto"}
        results=[]
        def launch(allow):
            worker=threading.Thread(target=lambda:results.append(run.call("spawn_subagent",args)),daemon=True)
            worker.start()
            deadline=time.monotonic()+2
            while run.snapshot()["pending"] is None and worker.is_alive() and time.monotonic()<deadline:
                time.sleep(.005)
            pending=run.snapshot()["pending"]
            self.assertIsNotNone(pending)
            for value in ("ChatGPT","api.openai.com","child","none",args["task"]):
                self.assertIn(value,pending["preview"]["detail"])
            run.decide(pending["id"],allow)
            worker.join(2)
            self.assertFalse(worker.is_alive())
        launch(False)
        self.assertEqual(results[-1]["status"],"blocked")
        self.bound.stream.assert_not_called()
        launch(True)
        self.assertEqual(results[-1]["result"],{"role":"Revisor","provider":"chatgpt-plan","model":"child",
                                                "effort":"none","output":"resultado"})
        self.assertTrue(any("child" in item["detail"] for item in run.snapshot()["activities"]))
        self.bound.stream.assert_called_once()

    def test_cross_provider_is_approved_even_in_automatic_mode_and_legacy_runner_never_called(self):
        self.hub.models("openai")
        broker=Mock()
        broker.changes.return_value=broker.commands.return_value=[]
        stale=Mock()
        legacy=WorkspaceRun(broker,"full_access",lambda:True,subagent_runner=stale)
        legacy.attach(threading.Event())
        self.assertEqual(legacy.call("spawn_subagent",{"task":"Tarefa."})["status"],"blocked")
        stale.assert_not_called()
        run=WorkspaceRun(broker,"automatic",lambda:True,subagent_prepare=lambda role, task, **options:
                         self.hub.prepare_subagent(self.parent,role,task,expected_scope="first-account",
                                                   authorized_providers={"openai":None},**options),
                         subagent_runner=self.hub.run_subagent)
        run.attach(threading.Event())
        results=[]
        args={"role":"Revisor","task":"Tarefa externa.","provider":"openai","model":"text-worker"}
        worker=threading.Thread(target=lambda:results.append(run.call("spawn_subagent",args)),daemon=True)
        worker.start()
        end=time.monotonic()+2
        while run.snapshot()["pending"] is None and worker.is_alive() and time.monotonic()<end:
            time.sleep(.005)
        pending=run.snapshot()["pending"]
        self.assertIsNotNone(pending)
        self.assertIn("Tarefa externa.",pending["preview"]["detail"])
        self.assertIn("api.openai.com",pending["preview"]["detail"])
        self.direct.stream.assert_not_called()
        run.decide(pending["id"],True)
        worker.join(2)
        self.assertEqual(results[0]["result"]["provider"],"openai")
        self.direct.stream.assert_called_once()

    def test_workspace_revocation_is_visible_inside_in_flight_worker(self):
        live=threading.Event()
        live.set()
        started=threading.Event()
        completed=threading.Event()
        broker=Mock()
        broker.changes.return_value=broker.commands.return_value=[]
        def reply(_input,_model,_emit,flag,**_):
            started.set()
            limit=time.monotonic()+2
            while not flag.is_set() and time.monotonic()<limit:
                time.sleep(.005)
            if flag.is_set():
                completed.set()
                raise InterruptedError()
            raise AssertionError("grant revocation ignored")
        self.bound.stream.side_effect=reply
        run=WorkspaceRun(broker,"automatic",live.is_set,subagent_prepare=lambda role, task, **options:
                         self.hub.prepare_subagent(self.parent,role,task,expected_scope="first-account",**options),
                         subagent_runner=self.hub.run_subagent)
        run.attach(threading.Event())
        results=[]
        def invoke():
            try:
                results.append(run.call("spawn_subagent",{"task":"Verifique o texto.","model":"child","effort":"none"}))
            except InterruptedError:
                results.append("cancelled")
        worker=threading.Thread(target=invoke,daemon=True)
        worker.start()
        self.assertTrue(started.wait(2))
        live.clear()
        worker.join(2)
        self.assertTrue(completed.is_set())
        self.assertEqual(results,["cancelled"])
        broker.request.assert_not_called()
