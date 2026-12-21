"""Synthetic transport and child-progress checks; no account or workspace files."""
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock

from app.siwc_oidc import SignInError
from app.siwc_transport import PlanTransport
from agent_chat import ChatHub, ChatPlan
from chat_workspace_run import WorkspaceRun


def sse(*events):
    return io.BytesIO(b"".join(b"data: "+json.dumps(event).encode()+b"\n\n" for event in events))


class NativeTerminationTests(unittest.TestCase):
    def test_explicit_incomplete_reasons_and_partial_text(self):
        for reason, expected in (
            ("max_output_tokens","response_incomplete_limit"),
            ("content_filter","response_incomplete_filtered"),
            ("internal text should never be displayed","response_incomplete"),
            (["malformed"],"response_incomplete"),
        ):
            with self.subTest(expected=expected):
                opened, output = [], []
                def opener(request,timeout):
                    opened.append(request)
                    return sse({"type":"response.output_text.delta","delta":"texto parcial"},
                               {"type":"response.incomplete","response":{"status":"incomplete",
                                "incomplete_details":{"reason":reason},"error":None}})
                adapter=PlanTransport(opener=opener)
                with self.assertRaisesRegex(SignInError,"^"+expected+"$"):
                    adapter.stream("fake-token","fixture",[],output.append,threading.Event())
                self.assertEqual(output,["texto parcial"])
                self.assertEqual(len(opened),1)

    def test_no_event_eof_differs_from_partial_eof(self):
        adapter=PlanTransport(opener=lambda *_args,**_kw:io.BytesIO(b""))
        with self.assertRaisesRegex(SignInError,"^response_incomplete_empty$"):
            adapter.stream("fake-token","fixture",[],lambda _:None,threading.Event())
        adapter=PlanTransport(opener=lambda *_args,**_kw:
                              sse({"type":"response.output_text.delta","delta":"parcial"}))
        emitted=[]
        with self.assertRaisesRegex(SignInError,"^response_incomplete$"):
            adapter.stream("fake-token","fixture",[],emitted.append,threading.Event())
        self.assertEqual(emitted,["parcial"])

    def test_incomplete_tool_round_does_not_dispatch_or_replay(self):
        opened=[]
        def opener(request,timeout):
            opened.append(json.loads(request.data))
            ident=f"test_{len(opened)}"
            action="list" if len(opened)==1 else "create"
            tool={"type":"function_call","name":action,"namespace":"workspace","call_id":ident,
                  "arguments":json.dumps({"path":""} if action=="list" else {"path":"never.txt","text":"test"})}
            if len(opened)==1:
                return sse({"type":"response.completed","response":{"status":"completed","output":[tool]}})
            return sse({"type":"response.output_item.done","item":tool},
                       {"type":"response.incomplete","response":{"status":"incomplete","output":[tool]}})
        handler=Mock(return_value={"status":"complete","result":{"entries":[]}})
        adapter=PlanTransport(opener=opener)
        with self.assertRaisesRegex(SignInError,"^response_incomplete$"):
            adapter.stream("fake-token","fixture",[],lambda _:None,threading.Event(),
                           workspace_handler=handler,workspace_guard=lambda:None)
        handler.assert_called_once_with("list",{"path":""})
        self.assertEqual(len(opened),2)

    def test_late_cancel_beats_completion_event(self):
        stop=threading.Event()
        class EndsAsCancelled(io.BytesIO):
            def readline(self,*args):
                line=super().readline(*args)
                if line==b"\n":
                    stop.set()
                return line
        response=sse({"type":"response.completed","response":{"status":"completed","output":[]}})
        adapter=PlanTransport(opener=lambda *_args,**_kw:EndsAsCancelled(response.getvalue()))
        with self.assertRaisesRegex(SignInError,"^cancelled$"):
            adapter.stream("fake-token","fixture",[],lambda _:None,stop)


