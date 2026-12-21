import io
import json
import threading
import unittest

from app.siwc_oidc import SignInError
from app.siwc_transport import PlanTransport
from app.chat_workspace_tools import flat_function_tools, parse_checklist, stream_workspace, validate_tool_args, workspace_tools


def call(action, args, call_id, **overrides):
    return {"type":"function_call","name":action,"namespace":"workspace","call_id":call_id,
            "status":"completed","arguments":args if isinstance(args,str) else json.dumps(args), **overrides}


def outputs(history):
    return {item["call_id"]:json.loads(item["output"]) for item in history if item["type"]=="function_call_output"}


def checklist():
    return [
        {"content":"Inspect sample","status":"completed","evidence":"Read the fixture."},
        {"content":"Summarize results","status":"in_progress","evidence":""},
    ]


class WorkspaceRecoveryTest(unittest.TestCase):
    def test_checklist_schema_is_typed_and_legacy_string_is_still_valid(self):
        native=next(tool for tool in workspace_tools()[0]["tools"] if tool["name"]=="update_checklist")
        flat=next(tool["function"] for tool in flat_function_tools()
                  if tool["function"]["name"]=="workspace__update_checklist")
        self.assertTrue(native["strict"])
        self.assertEqual(native["parameters"],flat["parameters"])
        shape=native["parameters"]["properties"]["entries"]
        self.assertEqual(shape["type"],"array")
        self.assertEqual(set(shape["items"]["required"]),{"content","status","evidence"})
        self.assertIs(shape["items"]["additionalProperties"],False)
        for payload in (checklist(),json.dumps(checklist())):
            self.assertEqual(parse_checklist(validate_tool_args("update_checklist",{"entries":payload})["entries"]),checklist())
        for bad in (
            {"content":"Single row","status":"pending","evidence":""},
            [{"content":"Incomplete evidence","status":"completed","evidence":""},checklist()[1]],
            [dict(checklist()[0],unexpected=True),checklist()[1]],
        ):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                validate_tool_args("update_checklist",{"entries":bad})

    def test_bad_shape_gets_typed_retry_and_corrected_batch_executes_once(self):
        first=call("update_checklist",{"entries":{"legacyWrong":"value-not-in-error"}},"call_original")
        next_call=call("update_checklist",{"entries":checklist()},"call_corrected")
        asks=[]
        handled=[]
        def provider(history, allowed, _check):
            asks.append((list(history),allowed))
            return ([first],[next_call],[])[len(asks)-1]
        def handler(action,args):
            handled.append((action,args))
            return {"status":"complete","result":{"items":2}}
        stream_workspace([],provider,threading.Event(),handler,max_requests=4)
        self.assertEqual(handled,[("update_checklist",{"entries":checklist()})])
        self.assertIn(first,asks[1][0])  # Preserve the genuine call item and its ID.
        bad=outputs(asks[1][0])["call_original"]
        self.assertEqual(bad["code"],"workspace_tool_invalid_arguments")
        self.assertEqual(bad["status"],"invalid_arguments")
        self.assertIs(bad["retry"],True)
        self.assertNotIn("value-not-in-error",json.dumps(bad))
        self.assertEqual(outputs(asks[2][0])["call_corrected"]["result"],{"items":2})

    def test_invalid_batch_never_executes_valid_peers_regardless_of_order(self):
        before=call("create",{"path":"fixture.txt","text":"sample"},"before")
        malformed=call("spawn_subagent",{"role":"Review","task":"Fixture","model":{"id":"nested"}},"bad")
        after=call("update",{"path":"fixture.txt","text":"new sample","expected_hash":"0"*64},"after")
        requests=[]
        def provider(history,allowed,_check):
            requests.append((list(history),allowed))
            return [before,malformed,after] if len(requests)==1 else []
        stream_workspace([],provider,threading.Event(),lambda *_:self.fail("mixed batch executed"))
        self.assertEqual({k:v["code"] for k,v in outputs(requests[-1][0]).items()},
            {"before":"workspace_tool_batch_blocked","bad":"workspace_tool_invalid_arguments",
             "after":"workspace_tool_batch_blocked"})

    def test_calls_with_bad_envelopes_duplicate_ids_or_unsafe_args_stay_fatal(self):
        valid=call("create",{"path":"fixture.txt","text":"never written"},"same")
        invalid_cases=[
            call("read",{"path":"sample.txt"},"same"),
            call("read",{"path":"sample.txt"},"bad ID"),
            call("read",{"path":"sample.txt"},"new",namespace="different"),
            call("read",{"path":"sample.txt"},"new",caller={"type":"delegated"}),
            call("read",{"path":"sample.txt"},"new",status="in_progress"),
            call("read",{"path":"sample.txt"},"new",arguments={"path":"not-wire-string"}),
            call("read",{"path":"sample.txt"},"new",arguments="\ud800"),
            call("read",{"path":"sample.txt"},"new",arguments="x"*9000),
            call("run_command",{"command":42,"cwd":""},"new"),
            call("browser",{"action":"not-allowed","url":"","selector":"","value":""},"new"),
        ]
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid["name"],id=invalid["call_id"]),self.assertRaisesRegex(SignInError,"workspace_tool_invalid"):
                stream_workspace([],lambda *_:[valid,invalid],threading.Event(),lambda *_:self.fail("fatal batch executed"))

    def test_one_retry_policy_for_bad_read_then_summary_without_tools(self):
        asks=[]
        def provider(history,allowed,_check):
            asks.append((list(history),allowed))
            if len(asks)<3:
                return [call("read_range",{"path":"sample.txt","offset":2},f"offset_{len(asks)}")]
            return []
        stream_workspace([],provider,threading.Event(),lambda *_:self.fail("bad cursor executed"))
        self.assertEqual([allowed for _,allowed in asks],[True,True,False])
        replies=outputs(asks[-1][0])
        self.assertIs(replies["offset_1"]["retry"],True)
        self.assertIs(replies["offset_2"]["retry"],False)

    def test_duplicate_bad_id_is_rejected_across_rounds(self):
        item=call("read",{"path":17},"repeat")
        with self.assertRaisesRegex(SignInError,"workspace_tool_invalid"):
            stream_workspace([],lambda *_:[item],threading.Event(),lambda *_:self.fail("duplicate was executed"))

    def test_guard_wins_after_receiving_malformed_result(self):
        stop=threading.Event()
        def provider(*args):
            stop.set()
            return [call("read",{"path":17},"cancelled")]
        with self.assertRaisesRegex(SignInError,"cancelled"):
            stream_workspace([],provider,stop,lambda *_:self.fail("cancelled action was executed"))

    def test_synthetic_native_transport_keeps_final_answer_after_tool_argument_error(self):
        bodies=[]
        emitted=[]
        def sse(*events):
            return io.BytesIO(b"".join(b"data: "+json.dumps(event).encode()+b"\n\n" for event in events))
        def opener(request,timeout):
            self.assertEqual(request.full_url,"https://api.openai.com/v1/responses")
            payload=json.loads(request.data)
            bodies.append(payload)
            if len(bodies)==1:
                invalid=call("spawn_subagent",{"task":"Missing role","model":"fixture"},"native_1")
                return sse({"type":"response.completed","response":{"output":[invalid]}})
            return sse({"type":"response.output_text.delta","delta":"Final answer preserved."},
                       {"type":"response.completed","response":{"output":[]}})
        transport=PlanTransport(opener=opener)
        transport.stream("fake-key","gpt-6.2-astra",[],emitted.append,threading.Event(),
                         workspace_handler=lambda *_:self.fail("native handler was executed"),workspace_guard=lambda:None)
        self.assertEqual(emitted,["Final answer preserved."])
        self.assertEqual(len(bodies),2)
        self.assertEqual(outputs(bodies[1]["input"])["native_1"]["status"],"invalid_arguments")
        self.assertFalse(any(body["store"] for body in bodies))
