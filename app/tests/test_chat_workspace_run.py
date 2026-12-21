"""Exercise R7 workspace action review with real scratch files and a fake adapter."""
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from chat_workspace import ChatWorkspace
from chat_workspace_run import WorkspaceRun

@unittest.skipUnless(os.name == "nt", "Native safe writes target Windows")
class WorkspaceRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="Obscure-workspace-fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.broker=ChatWorkspace(self.root)
        self.addCleanup(self.broker.close)
        self.stop=threading.Event()
        self.live=True

    def worker(self, run, action, args):
        reports=[]
        def execute():
            try: reports.append(run.call(action,args))
            except InterruptedError: reports.append("interrupted")
        job=threading.Thread(target=execute,daemon=True)
        job.start()
        end=time.monotonic()+2
        while run.snapshot()["pending"] is None and job.is_alive() and time.monotonic()<end:
            time.sleep(.01)
        return job,reports

    def run_for(self,mode):
        run=WorkspaceRun(self.broker,mode,lambda:self.live)
        run.attach(self.stop)
        return run

    def test_approval_then_real_create_with_receipt(self):
        run=self.run_for("automatic")
        job,reports=self.worker(run,"create",{"path":"sample.txt","text":"one\ntwo\n"})
        pending=run.snapshot()["pending"]
        self.assertFalse((self.root/"sample.txt").exists())
        self.assertEqual(pending["preview"]["added"],2)
        with self.assertRaises(ValueError): run.decide("untrusted",True)
        run.decide(pending["id"],True)
        job.join(2)
        self.assertEqual(reports[0]["status"],"complete")
        self.assertEqual((self.root/"sample.txt").read_text(),"one\ntwo\n")
        self.assertEqual(run.snapshot()["changes"][0]["path"],"sample.txt")
        self.assertIsNone(run.snapshot()["pending"])
        another=self.run_for("turbo")
        another.call("create",{"path":"later.txt","text":"later"})
        self.assertEqual([row["path"] for row in another.snapshot()["changes"]],["later.txt"])

    def test_block_or_revoke_does_not_write(self):
        run=self.run_for("request")
        job,reports=self.worker(run,"create",{"path":"blocked.txt","text":"never"})
        run.decide(run.snapshot()["pending"]["id"],False)
        job.join(2)
        self.assertEqual(reports[0]["status"],"blocked")
        self.assertFalse((self.root/"blocked.txt").exists())
        run=self.run_for("automatic")
        job,reports=self.worker(run,"create",{"path":"revoked.txt","text":"never"})
        self.live=False
        job.join(2)
        self.assertEqual(reports,["interrupted"])
        self.assertFalse((self.root/"revoked.txt").exists())

    def test_full_access_run_executes_command_and_tracks_receipt(self):
        pc_broker=ChatWorkspace(self.root, allow_pc=True)
        self.addCleanup(pc_broker.close)
        run=WorkspaceRun(pc_broker,"full_access",lambda:self.live)
        handler=run.attach(self.stop)
        self.assertTrue(handler.allow_pc)
        res=handler("run_command",{"command":"Write-Output 'run-receipt'","cwd":""})
        self.assertEqual(res["status"],"complete")
        self.assertIn("run-receipt",res["result"]["stdout"])
        snap=run.snapshot()
        self.assertEqual(len(snap["commands"]),1)
        self.assertEqual(snap["commands"][0]["exit_code"],0)
        self.assertTrue(any(act["kind"]=="run" and act["status"]=="done" for act in snap["activities"]))

    def test_change_receipts_include_diff_preview_and_script_side_effects(self):
        pc_broker=ChatWorkspace(self.root, allow_pc=True)
        self.addCleanup(pc_broker.close)
        run=WorkspaceRun(pc_broker,"full_access",lambda:self.live)
        handler=run.attach(self.stop)
        handler("create",{"path":"app.py","text":"print(1)\n"})
        handler("run_command",{"command":"python -c \"open('generated.py','w').write('a = 1\\nb = 2\\n')\"","cwd":""})
        snap=run.snapshot()
        by_path={row["path"]:row for row in snap["changes"]}
        self.assertEqual(by_path["app.py"]["action"],"create")
        self.assertIn("+print(1)",by_path["app.py"]["diff"])
        self.assertIn("generated.py",by_path)
        self.assertEqual(by_path["generated.py"]["added"],2)
        self.assertEqual(by_path["generated.py"]["after"],"a = 1\nb = 2\n")

    def test_list_folder_details_terminal_and_problems_tools(self):
        (self.root/"sub").mkdir()
        (self.root/"sub"/"inside.py").write_text("x = 1\ny = 2\n",encoding="utf-8")
        broker=ChatWorkspace(self.root)
        self.addCleanup(broker.close)
        run=WorkspaceRun(
            broker,"automatic",lambda:self.live,
            terminal_reader=lambda:[{"id":"term-1","label":"PowerShell","running":True,"output":"Traceback error\n"}],
            problems_reader=lambda:[{"severity":"error","file":"sub/inside.py","line":4,"message":"SyntaxError"}],
        )
        handler=run.attach(self.stop)
        listed=handler("list",{"path":"sub"})
        self.assertEqual(listed["status"],"complete")
        read_res=handler("read",{"path":"sub/inside.py"})
        self.assertEqual(read_res["status"],"complete")
        term=handler("read_terminal",{})
        self.assertEqual(term["status"],"complete")
        self.assertEqual(term["result"]["sessions"][0]["label"],"PowerShell")
        probs=handler("read_problems",{})
        self.assertEqual(probs["status"],"complete")
        self.assertEqual(probs["result"]["problems"][0]["message"],"SyntaxError")
        snap=run.snapshot()
        by_kind={act["kind"]:act for act in snap["activities"]}
        self.assertEqual(by_kind["list"]["target"],"sub/")
        self.assertIn("inside.py",by_kind["list"]["items"])
        self.assertEqual(by_kind["read"]["line_start"],1)
        self.assertEqual(by_kind["read"]["line_end"],2)
        self.assertIn("x = 1",by_kind["read"]["text"])
        self.assertEqual(by_kind["analyze"]["target"],"Aba Problemas")
        self.assertEqual(by_kind["run"]["target"],"Aba Terminal")

    def test_external_path_normalizes_leading_windows_drive_slash_without_duplicate(self):
        run=self.run_for("full_access")
        run.begin_external_tracking()
        target=self.root/"norm_test.py"
        target.write_text("print('hi')\n",encoding="utf-8")
        acp_prefixed="/"+target.as_posix()
        run.record_external_change(acp_prefixed,before=None,after="print('hi')\n",action="create")
        run.record_activity("step-r1",kind="read",title="Read norm_test.py",target=acp_prefixed,status="done")
        run.sync_external_changes()
        snap=run.snapshot()
        self.assertEqual([c["path"] for c in snap["changes"]],["norm_test.py"])
        self.assertEqual(snap["activities"][-1]["target"],"norm_test.py")
