"""Linux facade for the Win32 wrapper module `windows.py`.

Only the pieces needed for the X11/XWayland port are implemented; the rest are
safe stubs so the rest of the (mostly portable) Python code can be imported.
"""
import ctypes
import ctypes.util
import locale
import os
import subprocess
import sys
from ctypes import c_int, c_uint, c_ulong, c_void_p, pointer, Structure, POINTER

# ctypes.wintypes types some callers import from this module / use as annotations
class HANDLE(c_void_p):
    pass

class POINT(Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

class RECT(Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

# ---- constants (subset; __getattr__ fallback returns 0 for unknown constants) ----
SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_SHOWMAXIMIZED = 3
SW_SHOW = 5
SW_SHOWNA = 8
SW_RESTORE = 9
SW_SHOWDEFAULT = 10

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
HWND_TOP = 0
SWP_NOACTIVATE = 16
SWP_NOMOVE = 2
SWP_NOSIZE = 1
SWP_NOZORDER = 4

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_THICKFRAME = 0x00040000

WM_APP = 0x8000
WM_DESTROY = 0x2
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_USER = 0x0400

VK_LBUTTON = 1
VK_RBUTTON = 2
VK_MBUTTON = 4
VK_RETURN = 0xD
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_Q = 0x51

ERROR_ALREADY_EXISTS = 183
ERROR_ACCESS_DENIED = 5
INFINITE = -1
NMPWAIT_WAIT_FOREVER = -1
MONITOR_DEFAULTTONEAREST = 2
MOUSEEVENTF_LEFTDOWN = 2
MOUSEEVENTF_LEFTUP = 4
MOUSEEVENTF_RIGHTDOWN = 8
MOUSEEVENTF_RIGHTUP = 16
MOUSEEVENTF_MIDDLEDOWN = 0x20
MOUSEEVENTF_MIDDLEUP = 0x40


def _load_x11():
    for name in ("libX11.so.6", "libX11.so"):
        try:
            lib = ctypes.CDLL(name)
            lib.XOpenDisplay.restype = c_void_p
            lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
            lib.XDefaultRootWindow.restype = c_ulong
            lib.XDefaultRootWindow.argtypes = [c_void_p]
            return lib
        except OSError:
            continue
    return None


_X11 = _load_x11()
_DPY = None
_ROOT = None


def _display():
    global _DPY, _ROOT
    if _X11 is None:
        return None
    if _DPY is None:
        d = os.environ.get("DISPLAY", "").encode()
        if not d:
            return None
        _DPY = _X11.XOpenDisplay(d)
        if _DPY:
            _ROOT = _X11.XDefaultRootWindow(_DPY)
    return _DPY


def _x_get_property(win, atom_name, prop_type=0):
    if not _display():
        return None
    try:
        lib = _X11
        lib.XInternAtom.restype = c_ulong
        lib.XInternAtom.argtypes = [c_void_p, ctypes.c_char_p, c_int]
        lib.XGetWindowProperty.argtypes = [
            c_void_p, c_ulong, c_ulong, ctypes.c_long, ctypes.c_long,
            c_int, c_ulong, POINTER(c_ulong), POINTER(c_int),
            POINTER(c_ulong), POINTER(c_ulong), POINTER(c_void_p),
        ]
        atom = lib.XInternAtom(_DPY, atom_name.encode(), 0)
        actual_type = c_ulong()
        actual_format = c_int()
        nitems = c_ulong()
        bytes_after = c_ulong()
        prop = c_void_p()
        rc = lib.XGetWindowProperty(
            _DPY, ctypes.c_ulong(win), atom, 0, 1024, 0,
            ctypes.c_ulong(prop_type), ctypes.byref(actual_type),
            ctypes.byref(actual_format), ctypes.byref(nitems),
            ctypes.byref(bytes_after), ctypes.byref(prop),
        )
        if rc != 0 or not prop.value:
            return None
        try:
            size = nitems.value * (actual_format.value // 8 or 1)
            data = ctypes.string_at(prop.value, size)
        finally:
            lib.XFree.argtypes = [c_void_p]
            lib.XFree(prop)
        return data, actual_format.value
    except Exception:
        return None


class WindowFocus:
    @staticmethod
    def giveup(hwnd):
        return None

    @staticmethod
    def retrieve(hwnd):
        return None


class MouseTrans:
    @staticmethod
    def set(hwnd):
        return None

    @staticmethod
    def unset(hwnd):
        return None


def GetWindowRect(hwnd):
    if not _display() or not hwnd:
        return None
    try:
        lib = _X11
        lib.XGetGeometry.argtypes = [
            c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_int),
            POINTER(c_int), POINTER(c_uint), POINTER(c_uint),
            POINTER(c_uint), POINTER(c_uint),
        ]
        root_ret = c_ulong()
        x = c_int(); y = c_int(); w = c_uint(); h = c_uint()
        bw = c_uint(); depth = c_uint()
        if not lib.XGetGeometry(_DPY, c_ulong(hwnd), ctypes.byref(root_ret),
                                ctypes.byref(x), ctypes.byref(y),
                                ctypes.byref(w), ctypes.byref(h),
                                ctypes.byref(bw), ctypes.byref(depth)):
            return None
        lib.XTranslateCoordinates.argtypes = [
            c_void_p, c_ulong, c_ulong, c_int, c_int,
            POINTER(c_int), POINTER(c_int), POINTER(c_ulong),
        ]
        ax = c_int(); ay = c_int(); child = c_ulong()
        lib.XTranslateCoordinates(_DPY, c_ulong(hwnd), _ROOT, 0, 0,
                                  ctypes.byref(ax), ctypes.byref(ay),
                                  ctypes.byref(child))
        return (ax.value, ay.value, ax.value + w.value, ay.value + h.value)
    except Exception:
        return None


def MoveWindow(hwnd, X, Y, w, h, bRepaint):
    if not _display() or not hwnd:
        return 0
    try:
        _X11.XMoveResizeWindow.argtypes = [
            c_void_p, c_ulong, c_int, c_int, c_uint, c_uint]
        _X11.XMoveResizeWindow(_DPY, c_ulong(hwnd), X, Y, w, h)
        _X11.XFlush.argtypes = [c_void_p]
        _X11.XFlush(_DPY)
        return 1
    except Exception:
        return 0


def SetWindowPos(hwnd, InsertAfter, X, Y, cx, cy, uFlags):
    if not _display() or not hwnd:
        return 0
    if uFlags & SWP_NOMOVE and uFlags & SWP_NOSIZE:
        return 1
    try:
        if uFlags & SWP_NOMOVE:
            r = GetWindowRect(hwnd)
            if r:
                X, Y = r[0], r[1]
        if uFlags & SWP_NOSIZE:
            r = GetWindowRect(hwnd)
            if r:
                cx, cy = r[2] - r[0], r[3] - r[1]
        return MoveWindow(hwnd, X, Y, cx, cy, True)
    except Exception:
        return 0


def GetWindowLong(hwnd, idx):
    return 0


def SetWindowLong(hwnd, idx, val):
    return 0


def GetWindowText(hwnd):
    data = _x_get_property(hwnd, "_NET_WM_NAME", 0)
    if data:
        try:
            return data[0].decode("utf8", errors="replace")
        except Exception:
            pass
    return ""


def GetWindowTextLength(hwnd):
    return len(GetWindowText(hwnd))


def GetClassName(hwnd):
    return None


def GetAncestor(hwnd, flags=None):
    return hwnd


def FindWindow(cls, title):
    return 0


def GetForegroundWindow():
    if not _display():
        return 0
    data = _x_get_property(_ROOT, "_NET_ACTIVE_WINDOW")
    if data and len(data[0]) >= 8:
        try:
            return ctypes.c_ulong.from_buffer_copy(data[0][:8]).value
        except Exception:
            return 0
    return 0


def GetWindowThreadProcessId(hwnd):
    if not hwnd:
        return 0
    data = _x_get_property(hwnd, "_NET_WM_PID")
    if data and len(data[0]) >= 8:
        try:
            return ctypes.c_ulong.from_buffer_copy(data[0][:8]).value
        except Exception:
            return 0
    return 0


def GetCursorPos():
    p = POINT()
    if _display():
        try:
            lib = _X11
            lib.XQueryPointer.argtypes = [
                c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
                POINTER(c_int), POINTER(c_int), POINTER(c_int),
                POINTER(c_int), POINTER(c_uint), POINTER(c_ulong),
                POINTER(c_ulong), POINTER(c_uint),
            ]
            root_ret = c_ulong(); child = c_ulong()
            rx = c_int(); ry = c_int(); wx = c_int(); wy = c_int()
            mask = c_uint()
            lib.XQueryPointer(_DPY, _ROOT, ctypes.byref(root_ret),
                              ctypes.byref(child), ctypes.byref(rx),
                              ctypes.byref(ry), ctypes.byref(wx),
                              ctypes.byref(wy), ctypes.byref(mask))
            p.x = rx.value
            p.y = ry.value
        except Exception:
            pass
    return p


def SetCursorPos(x, y):
    try:
        from qtsymbols import QCursor, QPoint
        QCursor.setPos(int(x), int(y))
    except Exception:
        pass


def GetKeyState(vk):
    return 0


def GetAsyncKeyState(vk):
    return 0


def keybd_event(bVk, bScan, dwFlags, _):
    return None


def mouse_event(dwFlags, dx, dy, dwData, dwExtraInfo=None):
    return None


def SendMessage(hwnd, message, wp=None, lp=None):
    return 0


def RegisterWindowMessage(name):
    return 0


def SetForegroundWindow(hwnd):
    return 0


def SetFocus(hwnd):
    return 0


def ShowWindow(hwnd, cmd):
    return 0


def DestroyWindow(hwnd):
    return 0


def IsZoomed(hwnd):
    return 0


def RedrawWindow(hwnd, *args):
    return 0


def SetProp(hwnd, name, value):
    return 0


def MonitorFromWindow(hwnd, flags=MONITOR_DEFAULTTONEAREST):
    return 0


def ShellExecute(hwnd, op, file, params=None, _dir=None, bShow=1):
    try:
        target = file
        if isinstance(target, bytes):
            target = target.decode("utf8", errors="replace")
        subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return 33
    except Exception:
        return 2


def PathFileExists(path):
    try:
        os.stat(path)
        return 1
    except OSError:
        return 0


def GetLocale():
    try:
        lang, _ = locale.getlocale()
    except Exception:
        lang = None
    if not lang:
        lang = os.environ.get("LANG", "en_US").split(".")[0]
    parts = lang.replace("-", "_").split("_")
    return (parts[0] if parts else "en", parts[1] if len(parts) > 1 else "")


def GetLastError():
    return 0


def IsUserAnAdmin():
    try:
        return os.geteuid() == 0
    except Exception:
        return False


def FailStub(*args, **kwargs):
    return 0


class CO_INIT:
    def __init__(self):
        pass


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    if name.isupper():
        return 0
    # Unknown Win32 call: return a no-op callable rather than breaking imports.
    def _stub(*args, **kwargs):
        return 0
    return _stub
