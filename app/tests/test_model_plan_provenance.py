from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock

from agent_chat import ChatHub, ChatPlan
from chat_workspace_run import WorkspaceRun


class ModelPlanProvenanceTest(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory(prefix="Obscure-model-plan-fixture-")
        self.addCleanup(scratch.cleanup)
        config=Mock(directory=Path(scratch.name))
        config.read.return_value={"providers":[]}
        self.hub=ChatHub(config=config,adapters={},subscription=Mock(),antigravity=Mock(),codex=Mock(),voice=Mock())
        self.broker=Mock()
        self.broker.changes.return_value=self.broker.commands.return_value=[]
        self.run=WorkspaceRun(self.broker,"automatic",lambda:True)
        self.run.attach(threading.Event())

    def finished(self,turn):
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            snap=self.hub.poll(turn,0)
            if snap["status"]!="running":
                return snap
            time.sleep(.002)
        self.fail("Timed out waiting for plan fixture")

    def use(self,stream,workspace=None):
        adapter=Mock()
        adapter.stream.side_effect=stream
        return self.hub.start(ChatPlan(adapter,"fixture","Fixture","local","model",[],0,workspace=workspace))["id"]

    def test_native_checklist_preserves_content_and_separate_evidence(self):
        initial=[
            {"content":"  Read the two examples  ","status":"completed","evidence":"Read both fixtures."},
            {"content":"Compare results","status":"pending","evidence":""},
        ]
        legacy=[{"content":"Unmarked local plan","status":"completed"}]
        self.run.record_plan(legacy)
        self.assertNotIn("plan_source",self.run.snapshot())
        self.assertEqual(self.run.call("update_checklist",{"entries":initial})["status"],"complete")
        snap=self.run.snapshot()
        self.assertEqual(snap["plan_source"],"model")
        self.assertEqual(snap["plan"],[initial[0],{"content":"Compare results","status":"pending"}])
        self.run.record_plan(legacy)
        self.assertEqual(self.run.snapshot()["plan"],snap["plan"])
        rejected=self.run.call("update_checklist",{"entries":[{"content":"Unproved","status":"completed","evidence":""}]})
        self.assertEqual(rejected["status"],"blocked")
        self.assertEqual(self.run.snapshot()["plan"],snap["plan"])

    def test_distinct_structured_model_plans_propagate_natively_and_are_not_synthesized(self):
        def emit_for(items):
            def stream(_history,_model,emit,_cancel,**_kw):
                emit("Final visible answer")
                emit.model_plan(items)
            return stream
        first=[{"content":"Inspect fixture A","status":"in_progress"}]
        second=[{"content":"Compare fixture B","status":"pending"},
                {"content":"Read fixture C","status":"completed","evidence":"Observed C."}]
        result=self.finished(self.use(emit_for(first)))
        self.assertEqual((result["plan_source"],result["plan"]),("model",first))
        result=self.finished(self.use(emit_for(second)))
        self.assertEqual((result["plan_source"],result["plan"]),("model",second))

    def test_prose_and_unmarked_workspace_list_have_no_model_provenance(self):
        legacy=Mock()
        legacy.snapshot.return_value={"activities":[],"plan":[{"content":"old default","status":"pending"}]}
        def stream(_history,_model,emit,_cancel,**_kw):
            emit("- [ ] prose is not an event\n- [x] still not provenance")
        result=self.finished(self.use(stream,legacy))
        self.assertNotIn("plan_source",result)
        self.assertEqual(result["plan"],[])
        self.assertEqual(result["workspace"]["plan"],[])
        self.assertNotIn("plan_source",result["workspace"])

    def test_empty_model_plan_clears_and_invalid_status_is_not_filled(self):
        def stream(_history,_model,emit,_cancel,**_kw):
            emit.model_plan([{"content":"Observed real plan","status":"pending"}])
            emit.model_plan([{"content":"No status"}, {"content":"Bad","status":"made-up"}])
            self.assertEqual(self.hub.poll(turn_holder["id"],0)["plan"],
                             [{"content":"Observed real plan","status":"pending"}])
            emit.model_plan([])
            emit("Done, no subsequent plan.")
        ready=threading.Event()
        turn_holder={}
        def wrapped(*args,**kwargs):
            self.assertTrue(ready.wait(2))
            return stream(*args,**kwargs)
        turn_holder["id"]=self.use(wrapped)
        ready.set()
        result=self.finished(turn_holder["id"])
        self.assertEqual(result["plan"],[])
        self.assertNotIn("plan_source",result)
