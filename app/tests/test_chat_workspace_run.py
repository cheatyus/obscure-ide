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