class ChildProgressTests(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory(prefix="Obscure-progress-fixture-")
        self.addCleanup(scratch.cleanup)
        config=Mock(directory=Path(scratch.name))
        config.read.return_value={"providers":[]}
        self.child=Mock(_account_id="fixture-account")
        self.child.models.return_value=[{"id":"fixture-child","label":"Text Child","reasoningEfforts":["none"]}]
        sub=Mock()
        sub.bound.return_value=self.child
        self.hub=ChatHub(config=config,adapters={},subscription=sub,antigravity=Mock(),codex=Mock(),voice=Mock())
        self.hub.models("chatgpt-plan","fixture-account")
        parent=Mock()
        self.plan=ChatPlan(parent,"chatgpt-plan","ChatGPT","api.openai.com","fixture-main",[],0)
        broker=Mock()
        broker.changes.return_value=broker.commands.return_value=[]
        self.workspace=WorkspaceRun(broker,"automatic",lambda:True,subagent_prepare=lambda role, task, **params:
            self.hub.prepare_subagent(self.plan,role,task,expected_scope="fixture-account",**params),
            subagent_runner=self.hub.run_subagent)

    def launch(self,child_fn):
        self.child.stream.side_effect=child_fn
        def main(_history,_model,emit,_stop,*,workspace_handler):
            emit.activity("confirmed",kind="read",title="Observed prior read",status="done")
            workspace_handler("spawn_subagent",{"role":"Reviewer","task":"Text to review.",
                                                 "model":"fixture-child","effort":"none"})
            emit("Main final")
        self.plan.adapter.stream.side_effect=main
        return self.hub.start(replace(self.plan,workspace=self.workspace))["id"]

    def wait_status(self,turn):
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            response=self.hub.poll(turn,0)
            if response["status"]!="running":
                return response
            time.sleep(.005)
        self.fail("missing terminal turn status")

    def find_child(self,response):
        return next(row for row in response["activities"] if row["kind"]=="subagent")

    def test_actual_child_delta_visible_before_completion(self):
        started, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def reply(_input,_model,emit,_stop,**_):
            self.assertFalse(hasattr(emit,"thinking"))
            emit("First visible part")
            started.set()
            release.wait(2)
            emit(" and final part")
        turn=self.launch(reply)
        self.assertTrue(started.wait(2))
        live=self.find_child(self.hub.poll(turn,0))
        self.assertEqual(live["status"],"running")
        self.assertEqual(live["subagent_progress"],"responding")
        self.assertEqual(live["subagent_task"],"Text to review.")
        self.assertEqual(live["subagent_response"],"First visible part")
        release.set()
        done=self.wait_status(turn)
        child=self.find_child(done)
        self.assertEqual(done["status"],"complete")
        self.assertEqual(child["subagent_progress"],"completed")
        self.assertEqual(child["subagent_response"],"First visible part and final part")
        self.assertEqual(self.child.stream.call_count,1)
        self.assertNotIn("workspace_handler",self.child.stream.call_args.kwargs)

    def test_user_cancel_retains_actual_partial_and_done_receipts(self):
        started, waiting = threading.Event(), threading.Event()
        self.addCleanup(waiting.set)
        def reply(_input,_model,emit,flag,**_):
            emit("Unfinished observation")
            started.set()
            deadline=time.monotonic()+2
            while not flag.is_set() and not waiting.is_set() and time.monotonic()<deadline:
                waiting.wait(.01)
            if flag.is_set():
                raise InterruptedError()
        turn=self.launch(reply)
        self.assertTrue(started.wait(2))
        self.assertTrue(self.hub.cancel(turn)["cancelled"])
        stopped=self.wait_status(turn)
        self.assertEqual(stopped["status"],"cancelled")
        child=self.find_child(stopped)
        self.assertNotEqual(child["status"],"done")
        self.assertEqual(child["subagent_progress"],"interrupted")
        self.assertEqual(child["subagent_response"],"Unfinished observation")
        self.assertEqual(next(row for row in stopped["activities"] if row["id"]=="confirmed")["status"],"done")

    def test_workspace_running_cannot_override_final_failure(self):
        self.workspace.record_activity("false-done",kind="subagent",title="Not complete",status="running",
                                       subagent_response="Partial only",subagent_progress="responding")
        def malformed_main(_history,_model,emit,_stop,**_):
            emit("Partial parent text")
            raise SignInError("response_incomplete")
        self.plan.adapter.stream.side_effect=malformed_main
        turn=self.hub.start(replace(self.plan,workspace=self.workspace))["id"]
        failed=self.wait_status(turn)
        self.assertEqual(failed["status"],"failed")
        self.assertEqual(failed["chunks"][0]["text"],"Partial parent text")
        activity=self.find_child(failed)
        self.assertEqual(activity["status"],"error")
        self.assertEqual(activity["subagent_progress"],"failed")
        self.assertEqual(activity["subagent_response"],"Partial only")
        self.assertEqual(failed["workspace"]["activities"][0]["status"],"error")
