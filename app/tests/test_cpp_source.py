"""The native open/save entry point handles C and C++ sources losslessly."""
from __future__ import annotations

from codecs import BOM_UTF16_LE
from pathlib import Path
import tempfile
import unittest

from bridge import Api, NativeFiles


class CppSourceTests(unittest.TestCase):
    def test_explorer_read_preserves_supported_source_labels_encoding_and_eol(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project"
            project.mkdir()
            cases = (
                ("segment.CPP", "C++", "cp1252", b""),
                ("segment.CC", "C++", "utf-8", b""),
                ("segment.cxx", "C++", "utf-8", b""),
                ("shared.H", "C/C++", "utf-16-le", BOM_UTF16_LE),
                ("shared.hpp", "C++", "cp1252", b""),
                ("shared.hxx", "C++", "utf-8", b""),
                ("shared.hh", "C++", "utf-8", b""),
                ("templates.ipp", "C++", "utf-8", b""),
                ("templates.tpp", "C++", "utf-8", b""),
                ("templates.inl", "C++", "utf-8", b""),
                ("mod.ixx", "C++", "utf-8", b""),
                ("mod.cppm", "C++", "utf-8", b""),
                ("simple.c", "C", "utf-8", b""),
            )
            normal = "// conteúdo acentuado\nint count = 42;\n"

            def encoded(codec, bom, text):
                return bom + text.replace("\n", "\r\n").encode(codec)

            for name, _kind, codec, bom in cases:
                (project / name).write_bytes(encoded(codec, bom, normal))
            (project / "fake.cpp").write_bytes(b"\x00\x01\x82\x00")
            (project / "legacy.cxx").write_bytes(b"// contains invalid control \x07 and Latin-1 \xe9")
            (project / "not-source.bin").write_bytes(b"\xe9\xe0\xf3")

            host = NativeFiles(None, root / "settings")
            api = Api(host)
            workspace = host.grant_workspace(project)
            opened = api.list_folder(workspace["id"])
            self.assertTrue(opened["ok"], opened)
            entries = {item["name"]: item["id"] for item in opened["data"]["items"]}
            for name, kind, codec, bom in cases:
                with self.subTest(name=name):
                    read = api.read_file(entries[name])
                    self.assertEqual(read, {"ok": True, "data": {
                        "text": normal, "encoding": codec, "newline": "CRLF", "language": kind,
                    }})
                    edit = normal + "// revisão\n"
                    self.assertTrue(api.save_file(entries[name], edit)["ok"])
                    self.assertEqual((project / name).read_bytes(), encoded(codec, bom, edit))
            for name in ("fake.cpp", "legacy.cxx", "not-source.bin"):
                self.assertFalse(api.read_file(entries[name])["ok"], name)
                self.assertTrue(api.read_hex(entries[name], 0)["ok"], name)
