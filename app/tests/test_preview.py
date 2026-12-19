from __future__ import annotations

from base64 import b64decode
from codecs import BOM_UTF16_LE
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


def coff_object():
    # AMD64 COFF header, one .text section, no symbols or optional header.
    header = struct.pack("<HHLLLHH", 0x8664, 1, 0, 0, 0, 0, 0)
    text = struct.pack("<8sLLLLLLHHL", b".text", 0, 0, 1, 60, 0, 0, 0, 0, 0x60000020)
    return header + text + b"\xc3"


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

    def test_document_mode_distinguishes_coff_from_wavefront_using_content(self):
        binary = self.folder/"module.OBJ"
        raw = coff_object()
        binary.write_bytes(raw)
        token = self.select(binary)
        self.assertEqual(self.api.read_document(token)["data"], {"mode": "hex"})
        self.assertEqual(self.api.read_hex(token)["data"]["hex"], raw.hex())
        self.assertFalse(self.api.read_file(token)["ok"])
        self.assertFalse(self.api.save_file(token, "would damage an object")["ok"])
        self.assertFalse(self.api.read_document(str(binary))["ok"])
        self.assertEqual(binary.read_bytes(), raw)

        model = self.folder/"figure.obj"
        model.write_bytes(b"# Wavefront model\r\nv 0 0 0\r\n")
        model_id = self.select(model)
        result = self.api.read_document(model_id)["data"]
        self.assertEqual(result["mode"], "text")
        self.assertEqual(result["document"]["text"], "# Wavefront model\nv 0 0 0\n")
        self.assertEqual(result["document"]["newline"], "CRLF")
        self.assertTrue(self.api.save_file(model_id, "v 1 1 1\n")["ok"])
        self.assertEqual(model.read_bytes(), b"v 1 1 1\r\n")

    def test_artifact_peek_and_large_object_bypass_text_decoder(self):
        path = self.folder/"large.obj"
        raw = coff_object()
        with path.open("wb") as handle:
            handle.write(raw)
            handle.seek(MAX_FILE + 3)
            handle.write(b"end")
        large = self.select(path)
        library = self.folder/"compiler.lib"
        library.write_bytes(b"!<arch>\n")  # A valid empty archive uses only ASCII bytes.
        archive = self.select(library)
        with patch("bridge.detected_format", side_effect=AssertionError("must not decode binaries")):
            self.assertEqual(self.api.read_document(large)["data"], {"mode":"hex"})
            self.assertEqual(self.api.read_document(archive)["data"], {"mode":"hex"})
        first = self.api.read_hex(large)["data"]
        self.assertEqual(first["size"], MAX_FILE + 6)
        self.assertEqual(first["next_offset"], HEX_PAGE)
        self.assertEqual(bytes.fromhex(first["hex"])[:len(raw)], raw)
        self.assertEqual(self.api.read_hex(large, MAX_FILE + 3)["data"]["hex"], "656e64")

    def test_document_preserves_utf16_and_rejects_invalid_handles(self):
        path = self.folder/"wide.txt"
        path.write_bytes(BOM_UTF16_LE + "olá\r\n".encode("utf-16-le"))
        token = self.select(path)
        self.assertEqual(self.api.read_document(token)["data"],
                         {"mode":"text","document":{"text":"olá\n","encoding":"utf-16-le",
                                                     "newline":"CRLF","language":"TXT"}})
        self.assertFalse(self.api.read_document("arquivo-sem-autorização")["ok"])
        self.assertFalse(Api(self.native, lambda:False).read_document(token)["ok"])
        path.unlink()
        self.assertFalse(self.api.read_document(token)["ok"])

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
