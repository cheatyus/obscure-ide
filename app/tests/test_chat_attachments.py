"""Synthetic local attachment tests; no real user files or provider requests."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from chat_attachments import ChatAttachmentError, ChatAttachments, MAX_ATTACHMENT_BYTES
from preview import open_regular_readonly


class ChatAttachmentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.items = ChatAttachments()

    def make(self, name, contents):
        path = self.root / name
        path.write_bytes(contents)
        return path

    def pick(self, *files):
        return self.items.stage(lambda: files)

    def problem(self, code, call, *args):
        with self.assertRaises(ChatAttachmentError) as failure:
            call(*args)
        self.assertEqual(failure.exception.code, code)
        return str(failure.exception)

    def test_native_snapshot_metadata_has_no_contents_or_paths(self):
        first = b"\xef\xbb\xbf" + "título\r\nlinha privada".encode()
        file = self.make("leitura.Md", first)
        rows = self.pick(str(file))
        self.assertEqual(rows, [{
            "id": rows[0]["id"], "name": "leitura.Md", "size": len(first), "kind": "text", "mime": "text/plain",
        }])
        self.assertNotIn(str(self.root), repr(rows))
        self.assertNotIn("privada", repr(rows))
        file.write_bytes(b"not the selected snapshot")
        file.unlink()
        selected, = self.items.select([rows[0]["id"]])
        self.assertEqual(selected.text, "título\r\nlinha privada")
        self.assertNotIn("privada", repr(selected))

    def test_cancel_and_no_path_or_forged_selection(self):
        for value in (None, [], ()):
            self.assertEqual(self.items.stage(lambda: value), [])
        self.assertEqual(self.items.select(None), ())
        self.assertEqual(self.items.select([]), ())
        self.problem("path", self.items.stage, lambda: "a file path is not a native picker result")
        self.problem("missing", self.items.select, [str(self.root / "unpicked.txt")])
        self.problem("missing", self.items.select, ["a" * 32])
        self.problem("missing", self.items.select, [{"path": "C:\\fake.txt", "text": "inject"}])

    def test_store_removal_and_clear_make_tokens_unusable(self):
        ids = [row["id"] for row in self.pick(self.make("one.txt", b"one"), self.make("two.py", b"two"))]
        self.assertEqual([s.name for s in self.items.select(ids[::-1])], ["two.py", "one.txt"])
        self.assertFalse(self.items.remove("invented"))
        self.assertTrue(self.items.remove(ids[0]))
        self.assertFalse(self.items.remove(ids[0]))
        self.problem("missing", self.items.select, ids)
        self.problem("missing", self.items.select, [ids[1], ids[1]])
        self.items.clear()
        self.problem("missing", self.items.select, [ids[1]])

    def test_invalid_or_private_types_are_rejected_without_file_reads(self):
        unsupported = ("screenshot.png", "recording.wav", "backup.zip", "key.pem", "sample.exe")
        private = (".env", ".env.production", ".env.user.json", "credentials.json", "secrets.json")
        with patch("chat_attachments.open_regular_readonly") as reader:
            for filename in unsupported:
                with self.subTest(filename=filename):
                    self.problem("format", self.pick, self.root / filename)
            for filename in private:
                with self.subTest(filename=filename):
                    self.problem("private", self.pick, self.root / filename)
            reader.assert_not_called()

    def test_reject_invalid_utf8_binary_empty_and_directory(self):
        for raw in (b"\xff\xfe", b"null\0here", b"escape\x1bhere", b" \t\r\n", b"\xef\xbb\xbf"):
            with self.subTest(raw=raw):
                self.problem("format", self.pick, self.make("invalid.md", raw))
        folder = self.root / "folder.md"
        folder.mkdir()
        self.problem("path", self.pick, folder)

    def test_reject_ambiguous_relative_remote_device_and_alt_stream_paths(self):
        for path in ("relative.txt", r"\\server\share\remote.txt", r"\\?\C:\device.txt", "//server/share/a.txt",
                     self.root / ".." / "escaped.md", self.root / "data.txt:private.txt",
                     self.root / "untrusted\u202e.txt", self.root / "NUL.txt"):
            with self.subTest(path=path):
                self.problem("path", self.pick, path)

    def test_size_and_count_limits_are_atomic(self):
        small = self.make("small.md", b"ok")
        large1 = self.make("large1.txt", b"a" * MAX_ATTACHMENT_BYTES)
        large2 = self.make("large2.txt", b"b" * MAX_ATTACHMENT_BYTES)
        huge = self.make("huge.txt", b"c" * (MAX_ATTACHMENT_BYTES + 1))
        self.problem("bytes", self.pick, huge)
        self.problem("bytes", self.pick, small, large1, large2)
        rows = self.pick(large1, large2)
        self.assertEqual(len(rows), 2)
        self.problem("bytes", self.pick, small)
        self.items.clear()
        self.problem("count", self.pick, *(small for _ in range(6)))
        smalls = [self.make(f"small{i}.md", b"x") for i in range(5)]
        self.assertEqual(len(self.pick(*smalls)), 5)
        with patch("chat_attachments.open_regular_readonly") as reader:
            self.problem("count", self.pick, small)
            reader.assert_not_called()

    def test_dropped_memory_attachments_enforce_same_rules(self):
        rows = self.items.stage_memory([{"name": "note.ts", "text": "export const ok = 1;\n"}])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "note.ts")
        self.problem("private", self.items.stage_memory, [{"name": ".env", "text": "SECRET=1"}])
        self.problem("format", self.items.stage_memory, [{"name": "photo.png", "text": "fake"}])
        self.problem("path", self.items.stage_memory, [{"name": "dir/note.ts", "text": "bad"}])

    def test_file_changed_mid_snapshot_has_no_slot_or_raw_path(self):
        picked = self.make("picked.txt", b"original")

        @contextmanager
        def mutate(path):
            with open_regular_readonly(path) as result:
                yield result[0], result[1] + 1  # Size disagrees with the held identity.

        with patch("chat_attachments.open_regular_readonly", mutate):
            message = self.problem("changed", self.pick, picked)
            self.assertNotIn(str(picked), message)
        self.assertEqual(len(self.pick(picked)), 1)

    def test_clear_racing_a_native_picker_does_not_stage_or_open(self):
        path = self.make("not-staged.txt", b"abc")

        def pick_then_close():
            self.items.clear()
            return [path]

        with patch("chat_attachments.open_regular_readonly") as reader:
            self.problem("missing", self.items.stage, pick_then_close)
            reader.assert_not_called()

    def test_reject_file_and_parent_links_before_accessing_the_target(self):
        source = self.make("selected.txt", b"test content")
        elsewhere = self.root / "somewhere"
        elsewhere.mkdir()
        (elsewhere / "unselected.txt").write_bytes(b"should never be opened")
        link = self.root / "alias.txt"
        folder_link = self.root / "linked"
        try:
            link.symlink_to(source)
            folder_link.symlink_to(elsewhere, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("native symlinks may require additional Windows permission")
        with patch("chat_attachments.open_regular_readonly") as reader:
            self.problem("path", self.pick, link)
            self.problem("path", self.pick, folder_link / "unselected.txt")
            reader.assert_not_called()

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX test for named pipes")
    def test_reject_pipe_without_waiting_for_a_reader(self):
        pipe = self.root / "pipe.txt"
        os.mkfifo(pipe)
        self.problem("path", self.pick, pipe)


if __name__ == "__main__":
    unittest.main()
