"""Pure coordinate regressions; Windows --self-check also tests the actual HWND."""
import unittest
from win_chrome import HTCLIENT, drag_origin, hit_code, max_geometry


class ChromeGeometryTests(unittest.TestCase):
    def test_right_bottom_work_area_uses_dimensions_not_primary_screen(self):
        self.assertEqual(max_geometry((1920, -320, 3920, 940), (1920, -320, 3880, 887)), (0, 0, 1960, 1207))

    def test_left_top_taskbar_offsets_on_negative_monitor(self):
        self.assertEqual(max_geometry((-2560, -1440, 0, 0), (-2520, -1390, 0, 0)), (40, 50, 2520, 1390))

    def test_hit_tests_pixel_borders_on_monitor_left_of_origin(self):
        rect = (-1000, -40, -200, 440)
        for point, result in [
            ((-1000, -40), 13), ((-201, -40), 14), ((-1000, 439), 16), ((-201, 439), 17),
            ((-1000, 260), 10), ((-201, 260), 11), ((-500, -40), 12), ((-500, 439), 15),
            ((-900, 500 - 67), HTCLIENT),
        ]:
            with self.subTest(point=point):
                self.assertEqual(hit_code(*point, rect, 11, 6), result)

    def test_drag_restore_preserves_grab_fraction_and_work_top(self):
        self.assertEqual(drag_origin((500, 10), (250, 50), (0, 0, 1000), 500, (0, 40, 1000, 900), 96), (0, 40))
        self.assertEqual(drag_origin((-1060, 20), (-956, 70), (-1600, 0, -800), 600, (-1600, 0, 0, 960), 144), (-1361, 50))
