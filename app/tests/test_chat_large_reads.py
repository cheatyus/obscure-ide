
import json
import tempfile
import threading
import unittest
from pathlib import Path

from chat_workspace import ChatWorkspace, ChatWorkspaceError, READ_PAGE_BYTES
from chat_workspace_tools import MAX_RESULT_BYTES, MAX_TOTAL_RESULT_BYTES, stream_workspace, validate_tool_args

class LargeReadRegression(unittest.TestCase):
    def test_turn_reads_76kb_file_before_answering(self):
        with tempfile.TemporaryDirectory(prefix="Obscure-large-read-") as d:
            root=Path(d)
            raw=("x"*(READ_PAGE_BYTES-2)+"🙂\n"+("linha com acento ç\n"*2800)).encode()
            (root/"Example.tsx").write_bytes(raw)
            workspace=ChatWorkspace(root)
            try:
                pieces=[]
                seen_offsets=[]
                def ask(history, tools, check):
                    if not pieces:
                        name,args="read",{"path":"Example.tsx"}
                    else:
                        page=json.loads(history[-1]["output"])["result"]
                        cursor=page["next_offset"]
                        if cursor is None:
                            self.assertTrue(tools)
                            return [{"type":"message","content":"Answer based on complete read"}]
                        name,args="read_range",{"path":"Example.tsx","offset":cursor}
                    return [{"type":"function_call","name":name,"namespace":"workspace",
                             "call_id":f"part_{len(pieces)}","arguments":json.dumps(args)}]
                def act(action,args):
                    result=workspace.request("automatic","read",args["path"],read_offset=int(args.get("offset","0")))
                    seen_offsets.append(result["result"]["offset"])
                    pieces.append(result["result"]["text"])
                    self.assertLess(len(json.dumps(result,ensure_ascii=False).encode()),MAX_RESULT_BYTES)
                    return result
                stream_workspace([],ask,threading.Event(),act)
                self.assertEqual("".join(pieces).encode(),raw)
                self.assertGreater(len(pieces),3)
                self.assertEqual(seen_offsets[1],READ_PAGE_BYTES-2)
            finally:
                workspace.close()

    def test_scope_and_sensitive_crossing_boundary_are_not_relaxed(self):
        with tempfile.TemporaryDirectory(prefix="Obscure-large-guard-") as d:
            root=Path(d)
            (root/"sample.txt").write_bytes(b"x"*(READ_PAGE_BYTES-12)+b"-----BEGIN PRIVATE KEY-----"+b"x"*80000)
            workspace=ChatWorkspace(root)
            try:
                with self.assertRaises(ChatWorkspaceError):
                    workspace.request("automatic","read","sample.txt",read_offset=0)
                with self.assertRaises(ValueError):
                    validate_tool_args("read_range",{"path":"../sample.txt","offset":"10"})
                with self.assertRaises(ValueError):
                    validate_tool_args("read_range",{"path":"sample.txt","offset":"-10"})
                (root/"normal.txt").write_text("outside network call", encoding="utf-8")
                request=workspace.request("request","read","normal.txt",read_offset=0)
                self.assertEqual(request["status"],"approval_required")
                self.assertEqual(workspace.approve(request["approval_id"])["result"]["text"],"outside network call")
            finally:
                workspace.close()

    def test_context_budget_reserves_a_text_only_round(self):
        log=[]
        def roundtrip(history, allow_tools, check):
            log.append(allow_tools)
            if not allow_tools:
                self.assertIn("Answer the user directly",history[-1]["output"])
                return [{"type":"message","content":"Partial answer"}]
            return [{"type":"function_call","name":"read","call_id":f"r_{len(log)}","arguments":'{"path":"big.txt"}'}]
        def response(action,args):
            return {"status":"complete","result":{"text":"a"*(60*1024)}}
        stream_workspace([],roundtrip,threading.Event(),response)
        self.assertFalse(log[-1])
        self.assertLess(len(log),15)

if __name__=="__main__":
    unittest.main()
