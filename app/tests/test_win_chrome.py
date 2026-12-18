from ctypes import wintypes as w
from unittest import TestCase
from unittest.mock import Mock

from win_chrome import HTCLIENT, WM_NCLBUTTONDOWN, WM_NCHITTEST, WM_RESIZE_FRAME, WinChrome, hit_code, screen_lparam


class HitTests(TestCase):
    def test_edges_and_extended_corner_grips_on_negative_monitor(self):
        rect = (-900, -500, -100, 100)
        checks = {
            (-899, -490): 13, (-890, -499): 13, (-101, -490): 14,
            (-850, -499): 12, (-899, -250): 10, (-101, -250): 11,
            (-890, 99): 16, (-110, 99): 17, (-500, 99): 15,
            (-890, -490): HTCLIENT, (-902, -499): HTCLIENT,
        }
        for point, expected in checks.items():
            with self.subTest(point=point):
                self.assertEqual(hit_code(*point, rect, 8, 8), expected)

    def fake_window(self):
        chrome = WinChrome.__new__(WinChrome)
        chrome.hwnd = w.HWND(777)
        chrome.zoom = Mock(return_value=False)
        chrome._dpi = Mock(return_value=144)
        chrome._metrics = Mock(side_effect=lambda name, dpi: 5 if name == 92 else 7)
        chrome._outer = Mock(return_value=(-800, -100, -100, 440))
        chrome._capture = Mock()
        chrome._post = Mock(return_value=True)
        chrome._pointer = Mock(return_value=w.POINT(-102, 438))
        chrome.failed = False
        return chrome

    def test_top_window_hit_messages_use_signed_dpi_coordinates_after_restore(self):
        chrome = self.fake_window()
        lparam = screen_lparam(-111, 437)
        self.assertEqual(chrome._wndproc(chrome.hwnd, WM_NCHITTEST, 0, lparam, 1, 0), 17)
        chrome.zoom.return_value = True
        self.assertEqual(chrome._wndproc(chrome.hwnd, WM_NCHITTEST, 0, lparam, 1, 0), HTCLIENT)
        chrome.zoom.return_value = False
        self.assertEqual(chrome._wndproc(chrome.hwnd, WM_NCHITTEST, 0, lparam, 1, 0), 17)
        chrome._dpi.assert_called_with(chrome.hwnd)
        chrome._metrics.assert_any_call(92, 144)

    def test_renderer_edge_click_becomes_native_nonclient_hit(self):
        chrome = self.fake_window()
        self.assertTrue(chrome.request_frame_resize())
        chrome._post.assert_called_once_with(chrome.hwnd, WM_RESIZE_FRAME, 0, 0)
        chrome._post.reset_mock()
        self.assertEqual(chrome._wndproc(chrome.hwnd, WM_RESIZE_FRAME, 0, 0, 1, 0), 0)
        chrome._capture.assert_called_once_with()
        chrome._post.assert_called_once_with(chrome.hwnd, WM_NCLBUTTONDOWN, 17, screen_lparam(-102, 438))

    def test_bridge_ignores_missing_gesture_center_and_maximized(self):
        chrome = self.fake_window()
        chrome._pointer.return_value = None
        self.assertFalse(chrome._resize_requested())
        chrome._pointer.return_value = w.POINT(-500, 200)
        self.assertFalse(chrome._resize_requested())
        chrome._pointer.return_value = w.POINT(-102, 438)
        chrome.zoom.return_value = True
        self.assertFalse(chrome._resize_requested())
        chrome._capture.assert_not_called()
        chrome._post.assert_not_called()
