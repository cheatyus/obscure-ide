"""Optional smoke for a short, synthetic Node script on its own loopback debugger."""
import importlib.util
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from node_inspector import Controller


class InspectorTests(unittest.TestCase):
    def test_scope_rejects_non_loopback(self):
        for url in ("ws://example.test:1234/c1640a94-24c2-11ee-be56-0242ac120002",
                    "ws://127.0.0.1:1/different-path", "http://127.0.0.1:1/"):
            with self.assertRaises(ValueError):
                Controller(url)

    @unittest.skipUnless(shutil.which("node") and importlib.util.find_spec("websocket"),
                         "Node e websocket-client necessários")
    def test_starts_paused_and_continues_real_child(self):
        with tempfile.TemporaryDirectory() as staging:
            sample = Path(staging) / "sample.js"
            sample.write_text("const total = 3;\ndebugger;\nconsole.log(total);\n", encoding="utf-8")
            env = {k:v for k,v in os.environ.items() if k.upper() not in {"NODE_OPTIONS","NODE_PATH"}}
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            proc = subprocess.Popen([shutil.which("node"), "--inspect-brk=127.0.0.1:0", "--", str(sample)],
                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                      cwd=staging, env=env, text=True, creationflags=flags)
            inbox = queue.Queue()
            def get_banner():
                for line in proc.stderr:
                    if found := re.search(r"Debugger listening on (ws://127\.0\.0\.1:\d+/[0-9a-f-]{36})", line):
                        inbox.put(found[1])
                        return
            threading.Thread(target=get_banner, daemon=True).start()
            debugger = None
            try:
                debugger = Controller(inbox.get(timeout=5))
                def wait_for_pause(minline):
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        state = debugger.state()
                        if state["paused"] and state["line"] >= minline:
                            return state
                        time.sleep(.025)
                    self.fail(f"No Node pause for line >= {minline}: {debugger.state()}")
                self.assertTrue(wait_for_pause(1)["file"].endswith("sample.js"))
                self.assertTrue(debugger.act("continue"))
                self.assertEqual(wait_for_pause(2)["line"], 2)
                self.assertTrue(debugger.act("continue"))
                debugger.close()
                out, _ = proc.communicate(timeout=5)
                self.assertEqual(out.strip(), "3")
                self.assertEqual(proc.returncode, 0)
            finally:
                if debugger:
                    debugger.close()
                if proc.poll() is None:
                    proc.kill()  # This is only the isolated synthetic fixture.
                    proc.communicate(timeout=5)
