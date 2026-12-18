from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bridge import Api, NativeFiles
import hex_search


class HexSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.path = base / "sample.bin"
        self.path.touch()
        self.native = NativeFiles(None, base / "settings")
        self.id = self.native.grant(self.path)["id"]
        self.api = Api(self.native)

    def find(self, query, mode="hex", offset=0, direction="next"):
        reply = self.api.find_bytes(self.id, query, mode, offset, direction)
        self.assertTrue(reply["ok"], reply)
        return reply["data"]

    def test_literal_zero_bytes_unicode_and_read_only(self):
        blob = b"\x00\xfa" + "Olá 🪐! ".encode() + b"\x00\xfa"
        self.path.write_bytes(blob)
        self.assertEqual(self.find("00 fA")["offset"], 0)
        self.assertEqual(self.find("00FA", offset=1)["offset"], len(blob) - 2)
        hit = self.find("á 🪐", "text", len(blob), "prev")
        self.assertEqual((hit["offset"], hit["length"]), (4, len("á 🪐".encode())))
        self.assertIsNone(self.find("olá", "text")["offset"])  # case sensitive
        self.assertFalse(self.api.save_file(self.id, "changed")["ok"])
        self.assertEqual(self.path.read_bytes(), blob)

    def test_empty_short_file_and_eof(self):
        for blob in (b"", b"A"):
            self.path.write_bytes(blob)
            for direction in ("next", "prev"):
                result = self.find("4142", offset=len(blob), direction=direction)
                self.assertEqual((result["offset"],result["next_offset"],result["scanned"]),
                                 (None,None,0))
        self.assertEqual(self.find("41",offset=1,direction="prev")["offset"],0)
        self.assertIsNone(self.find("41",offset=1)["offset"])

    def test_order_inclusive_and_overlapping_matches(self):
        self.path.write_bytes(b"ababa")
        for start, expected, direction in ((0,0,"next"),(1,2,"next"),(2,2,"next"),
                                           (5,2,"prev"),(2,2,"prev"),(1,0,"prev"),
                                           (3,None,"next")):
            self.assertEqual(self.find("aba","text",start,direction)["offset"],expected)

    def test_match_crosses_real_read_block_in_either_direction(self):
        # Candidate immediately before the split would be lost by non-overlapping reads.
        n = hex_search.BLOCK
        for direction in ("next", "prev"):
            with self.subTest(direction=direction):
                pos = n - 1 if direction == "next" else n - 2
                self.path.write_bytes(b"\x00" * pos + b"\xaa\xbb\xcc\xdd" + b"\x00" * (2*n-2-pos))
                hit = self.find("AA BB CC DD", offset=0 if direction=="next" else self.path.stat().st_size,
                                direction=direction)
                self.assertEqual(hit["offset"], pos)

    def test_resumable_with_overlap_at_budget_no_wrap_and_no_unbounded_reads(self):
        self.path.write_bytes(b".........marker.......")
        with patch.object(hex_search, "BLOCK", 3), patch.object(hex_search, "SCAN_BUDGET", 5):
            for start,direction,expected_first in ((0,"next",5),(22,"prev",11)):
                result = self.find("marker","text",start,direction)
                self.assertIsNone(result["offset"])
                self.assertEqual(result["next_offset"],expected_first)
                self.assertEqual(result["scanned"],5)
                while result["offset"] is None and result["next_offset"] is not None:
                    result = self.find("marker","text",result["next_offset"],direction)
                    self.assertLessEqual(result["scanned"],5)
                self.assertEqual(result["offset"],9)
            for direction,start in (("next",0),("prev",22)):
                resolved = 0
                cursor = start
                while cursor is not None:
                    result = self.find("x","text",cursor,direction)
                    self.assertIsNone(result["offset"])
                    self.assertLessEqual(result["scanned"],5)
                    resolved += result["scanned"]
                    cursor = result["next_offset"]
                self.assertEqual(resolved,22)

    def test_input_scope_gate_caps(self):
        self.path.write_bytes(b"12345")
        for query,mode,offset,direction in (
            ("","text",0,"next"),("  ","hex",0,"next"),("A B","hex",0,"next"),
            ("zz","hex",0,"next"),("AA","raw",0,"next"),("AA","hex",0,"back"),
            (["AA"],"hex",0,"next"),("AA","hex",True,"next"),("AA","hex",-1,"next"),
            ("AA","hex",6,"next"),("AA","hex",3.5,"prev"),
            ("AA","hex",2**53,"next"),("11"*(hex_search.MAX_PATTERN+1),"hex",0,"next"),
            ("💡"*(hex_search.MAX_PATTERN//4+1),"text",0,"next")):
            with self.subTest(mode=mode,offset=offset):
                self.assertFalse(self.api.find_bytes(self.id,query,mode,offset,direction)["ok"])
        self.assertFalse(self.api.find_bytes(str(self.path),"31","hex",0,"next")["ok"])
        folder = self.native.grant_workspace(self.path.parent)["id"]
        self.assertFalse(self.api.find_bytes(folder,"31","hex",0,"next")["ok"])
        self.assertFalse(Api(self.native,gate=lambda: False).find_bytes(self.id,"31","hex",0,"next")["ok"])


if __name__ == "__main__":
    unittest.main()
