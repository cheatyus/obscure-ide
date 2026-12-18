from codecs import BOM_UTF16_BE, BOM_UTF16_LE, BOM_UTF8
from pathlib import Path
import tempfile
import unittest

from file_io import detected_format, write_text
from syntax import source_kind, syntax_pattern


class WindowsTextFormats(unittest.TestCase):
    def test_scripts_and_postscript_highlight(self):
        for suffix, name, line, tokens in (
                (".cmd", "CMD", "@echo %PATH%\nrem Test", ("keyword", "variable", "comment")),
                (".BAT", "CMD", ":: hi\nset X=%~dp0", ("comment", "keyword", "variable")),
                (".ps1", "PowerShell", '$a = Get-Item "# x" # note', ("variable", "keyword", "string", "comment")),
                (".psm1", "PowerShell", "function Test-File {}", ("keyword", "keyword")),
                (".psd1", "PowerShell", "@{ RootModule = 'mod.psm1' }", ("string",)),
                (".ps", "PostScript", "%!PS\n(foo) show", ("comment", "string", "keyword"))):
            with self.subTest(suffix=suffix):
                path = Path("sample" + suffix)
                self.assertEqual(source_kind(path), name)
                self.assertEqual(tuple(m.lastgroup for m in syntax_pattern(path).finditer(line)), tokens)
        self.assertEqual(source_kind(Path("sample.psi")), "Texto")
        self.assertIsNone(syntax_pattern(Path("sample.psi")))

    def test_roundtrip_boms_utf16_in_both_endiannesses_and_utf8(self):
        value = "# configuração\r\n$a = '😀'\r\n"
        for bom, codec, expected_encoding in (
                (BOM_UTF16_LE, "utf-16-le", "utf-16-le"),
                (BOM_UTF16_BE, "utf-16-be", "utf-16-be"),
                (BOM_UTF8, "utf-8", "utf-8-sig")):
            with tempfile.TemporaryDirectory() as temp, self.subTest(codec=codec):
                original = bom + value.encode(codec)
                path = Path(temp) / "data.ps1"
                path.write_bytes(original)
                text, encoding, newline = detected_format(path.read_bytes(), suffix=path.suffix)
                self.assertEqual((text, encoding, newline),
                                 (value.replace("\r\n", "\n"), expected_encoding, "\r\n"))
                write_text(path, text, encoding, newline)
                self.assertEqual(path.read_bytes(), original)

    def test_cp1252_for_scripts_only_and_utf8_preferred(self):
        original = "rem opção\r\n".encode("cp1252")
        text, encoding, newline = detected_format(original, suffix=".CMD")
        self.assertEqual((text, encoding, newline), ("rem opção\n", "cp1252", "\r\n"))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.cmd"
            write_text(path, text, encoding, newline)
            self.assertEqual(path.read_bytes(), original)
        with self.assertRaises(UnicodeDecodeError):
            detected_format(original)
        self.assertEqual(detected_format("rem opção".encode(), suffix=".cmd")[1], "utf-8")

    def test_truncated_bom_and_binary_still_rejected(self):
        for invalid in (BOM_UTF16_LE + b"\x00", b"a\0b"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                detected_format(invalid, suffix=".ps1")
