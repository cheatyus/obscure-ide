"""Win32 work-area maximization and move/resize for Obscure's custom title strip."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w

WM_NCDESTROY = 0x82
WM_NCCALCSIZE = 0x83
WM_NCHITTEST = 0x84
WM_GETMINMAXINFO = 0x24
WM_TIMER = 0x113
WM_NCLBUTTONDOWN = 0xA1
WM_DRAG_TITLE = 0x8000 + 0x344
WM_RESIZE_FRAME = 0x8000 + 0x345
DRAG_TIMER = 0x4F44
STYLE = -16
WS_CAPTION = 0xC00000
WS_THICKFRAME = 0x40000
HTCAPTION = 2
HTCLIENT = 1
RESIZE_HITS = frozenset(range(10, 18))
MONITOR_DEFAULTTONEAREST = 2
VK_LBUTTON = 1
SW_RESTORE = 9
SWP_NOZORDER = 4
SWP_NOACTIVATE = 0x10
LRESULT, WPARAM, LPARAM = c.c_ssize_t, c.c_size_t, c.c_ssize_t


class MonitorInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("bounds", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class MinMaxInfo(c.Structure):
    _fields_ = [(name, w.POINT) for name in ("reserved", "max_size", "max_position", "min_track", "max_track")]


def rect_tuple(rect):
    return rect.left, rect.top, rect.right, rect.bottom


def max_geometry(monitor, work):
    """WM_GETMINMAXINFO geometry: position relative to monitor, not desktop origin."""
    return work[0] - monitor[0], work[1] - monitor[1], work[2] - work[0], work[3] - work[1]


def hit_code(x, y, rect, dx, dy):
    """Resolve physical-pixel resize edges/corners, including monitors left of primary."""
    left, top, right, bottom = rect
    if not (left <= x < right and top <= y < bottom):
        return HTCLIENT
    dx, dy = min(dx, (right - left) // 2), min(dy, (bottom - top) // 2)
    west, east = x < left + dx, x >= right - dx
    north, south = y < top + dy, y >= bottom - dy
    # Use an L-shaped corner grip. The visible tip can be rounded off by DWM,
    # but the adjacent strip stays draggable without eating the editor's clicks.
    corner_x = min(2 * dx, (right - left) // 2)
    corner_y = min(2 * dy, (bottom - top) // 2)
    near_west, near_east = x < left + corner_x, x >= right - corner_x
    near_north, near_south = y < top + corner_y, y >= bottom - corner_y
    if (north and near_west) or (west and near_north):
        return 13
    if (north and near_east) or (east and near_north):
        return 14
    if (south and near_west) or (west and near_south):
        return 16
    if (south and near_east) or (east and near_south):
        return 17
    if north: return 12
    if south: return 15
    return 10 if west else 11 if east else HTCLIENT


def screen_lparam(x, y):
    return (x & 0xFFFF) | ((y & 0xFFFF) << 16)


def drag_origin(press, point, maximized_bounds, restored_width, work, dpi):
    # Anchor the restored title relative to the exact point the user grabbed.
    start_x, start_y = press
    left, top, right = maximized_bounds
    fraction = max(.04, min(.96, (start_x - left) / max(1, right - left)))
    offset = min(30 * dpi // 96, max(2, start_y - top))
    return int(point[0] - restored_width * fraction), max(work[1], point[1] - offset)


def _bind(dll, name, result, *types):
    call = getattr(dll, name)
    call.argtypes, call.restype = list(types), result
    return call


class WinChrome:
    """Lifetime owned by the main window; install/remove on its WinForms thread."""

    def __init__(self, handle):
        self.hwnd = w.HWND(handle)
        user = c.WinDLL("user32", use_last_error=True)
        ctl = c.WinDLL("comctl32", use_last_error=True)
        cb_type = c.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, WPARAM, LPARAM, c.c_size_t, c.c_size_t)
        I, B, U, H, P = c.c_int, w.BOOL, w.UINT, w.HWND, c.c_void_p
        self._subclass = _bind(ctl, "SetWindowSubclass", B, H, cb_type, c.c_size_t, c.c_size_t)
        self._unclass = _bind(ctl, "RemoveWindowSubclass", B, H, cb_type, c.c_size_t)
        self._next = _bind(ctl, "DefSubclassProc", LRESULT, H, U, WPARAM, LPARAM)
        self.style = _bind(user, "GetWindowLongW", w.LONG, H, I)
        self._set_style = _bind(user, "SetWindowLongW", w.LONG, H, I, w.LONG)
        self._pos = _bind(user, "SetWindowPos", B, H, H, I, I, I, I, U)
        self._monwnd = _bind(user, "MonitorFromWindow", P, H, w.DWORD)
        self._monpoint = _bind(user, "MonitorFromPoint", P, w.POINT, w.DWORD)
        self._moninfo = _bind(user, "GetMonitorInfoW", B, P, c.POINTER(MonitorInfo))
        self._window_rect = _bind(user, "GetWindowRect", B, H, c.POINTER(w.RECT))
        self._client_rect = _bind(user, "GetClientRect", B, H, c.POINTER(w.RECT))
        self._screen = _bind(user, "ClientToScreen", B, H, c.POINTER(w.POINT))
        self.zoom = _bind(user, "IsZoomed", B, H)
        self._dpi = _bind(user, "GetDpiForWindow", U, H)
        self._metrics = _bind(user, "GetSystemMetricsForDpi", I, I, U)
        self._cursor = _bind(user, "GetCursorPos", B, c.POINTER(w.POINT))
        self._key = _bind(user, "GetAsyncKeyState", c.c_short, I)
        self._foreground = _bind(user, "GetForegroundWindow", H)
        self._capture = _bind(user, "ReleaseCapture", B)
        self._post = _bind(user, "PostMessageW", B, H, U, WPARAM, LPARAM)
        self._show = _bind(user, "ShowWindow", B, H, I)
        self._timer = _bind(user, "SetTimer", c.c_size_t, H, c.c_size_t, U, P)
        self._kill = _bind(user, "KillTimer", B, H, c.c_size_t)
        self._callback = cb_type(self._wndproc)
        self._pending = None
        self.failed = False

    def install(self):
        if not self._subclass(self.hwnd, self._callback, 1, 0):
            raise c.WinError(c.get_last_error())
        c.set_last_error(0)
        bits = (self.style(self.hwnd, STYLE) | WS_THICKFRAME | 0x30000) & ~WS_CAPTION
        old = self._set_style(self.hwnd, STYLE, bits)
        if (old == 0 and c.get_last_error()) or not self._pos(self.hwnd, None, 0, 0, 0, 0, 0x37):
            raise c.WinError(c.get_last_error())
        # Supported on Windows 11. Remove the DWM border paint, keeping standard shadow.
        try:
            dwm = c.WinDLL("dwmapi")
            set_attr = _bind(dwm, "DwmSetWindowAttribute", w.LONG, w.HWND, w.DWORD,
                             c.c_void_p, w.DWORD)
            rounded, no_border = w.DWORD(2), w.DWORD(0xFFFFFFFE)
            set_attr(self.hwnd, 33, c.byref(rounded), c.sizeof(rounded))
            set_attr(self.hwnd, 34, c.byref(no_border), c.sizeof(no_border))
        except OSError:
            pass

    def request_title_drag(self):
        return bool(self._post(self.hwnd, WM_DRAG_TITLE, 0, 0))

    def request_frame_resize(self):
        """Bridge fallback when WebView2, not the outer HWND, receives the edge click."""
        return bool(self._post(self.hwnd, WM_RESIZE_FRAME, 0, 0))

    def _edge_at(self, x, y):
        if self.zoom(self.hwnd):
            return HTCLIENT
        dpi = self._dpi(self.hwnd) or 96
        pad = self._metrics(92, dpi)
        return hit_code(x, y, self._outer(), max(4, self._metrics(32, dpi) + pad),
                        max(4, self._metrics(33, dpi) + pad))

    def _resize_requested(self):
        # Never trust renderer-provided coordinates or send to a foreign HWND.
        # A physical left press must still be held on our own foreground border.
        point = self._pointer()
        if point is None:
            return False
        edge = self._edge_at(point.x, point.y)
        if edge not in RESIZE_HITS:
            return False
        self._capture()
        return bool(self._post(self.hwnd, WM_NCLBUTTONDOWN, edge, screen_lparam(point.x, point.y)))

    def _work(self, point=None):
        target = (self._monpoint(point, MONITOR_DEFAULTTONEAREST) if point is not None
                  else self._monwnd(self.hwnd, MONITOR_DEFAULTTONEAREST))
        info = MonitorInfo()
        info.size = c.sizeof(info)
        if not target or not self._moninfo(target, c.byref(info)):
            raise c.WinError(c.get_last_error())
        return rect_tuple(info.bounds), rect_tuple(info.work)

    def _outer(self):
        rect = w.RECT()
        if not self._window_rect(self.hwnd, c.byref(rect)):
            raise c.WinError(c.get_last_error())
        return rect_tuple(rect)

    def inspect(self):
        outer = self._outer()
        size, top_left = w.RECT(), w.POINT()
        if not self._client_rect(self.hwnd, c.byref(size)) or not self._screen(self.hwnd, c.byref(top_left)):
            raise c.WinError(c.get_last_error())
        client = (top_left.x, top_left.y, top_left.x + size.right, top_left.y + size.bottom)
        monitor, work = self._work()
        style = self.style(self.hwnd, STYLE)
        return {"outer": outer, "client": client, "monitor": monitor, "work": work,
                "caption": bool(style & WS_CAPTION), "resize": bool(style & WS_THICKFRAME),
                "maximized": bool(self.zoom(self.hwnd)), "failed": self.failed}

    def _pointer(self):
        if not self._key(VK_LBUTTON) & 0x8000 or self._foreground() != self.hwnd.value:
            return None
        pt = w.POINT()
        return pt if self._cursor(c.byref(pt)) else None

    def _post_caption(self, pt):
        if self._pointer() is None:
            return
        self._capture()
        self._post(self.hwnd, WM_NCLBUTTONDOWN, HTCAPTION, screen_lparam(pt.x, pt.y))

    def _drag_requested(self):
        point = self._pointer()
        if point is None:
            return
        left, top, right, bottom = self._outer()
        dpi = self._dpi(self.hwnd) or 96
        if not (left <= point.x < right and top <= point.y < min(bottom, top + (92 * dpi // 96))):
            return
        if self.zoom(self.hwnd):
            # Respect normal double clicks: only undo maximization if this press moves.
            self._pending = (point.x, point.y, left, top, right)
            if not self._timer(self.hwnd, DRAG_TIMER, 12, None):
                self._pending = None
        else:
            self._post_caption(point)

    def _drag_tick(self):
        point = self._pointer()
        pending = self._pending
        if point is None or pending is None:
            self._pending = None
            self._kill(self.hwnd, DRAG_TIMER)
            return
        start_x, start_y, left, top, right = pending
        dpi = self._dpi(self.hwnd) or 96
        if (abs(point.x - start_x) < max(3, self._metrics(68, dpi))
                and abs(point.y - start_y) < max(3, self._metrics(69, dpi))):
            return
        self._pending = None
        self._kill(self.hwnd, DRAG_TIMER)
        if self.zoom(self.hwnd):
            self._show(self.hwnd, SW_RESTORE)
            nl, _, nr, _ = self._outer()
            _, work = self._work(point)
            x, y = drag_origin((start_x, start_y), (point.x, point.y), (left, top, right), nr - nl, work, dpi)
            self._pos(self.hwnd, None, x, y, 0, 0, 1 | SWP_NOZORDER | SWP_NOACTIVATE)
        self._post_caption(point)

    def _wndproc(self, hwnd, message, wparam, lparam, subclass, data):
        try:
            if message == WM_NCCALCSIZE:
                # Both forms start with a RECT. Returning it unchanged makes the whole
                # bounded window client area: no painted caption edge or top strip.
                return 0
            if message == WM_GETMINMAXINFO and lparam:
                result = self._next(hwnd, message, wparam, lparam)
                bounds, work = self._work()
                x, y, width, height = max_geometry(bounds, work)
                info = c.cast(lparam, c.POINTER(MinMaxInfo)).contents
                info.max_position = w.POINT(x, y)
                info.max_size = w.POINT(width, height)
                return result
            if message == WM_NCHITTEST:
                x, y = c.c_short(lparam & 0xFFFF).value, c.c_short((lparam >> 16) & 0xFFFF).value
                return self._edge_at(x, y)
            if message == WM_RESIZE_FRAME:
                self._resize_requested()
                return 0
            if message == WM_DRAG_TITLE:
                self._drag_requested()
                return 0
            if message == WM_TIMER and wparam == DRAG_TIMER:
                self._drag_tick()
                return 0
            if message == WM_NCDESTROY:
                self._kill(self.hwnd, DRAG_TIMER)
                self._unclass(hwnd, self._callback, subclass)
        except (OSError, ValueError, TypeError):
            self.failed = True  # Never propagate a Python exception through Win32.
        return self._next(hwnd, message, wparam, lparam)
