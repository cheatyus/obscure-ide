import unittest

from local_clipboard import MAX_BYTES, decode_text


class ClipboardTextTests(unittest.TestCase):
    def test_read_aligned_null_and_surrogate_pair(self):
        self.assertEqual(decode_text("açã👋\0".encode("utf-16-le") + b"\xff\x00\xff"), "açã👋")
        self.assertEqual(decode_text(b"\0\0"), "")

    def test_reject_unterminated_or_oversized(self):
        for invalid in (b"\x41\x00\0", b"\0" * (MAX_BYTES + 2)):
            with self.subTest(length=len(invalid)), self.assertRaises(ValueError):
                decode_text(invalid)
