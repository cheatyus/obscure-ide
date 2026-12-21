from hashlib import sha256
import os
import subprocess
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from chat_workspace import ChatWorkspace, ChatWorkspaceError, MAX_BYTES, MAX_LIST


class ChatWorkspaceTest(unittest.TestCase):
    def setUp(self):
        # Paths contain only synthetic test files; never point the broker at a real project.
        base = Path.home() / "AppData" / "Local" / "Temp" if os.name == "nt" else None
        scratch = tempfile.TemporaryDirectory(prefix="obscure-chat-workspace-", dir=base)
        self.addCleanup(scratch.cleanup)
        parent = Path(scratch.name)
        self.root = parent / "workspace"
        self.root.mkdir()
        self.outside = parent / "external"
        self.outside.mkdir()
        self.file = self.root / "code.py"
        self.file.write_bytes(b"old\nsame\n")
        self.broker = ChatWorkspace(self.root)
        self.addCleanup(self.broker.close)

    def error(self, code, method, *args, **kwargs):
        with self.assertRaises(ChatWorkspaceError) as trap:
            method(*args, **kwargs)
        self.assertEqual(trap.exception.code, code, trap.exception)

    def read(self, mode="automatic"):
        return self.broker.request(mode, "read", "code.py")["result"]

    def test_only_scoped_text_paths_allowed(self):
        for unsafe in ("../external/external.txt", "/external/file.txt", r"C:\Windows\win.ini",
                       r"\\server\share\file.txt", r"\\?\C:\secret.txt", "code.py:alternate",
                       "a//code.py", "code.py.", "LPT1.txt", "CON .txt", "ab~1.py", "folder/./code.py"):
            with self.subTest(unsafe=unsafe):
                self.error("path", self.broker.request, "automatic", "read", unsafe)
        for unsafe in (".env", ".git/config", "auth/credentials.json", "private/code.py", "secrets.txt"):
            with self.subTest(unsafe=unsafe):
                self.error("private", self.broker.request, "automatic", "read", unsafe)
        self.error("path", self.broker.request, "automatic", "read", "file.exe")
        self.error("action", self.broker.request, "turbo", "cmd", "code.py")
        self.error("action", self.broker.request, "automatic", "windows_version", text="ver & unwanted")
        self.error("mode", self.broker.request, "unrestricted", "list", "")
        self.error("workspace", ChatWorkspace, self.root.anchor)
        self.error("workspace", ChatWorkspace, Path.home())

    def test_request_view_read_does_not_disclose_until_approved(self):
        request = self.broker.request("request", "read", "code.py")
        self.assertEqual(request["result"], {"path":"code.py"})
        self.assertEqual(request["status"], "approval_required")
        identifier = request["approval_id"]
        self.assertEqual(self.broker.preview(identifier)["operation"], "read")
        self.assertNotIn("before", self.broker.preview(identifier))
        approved = self.broker.approve(identifier)
        self.assertEqual(approved["result"], {"path":"code.py","text":"old\nsame\n",
                                            "sha256":sha256(b"old\nsame\n").hexdigest()})
        self.error("expired", self.broker.approve, identifier)
        pending = self.broker.request("request", "list")
        self.assertTrue(self.broker.reject(pending["approval_id"]))
        self.error("expired", self.broker.approve, pending["approval_id"])

    def test_block_private_content_binary_and_large_files(self):
        (self.root / "notes.txt").write_text("-----BEGIN PRIVATE KEY-----", encoding="utf-8")
        (self.root / "blob.txt").write_bytes(b"\0x")
        (self.root / "large.txt").write_bytes(b"x" * (MAX_BYTES + 1))
        for code, name in (("private", "notes.txt"), ("size", "blob.txt"), ("size", "large.txt")):
            self.error(code, self.broker.request, "automatic", "read", name)

    def test_hard_link_is_neither_listed_nor_read(self):
        external = self.outside / "info.txt"
        external.write_text("outside", encoding="utf-8")
        os.link(external, self.root / "alias.txt")
        listed = self.broker.request("automatic", "list")["result"]
        self.assertNotIn("alias.txt", [item["name"] for item in listed["entries"]])
        self.error("unavailable", self.broker.request, "automatic", "read", "alias.txt")

    def test_symlink_and_replaced_root_cannot_redirect_reads(self):
        external = self.outside / "code.py"
        external.write_text("outside", encoding="utf-8")
        new = self.root / "link"
        junction = False
        try:
            os.symlink(self.outside, new, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            # In test-only synthetic folders, a junction exercises the same
            # reparse check without requiring a system privilege for symlinks.
            ps = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            env = dict(os.environ, OBSCURE_TEST_LINK=str(new), OBSCURE_TEST_TARGET=str(self.outside))
            subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command",
                            "New-Item -ErrorAction Stop -ItemType Junction "
                            "-Path $env:OBSCURE_TEST_LINK -Target $env:OBSCURE_TEST_TARGET | Out-Null"],
                           check=True, env=env, capture_output=True, timeout=15)
            junction = True
        try:
            self.error("unavailable", self.broker.request, "automatic", "read", "link/code.py")
            self.error("workspace", ChatWorkspace, new)
        finally:
            if junction:
                new.rmdir()
            else:
                new.unlink()

    def test_replaced_workspace_root_is_rejected(self):
        self.root.rename(self.root.with_name("old"))
        self.root.mkdir()
        (self.root / "code.py").write_text("replacement", encoding="utf-8")
        self.error("workspace", self.broker.request, "automatic", "read", "code.py")

    def test_list_projection_and_bounded_fanout(self):
        (self.root / ".env").write_text("not shown", encoding="utf-8")
        (self.root / "build").mkdir()
        for i in range(MAX_LIST + 5):
            (self.root / f"item-{i}.txt").touch()
        listed = self.broker.request("automatic", "list")["result"]
        self.assertTrue(listed["truncated"])
        self.assertEqual(len(listed["entries"]), MAX_LIST)
        self.assertFalse(any(row["name"] in (".env","build") for row in listed["entries"]))

    def test_expiry_and_close_discard_pending_proposals(self):
        pending = self.broker.request("request","read","code.py")
        with patch("chat_workspace.time.monotonic", return_value=time.monotonic()+700):
            self.error("expired",self.broker.approve,pending["approval_id"])
        self.broker.close()
        self.error("workspace",self.broker.request,"automatic","list","")

    @unittest.skipUnless(os.name=="nt","Native Windows writes only.")
    def test_create_review_and_turbo_create_undo(self):
        target = self.root / "notes.md"
        manual = self.broker.request("automatic","create","notes.md",text="line one\nline two\n")
        self.assertFalse(target.exists())
        self.assertEqual(manual["result"],{"path":"notes.md","added":2,"removed":0})
        self.assertEqual(self.broker.preview(manual["approval_id"])["after"],"line one\nline two\n")
        applied = self.broker.approve(manual["approval_id"])["result"]
        self.assertEqual(target.read_bytes(),b"line one\nline two\n")
        self.assertEqual(self.broker.changes(),[dict(manual["result"],id=applied["id"])])
        self.assertEqual(self.broker.change_path(applied["id"]),target)
        self.broker.undo(applied["id"])
        self.assertFalse(target.exists())
        auto = self.broker.request("turbo","create","notes.md",text="new\n")
        self.assertEqual(auto["status"],"complete")
        self.assertEqual(target.read_bytes(),b"new\n")
        self.error("exists",self.broker.request,"turbo","create","notes.md",text="overwrite")
        self.assertEqual(target.read_bytes(),b"new\n")
        self.error("private",self.broker.request,"turbo","create","AGENTS.md",text="instruction")
        self.error("private",self.broker.request,"turbo","create","package.json",text="{}")

    @unittest.skipUnless(os.name=="nt","Native Windows writes only.")
    def test_update_stays_reviewed_and_undo_refuses_later_change(self):
        digest = self.read()["sha256"]
        request = self.broker.request("turbo","update","code.py",text="new\nsame\n",expected_hash=digest)
        self.assertEqual(request["status"],"approval_required")
        self.assertEqual(request["result"],{"path":"code.py","added":1,"removed":1})
        self.assertEqual(self.file.read_bytes(),b"old\nsame\n")
        result = self.broker.approve(request["approval_id"])["result"]
        self.assertEqual(self.file.read_bytes(),b"new\nsame\n")
        self.broker.undo(result["id"])
        self.assertEqual(self.file.read_bytes(),b"old\nsame\n")
        request = self.broker.request("automatic","update","code.py",text="new\nsame\n",expected_hash=digest)
        result = self.broker.approve(request["approval_id"])["result"]
        self.file.write_bytes(b"later edit\n")
        self.error("changed",self.broker.undo,result["id"])
        self.error("changed",self.broker.change_path,result["id"])
        self.assertEqual(self.file.read_bytes(),b"later edit\n")

    @unittest.skipUnless(os.name=="nt","Native Windows writes only.")
    def test_hash_and_file_identity_guard_before_apply(self):
        self.error("not_read",self.broker.request,"turbo","update","code.py",
                   text="x",expected_hash=sha256(b"old\nsame\n").hexdigest())
        digest=self.read()["sha256"]
        request = self.broker.request("automatic","update","code.py",text="overwritten",expected_hash=digest)
        moved = self.root / "old.py"
        self.file.rename(moved)
        self.file.write_bytes(b"old\nsame\n")  # Same hash, different native identity.
        self.error("changed",self.broker.approve,request["approval_id"])
        self.error("expired",self.broker.approve,request["approval_id"])
        self.assertEqual(self.file.read_bytes(),b"old\nsame\n")
        self.assertEqual(moved.read_bytes(),b"old\nsame\n")

    @unittest.skipUnless(os.name=="nt","Native Windows writes only.")
    def test_update_preserves_utf8_bom_and_crlf(self):
        self.file.write_bytes(b"\xef\xbb\xbfold\r\nsame\r\n")
        digest=self.read()["sha256"]
        request=self.broker.request("request","update","code.py",text="new\nsame\n",expected_hash=digest)
        self.assertEqual(request["result"],{"path":"code.py","added":1,"removed":1})
        identifier=self.broker.approve(request["approval_id"])["result"]["id"]
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfnew\r\nsame\r\n")
        self.broker.undo(identifier)
        self.assertEqual(self.file.read_bytes(),b"\xef\xbb\xbfold\r\nsame\r\n")


    @unittest.skipUnless(os.name=="nt","Native Windows writes only.")
    def test_nested_create_delete_and_run_command_modes(self):
        nested = self.broker.request("turbo","create","nested/dir/hello.py",text="print('ok')\n")
        self.assertEqual(nested["status"],"complete")
        self.assertEqual((self.root/"nested"/"dir"/"hello.py").read_text(),"print('ok')\n")

        cmd_req = self.broker.request("turbo","run_command",command="Write-Output 'hello-cmd'")
        self.assertEqual(cmd_req["status"],"approval_required")
        self.assertEqual(self.broker.preview(cmd_req["approval_id"])["command"],"Write-Output 'hello-cmd'")
        cmd_res = self.broker.approve(cmd_req["approval_id"])["result"]
        self.assertEqual(cmd_res["exit_code"],0)
        self.assertIn("hello-cmd",cmd_res["stdout"])

        self.error("mode",self.broker.request,"full_access","list","")

        pc_broker = ChatWorkspace(self.root, allow_pc=True)
        self.addCleanup(pc_broker.close)
        ext_file = self.outside / "package.json"
        created = pc_broker.request("full_access","create",str(ext_file),text='{"name":"ok"}\n')
        self.assertEqual(created["status"],"complete")
        self.assertEqual(ext_file.read_text(),'{"name":"ok"}\n')
        updated = pc_broker.request("full_access","update",str(ext_file),text='{"name":"updated"}\n',expected_hash="")
        self.assertEqual(updated["status"],"complete")
        self.assertEqual(ext_file.read_text(),'{"name":"updated"}\n')
        ran = pc_broker.request("full_access","run_command",command="Write-Output 'full-ok'",cwd=str(self.outside))
        self.assertEqual(ran["status"],"complete")
        self.assertIn("full-ok",ran["result"]["stdout"])
        deleted = pc_broker.request("full_access","delete",str(ext_file))
        self.assertEqual(deleted["status"],"complete")
        self.assertFalse(ext_file.exists())
