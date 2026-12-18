from __future__ import annotations

from base64 import b64decode
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from bridge import NativeFiles, Api, MAX_FILE
from preview import PNG_SIGNATURE, HEX_PAGE, IMAGE_LIMIT, validated_png


def chunk(kind, value):
    return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))


def png(width=1, height=1, pixels=b"\x00\xff\x00\x80", extra=b""):
    header = struct.pack(">IIBBBBB",width,height,8,2,0,0,0)
    return PNG_SIGNATURE + chunk(b"IHDR",header) + extra + chunk(b"IDAT",zlib.compress(pixels))+chunk(b"IEND",b"")


class Pickers:
    folders = ()
    files = ()
    def pick_folder(self): return self.folders
    def pick_files(self): return self.files


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)/"workspace"
        self.folder.mkdir()
        self.pickers = Pickers()
        self.native = NativeFiles(self.pickers,self.folder.parent/"preferences")
        self.api = Api(self.native)

    def select(self,path):
        self.pickers.files=(path,)
        return self.api.choose_files()["data"][0]["id"]

    def test_lists_dotfiles_without_opening_or_reading_content(self):
        for name in (".env",".local",".gitignore"):
            (self.folder/name).write_text("synthetic fixture")
        (self.folder/".firebase").mkdir()
        if os.name == "nt":
            from ctypes import WinDLL, c_wchar_p, c_uint32, c_int
            set_attributes = WinDLL("kernel32", use_last_error=True).SetFileAttributesW
            set_attributes.argtypes = [c_wchar_p, c_uint32]
            set_attributes.restype = c_int
            self.assertTrue(set_attributes(str(self.folder/".env"), 0x02))
        self.pickers.folders=(self.folder,)
        with patch.object(Path,"open",side_effect=AssertionError("listing contents is forbidden")):
            handle=self.api.choose_folder()["data"]["id"]
            items=self.api.list_folder(handle)["data"]["items"]
        self.assertEqual({i["name"]:i["kind"] for i in items},
                         {".env":"file",".local":"file",".gitignore":"file",".firebase":"dir"})

    def test_hex_is_read_only_paged_and_returned_as_bytes(self):
        path=self.folder/"fixture.bin"
        blob=bytes(range(256))*(HEX_PAGE//256)+b"\0\xfflast"
        path.write_bytes(blob)
        key=self.select(path)
        first=self.api.read_hex(key)["data"]
        self.assertEqual((first["size"],first["offset"],first["next_offset"]),(len(blob),0,HEX_PAGE))
        self.assertEqual(bytes.fromhex(first["hex"]),blob[:HEX_PAGE])
        last=self.api.read_hex(key,first["next_offset"])["data"]
        self.assertEqual(bytes.fromhex(last["hex"]),blob[HEX_PAGE:])
        self.assertIsNone(last["next_offset"])
        self.assertFalse(self.api.read_hex(key,-1)["ok"])
        self.assertFalse(self.api.read_hex(key,True)["ok"])
        self.assertFalse(self.api.read_hex(str(path))["ok"])
        self.assertFalse(self.api.save_file(key,"changed")["ok"])
        self.assertEqual(path.read_bytes(),blob)

    def test_hex_can_view_a_file_above_the_text_and_image_limits(self):
        path=self.folder/"large.bin"
        with path.open("wb") as f:
            f.seek(MAX_FILE+2)
            f.write(b"ok")
        key=self.select(path)
        self.assertEqual(self.api.read_hex(key,MAX_FILE+2)["data"]["hex"],"6f6b")
        self.assertFalse(self.api.read_image(key)["ok"])

    def test_read_only_png_uses_magic_and_removes_metadata(self):
        path=self.folder/"renamed.data"
        raw=png(extra=chunk(b"tEXt",b"Comment\x00demo-only-text"))
        path.write_bytes(raw)
        key=self.select(path)
        row=self.api.read_image(key)["data"]
        self.assertEqual((row["mime"],row["width"],row["height"]),("image/png",1,1))
        self.assertEqual(b64decode(row["base64"]),png())
        self.assertFalse(self.api.save_file(key,"changed")["ok"])
        self.assertEqual(path.read_bytes(),raw)

    def test_rejects_active_oversized_and_corrupt_image(self):
        bad=[b"<svg onload='not executed'/>",png(5000),png(pixels=b"\0"*300_000),
             png()+b"trailer",png()[:-1],png(extra=chunk(b"acTL",b"\x00"*8)),
             png().replace(b"IDAT",b"IDAX")]
        for sample in bad:
            with self.subTest(sample=sample[:40]), self.assertRaises(ValueError):
                validated_png(sample)
        path=self.folder/"large.png"
        with path.open("wb") as f:
            f.write(png())
            f.truncate(IMAGE_LIMIT+1)
        self.assertFalse(self.api.read_image(self.select(path))["ok"])
