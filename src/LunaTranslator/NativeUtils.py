"""Linux implementation/facade for NativeUtils.

The Windows version lives in NativeUtils_win.py (ctypes bindings to
NativeUtils.dll).  On Linux we implement the portable pieces in Python and
provide safe, explicit stubs for the Windows-only helpers so the rest of the
application can import and run, with those features disabled in the UI.
"""
import ctypes
import ctypes.util
import functools
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from ctypes import (
    CFUNCTYPE,
    POINTER,
    c_char,
    c_char_p,
    c_double,
    c_int,
    c_size_t,
    c_uint,
    c_void_p,
    c_wchar_p,
)

import gobject

# ---------------------------------------------------------------------------
# Optional native shared library (distance/similarity/Markdown2Html/mecab...)
# ---------------------------------------------------------------------------
_native = None
_native_loaded = False


def _load_native():
    global _native, _native_loaded
    if _native_loaded:
        return _native
    _native_loaded = True
    for name in ("libNativeUtils.so", "NativeUtils.so"):
        p = os.path.join(os.path.abspath("files/DLL64"), name)
        if os.path.isfile(p):
            try:
                _native = ctypes.CDLL(p)
            except OSError:
                try:
                    _native = ctypes.CDLL(name)
                except OSError:
                    _native = None
            break
    return _native


def _load_cvutils():
    for name in ("libCVUtils.so", "CVUtils.so"):
        p = os.path.join(os.path.abspath("files/DLL64"), name)
        if os.path.isfile(p):
            return ctypes.CDLL(p)
    return None


# ---------------------------------------------------------------------------
# Pure-Python string utilities
# ---------------------------------------------------------------------------
def _levenshtein(s1: str, s2: str) -> int:
    if s1 == s2:
        return 0
    if not s1:
        return len(s2)
    if not s2:
        return len(s1)
    if len(s1) < len(s2):
        s1, s2 = s2, s1
    prev = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1, 1):
        cur = [i]
        for j, c2 in enumerate(s2, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (c1 != c2)))
        prev = cur
    return prev[-1]


def distance(s1, s2):
    return _levenshtein(s1 or "", s2 or "")


def similarity(s1, s2):
    s1 = s1 or ""
    s2 = s2 or ""
    m = max(len(s1), len(s2))
    if m == 0:
        return 1.0
    return 1.0 - _levenshtein(s1, s2) / m


def strnatcmp(a, b):
    import re
    def key(s):
        return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s or "")]
    try:
        ka, kb = key(a), key(b)
        return (ka > kb) - (ka < kb)
    except Exception:
        return 0


def Markdown2Html(md: str):
    lib = _load_native()
    if lib is not None and hasattr(lib, "Markdown2Html"):
        ret = []
        cb = CFUNCTYPE(None, c_char_p)(lambda s: ret.append(s.decode("utf8")))
        lib.Markdown2Html.argtypes = [c_char_p, c_void_p]
        lib.Markdown2Html(md.encode("utf8"), cb)
        if ret:
            return ret[0]
    try:
        import markdown
        return markdown.markdown(md or "")
    except Exception:
        return (md or "")


# ---------------------------------------------------------------------------
# Clipboard / process / misc helpers
# ---------------------------------------------------------------------------
def _qapp():
    try:
        from qtsymbols import QApplication
        return QApplication.instance()
    except Exception:
        return None


class _ClipBoard:
    @property
    def text(self):
        app = _qapp()
        if app is None:
            return ""
        try:
            from qtsymbols import QApplication
            md = QApplication.clipboard().mimeData()
            return md.text() if md is not None and md.hasText() else ""
        except Exception:
            return ""

    @text.setter
    def text(self, t: str):
        app = _qapp()
        if app is None:
            return
        try:
            from qtsymbols import QApplication
            QApplication.clipboard().setText(t)
        except Exception:
            pass

    def setText(self, t: str):
        self.text = t

    @property
    def files(self):
        app = _qapp()
        if app is None:
            return []
        try:
            from qtsymbols import QApplication
            md = QApplication.clipboard().mimeData()
            if md is not None and md.hasUrls():
                return [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
        except Exception:
            pass
        return []

    @property
    def image(self):
        app = _qapp()
        if app is None:
            return None
        try:
            from qtsymbols import QApplication, QByteArray, QBuffer
            img = QApplication.clipboard().image()
            if img.isNull():
                return None
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QBuffer.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            buf.close()
            return bytes(ba)
        except Exception:
            return None

    @image.setter
    def image(self, data: bytes):
        app = _qapp()
        if app is None or not data:
            return
        try:
            from qtsymbols import QApplication, QImage
            img = QImage()
            img.loadFromData(data)
            if not img.isNull():
                QApplication.clipboard().setImage(img)
        except Exception:
            pass


ClipBoard = _ClipBoard()


def ClipBoardListenerStart():
    return None


def ClipBoardListenerStop():
    return None


def GetProcessFileName(pid):
    try:
        return os.readlink(f"/proc/{int(pid)}/exe")
    except Exception:
        return ""


def getcurrexe():
    try:
        return os.readlink("/proc/self/exe")
    except Exception:
        return sys.executable


def GetParentProcessID(pid):
    try:
        with open(f"/proc/{int(pid)}/stat") as f:
            data = f.read()
        rp = data.rfind(")")
        return int(data[rp + 2:].split()[1])
    except Exception:
        return 0


def IsProcessRunning(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def collect_running_pids(pids):
    return [p for p in pids if IsProcessRunning(p)]


def GetProcessFirstWindow(pid):
    return 0


def Is64bit(pid):
    try:
        with open(f"/proc/{int(pid)}/exe", "rb") as f:
            hdr = f.read(5)
        return len(hdr) == 5 and hdr[4] == 2
    except Exception:
        return True


def IsDLLBit64(path):
    try:
        with open(path, "rb") as f:
            hdr = f.read(64)
        if hdr[:2] == b"MZ":
            pe = int.from_bytes(hdr[0x3C:0x40], "little")
            with open(path, "rb") as f:
                f.seek(pe + 4)
                m = f.read(2)
            return int.from_bytes(m, "little") == 0x8664
        if hdr[:4] == b"\x7fELF":
            return hdr[4] == 2
    except Exception:
        pass
    return True


def IsDLLBitSameAsMe(path):
    return True


def IsRunningOnWine():
    return False


def ListProcess(exe=None):
    result = {}
    try:
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            pid = int(name)
            try:
                path = os.readlink(f"/proc/{pid}/exe")
            except Exception:
                continue
            result.setdefault(path, []).append(pid)
    except Exception:
        pass
    if exe is None:
        return result
    return result.get(exe, [])


def mouseselectwindow(callback):
    # Not available without a desktop-specific picker; report cancel.
    def _():
        try:
            callback(0, None)
        except Exception:
            pass
    threading.Thread(target=_, daemon=True).start()


def GetProcessListenPort(path):
    return 0


def test_injectable(*pids):
    return False


def WinErrorMessage(code, module=None):
    return f"error {code}"


def CheckMaybeUNCFile(v):
    return v


def QueryVersion(exe):
    return ""


def ExtractExeIconData(file, large=False):
    try:
        icon = os.path.join("files", "static", "lunatranslator.png")
        if os.path.isfile(icon):
            with open(icon, "rb") as f:
                return f.read()
    except Exception:
        pass
    return None


def GetLnkTargetPath(lnk):
    return ("", "", "", "")


def CreateShortcut(*args, **kwargs):
    return None


def OpenFileEx(path):
    try:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except Exception:
        pass


def CreateUrlProtocol(exe):
    return None


def GetSelectedText():
    return None


def IsWindowViewable(hwnd):
    return True


def IsDark():
    app = _qapp()
    if app is None:
        return False
    try:
        from qtsymbols import QPalette, QColor
        c = app.palette().color(QPalette.ColorRole.Window)
        return c.lightness() < 128
    except Exception:
        return False


def GetDevicePixelRatioF(hwnd):
    app = _qapp()
    try:
        scr = app.primaryScreen() if app else None
        return float(scr.devicePixelRatio()) if scr else 1.0
    except Exception:
        return 1.0


def IsMultiDifferentDPI():
    return False


def MouseMoveWindow(hwnd):
    return None


def SetWindowInTaskbar(hwnd, flag, *args):
    return None


def SetTheme(hwnd, dark, *args):
    return None


def SetCornerNotRound(hwnd, *args):
    return None


def setAeroEffect(hwnd, *args):
    return None


def setAcrylicEffect(hwnd, *args):
    return None


def clearEffect(hwnd, *args):
    return None


def SetWindowExtendFrame(*args, **kwargs):
    return None


def SetWindowFrameRgn(*args, **kwargs):
    return None


def ClearWindowRgn(*args, **kwargs):
    return None


def ExcludeFromCapture(hwnd):
    return False


def ClearFromCapture(hwnd):
    return False


def GetPackagePathByPackageFamily(name):
    return ""


def FindPackages(checkid):
    return []


def ListEndpoints(isinput):
    return []


def GetLiveCaptionsText(pid):
    return ""


def ShowLiveCaptionsWindow(pid, show):
    return None


def SuspendResumeProcess(pid, suspend):
    return None


def SetCurrProcessMute(mute):
    return None


def MonitorPidVolume(pid):
    return None


def StartMonitorVolume(cb):
    return None


def GetProcessMemory(pid):
    return 0


def GetProcessVRAM(pid):
    return 0


def ListXpuVendors(gpu=True):
    return []


def LCIDToLocaleNameEx(lcid):
    return ""


def find_sole_opaque_window(x1, y1, x2, y2, exclude_pid):
    return 0


def globalmessagelistener(*args, **kwargs):
    return None


def dispatchcloseevent():
    return None


def RunMessageLoop():
    return None


def CreateMessageWindow(*args, **kwargs):
    return 0


def CreateSelectRangeWindow(*args, **kwargs):
    return 0


def CreateSelectRangeWindow_CB(cb):
    return cb


def WindowMessageCallback_t(cb):
    return cb


def WinEventHookCALLBACK_t(cb):
    return cb


def MonitorPidVolume_callback_t(cb):
    return cb


hotkeycallback_t = CFUNCTYPE(None)
__hotkeycallback_s = {}


def RegisterHotKey(_, cb):
    # Global hotkeys are not wired on Linux yet; report failure.
    return 0


def UnRegisterHotKey(uid):
    try:
        __hotkeycallback_s.pop(uid, None)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Screen capture (X11/Qt based)
# ---------------------------------------------------------------------------
def _png_bytes_from_qimage(img):
    from qtsymbols import QByteArray, QBuffer
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def _session_is_wayland():
    if os.environ.get("WAYLAND_DISPLAY"):
        return True
    return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _capture_via_spectacle():
    if not shutil.which("spectacle"):
        return None
    from qtsymbols import QImage
    path = gobject.gettempdir("luna_screen_capture.png")
    try:
        with open(path, "wb"):
            pass
    except Exception:
        return None
    try:
        subprocess.run(
            ["spectacle", "-b", "-n", "-f", "-o", path],
            timeout=15,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        return None
    for _ in range(80):
        try:
            if os.path.getsize(path) > 0:
                img = QImage(path)
                if not img.isNull():
                    return img
        except OSError:
            pass
        time.sleep(0.05)
    return None


def _grab_full_desktop_qimage():
    from qtsymbols import QApplication
    if _session_is_wayland():
        img = _capture_via_spectacle()
        if img is not None:
            return img
    app = _qapp()
    if app is None:
        return None
    screen = QApplication.primaryScreen()
    if screen is None:
        return None
    pm = screen.grabWindow(0)
    if pm is None or pm.isNull():
        return None
    return pm.toImage()


def _grab_screen(x1, y1, x2, y2):
    from qtsymbols import QApplication
    full = _grab_full_desktop_qimage()
    if full is None or full.isNull():
        return None
    geo = QApplication.primaryScreen().virtualGeometry()
    sx = full.width() / max(1, geo.width())
    sy = full.height() / max(1, geo.height())
    # callers pass inclusive right/bottom (QRect.right()/bottom())
    rx = int(x1) - geo.x()
    ry = int(y1) - geo.y()
    rw = int(x2) - int(x1) + 1
    rh = int(y2) - int(y1) + 1
    if rw <= 0 or rh <= 0:
        return None
    crop = full.copy(
        int(round(rx * sx)), int(round(ry * sy)),
        max(1, int(round(rw * sx))), max(1, int(round(rh * sy))),
    )
    if crop.isNull():
        return None
    if sx != 1.0 or sy != 1.0:
        crop = crop.scaled(rw, rh)
    return crop


def GdiCropImage(x1, y1, x2, y2, hwnd=None, curr=-1):
    img = _grab_screen(x1, y1, x2, y2)
    if img is None:
        return False, None
    try:
        return True, _png_bytes_from_qimage(img)
    except Exception:
        return False, None


def GdiGrabWindow(hwnd):
    img = GdiCropImage(0, 0, 100000, 100000)
    return img[1]


def GdiCropImage2(*args, **kwargs):
    return GdiCropImage(*args, **kwargs)


# ---------------------------------------------------------------------------
# Subprocess helper
# ---------------------------------------------------------------------------
class AutoKillProcess:
    def setkill(self, kill):
        self._kill = kill

    def __init__(self, commandorpid, path=None, hide=True, kill=True):
        import shlex
        self._kill = kill
        self._proc = None
        if isinstance(commandorpid, int):
            self.pid = commandorpid
            return
        if isinstance(commandorpid, (list, tuple)):
            argv = [str(x) for x in commandorpid]
        else:
            argv = shlex.split(str(commandorpid))
            if not argv:
                argv = [str(commandorpid)]
        if not os.path.isabs(argv[0]) and path and not shutil.which(argv[0]):
            cand = os.path.join(path, argv[0])
            if os.path.exists(cand):
                argv[0] = cand
        try:
            self._proc = subprocess.Popen(
                argv, cwd=path or None,
                stdout=subprocess.DEVNULL if hide else None,
                stderr=subprocess.DEVNULL if hide else None,
                start_new_session=True,
            )
            self.pid = self._proc.pid
        except Exception:
            self.pid = 0

    def kill(self):
        try:
            if self._proc is not None:
                os.killpg(os.getpgid(self._proc.pid), signal.SIGKILL)
        except Exception:
            pass

    def __del__(self):
        if getattr(self, "_kill", False):
            self.kill()


def CreateProcessWithJob(commandline, path, pid_ptr, hide, kill):
    p = AutoKillProcess(commandline, path, hide, kill)
    if pid_ptr is not None:
        try:
            pid_ptr[0] = p.pid
        except Exception:
            pass
    return p


def CreateJobForProcess(pid, kill):
    return AutoKillProcess(pid, kill=kill)


def SetJobAutoKill(handle, kill):
    try:
        handle._kill = kill
    except Exception:
        pass


class SimpleLock:
    def __init__(self, name):
        self.name = name
        self._fd = None


def GetSecurityAttributes():
    return None


def SimpleCreateEvent(name):
    return SimpleLock(name)


def SimpleCreateMutex(name):
    return SimpleLock(name)


# ---------------------------------------------------------------------------
# Windows-only feature stubs (kept importable; UI disables them on Linux)
# ---------------------------------------------------------------------------
class SAPI:
    @staticmethod
    def List():
        return []

    @staticmethod
    def Speak(*args, **kwargs):
        return None


class WinRT:
    @staticmethod
    def OCR_check_language_valid(lang):
        return False

    @staticmethod
    def OCR(data, lang):
        return []

    @staticmethod
    def OCR_get_AvailableRecognizerLanguages():
        return []

    @staticmethod
    def capture_window(hwnd, blackborderremove=False):
        return None


class _StubWebView:
    def __init__(self, *args, **kwargs):
        self._html = ""
        self._url = ""

    def set_html(self, html, *args, **kwargs):
        self._html = html

    def setHtml(self, html, *args, **kwargs):
        self._html = html

    def set_url(self, url, *args, **kwargs):
        self._url = url

    def evaljs(self, js, *args, **kwargs):
        return None

    def navigate(self, url, *args, **kwargs):
        self._url = url

    def resize(self, *args, **kwargs):
        return None

    def destroy(self, *args, **kwargs):
        return None

    def setfocus(self, *args, **kwargs):
        return None

    def __getattr__(self, name):
        def _noop(*args, **kwargs):
            return None
        return _noop


class AbstractWebView(_StubWebView):
    pass


class _WebViewExtensionsStub:
    def Add(self, *a, **k):
        return None
    def List(self, *a, **k):
        return []
    def Manifest_Info(self, *a, **k):
        return {}
    def Enable(self, *a, **k):
        return None
    def Remove(self, *a, **k):
        return None


class WebView2(_StubWebView):
    Extensions = _WebViewExtensionsStub()

    @staticmethod
    def DetectVersion():
        return None

    @staticmethod
    def FindFixedRuntime():
        return False

    def __init__(self, *args, **kwargs):
        super().__init__()


class EdgeHtml(_StubWebView):
    def __init__(self, *args, **kwargs):
        super().__init__()


class MSHTML(_StubWebView):
    def __init__(self, *args, **kwargs):
        super().__init__()


class MenuItem:
    def __init__(self, *args, **kwargs):
        pass


class loopbackrecorder:
    data = None
    ptr = None

    def __init__(self):
        raise Exception("Audio loopback capture is not supported on Linux")

    def stop(self):
        pass


_mecab_funcs = None


def _mecab_native():
    global _mecab_funcs
    if _mecab_funcs is not None:
        return _mecab_funcs
    lib = _load_native()
    if lib is None:
        raise Exception("NativeUtils.so not found")
    init = lib.mecab_init
    init.argtypes = (c_char_p,)
    init.restype = c_void_p
    parse = lib.mecab_parse
    parse.argtypes = (c_void_p, c_char_p, c_void_p)
    parse.restype = ctypes.c_bool
    codec = lib.mecab_dictionary_codec
    codec.argtypes = (c_void_p,)
    codec.restype = c_char_p
    end = lib.mecab_end
    end.argtypes = (c_void_p,)
    _cb = CFUNCTYPE(None, c_char_p, c_char_p)
    _mecab_funcs = (init, parse, codec, end, _cb)
    return _mecab_funcs


class mecab:
    def __init__(self, path: str):
        self.path = path
        init, parse, codec, end, _cb = _mecab_native()
        self._ptr = init(path.encode("utf8"))
        self._parse = parse
        self._codec = codec
        self._end = end
        self._cb_t = _cb

    def __bool__(self):
        return bool(self._ptr)

    def __del__(self):
        try:
            if getattr(self, "_ptr", None):
                self._end(self._ptr)
                self._ptr = None
        except Exception:
            pass

    @property
    def dictionary_codec(self):
        if not self._ptr:
            return "utf8"
        c = self._codec(self._ptr)
        if not c:
            return "utf8"
        try:
            return c.decode("utf8")
        except Exception:
            return "utf8"

    def _append(self, res, codec, surf, feat):
        try:
            s = surf.decode(codec or "utf8", errors="replace")
            f = feat.decode(codec or "utf8", errors="replace")
        except Exception:
            s = surf.decode("utf8", errors="replace")
            f = feat.decode("utf8", errors="replace")
        import csv as _csv
        try:
            fields = list(_csv.reader([f]))[0]
        except Exception:
            fields = f.split(",")
        res.append([s, fields])

    def parse(self, text: str):
        if not self._ptr:
            raise Exception("MeCab dictionary not available")
        res = []
        cl = (self.dictionary_codec or "utf8").lower()
        py_codec = "utf8"
        if cl.startswith("utf-16") or cl.startswith("utf16"):
            py_codec = "utf-16-le"
        elif cl.startswith("euc"):
            py_codec = "euc_jp"
        elif cl.startswith("sjis") or cl.startswith("shift"):
            py_codec = "shift_jis"
        # C++ side decodes bytes itself via MeCab; input is expected in
        # dictionary charset (utf8 for unidic/ipadic-utf8).
        try:
            data = text.encode(cl if cl in ("utf8", "utf-8") else "utf8")
        except Exception:
            data = text.encode("utf8")
        cb = self._cb_t(functools.partial(self._append, res, py_codec))
        ok = self._parse(self._ptr, data, ctypes.cast(cb, c_void_p))
        if not ok:
            raise Exception("mecab_parse failed")
        return res


def AES_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    raise Exception("AES_decrypt native helper is not available")


class AdaptersService:
    @staticmethod
    def init(callback):
        return None

    @staticmethod
    def uninit():
        return None


AdaptersServiceStartMonitor_Callback = CFUNCTYPE(None)
AdaptersServiceAdapterInfos_Callback = CFUNCTYPE(None, c_uint, c_uint, c_uint, c_wchar_p)
AdaptersServiceStartMonitor = lambda *a, **k: None
AdaptersServiceAdapterInfos = lambda *a, **k: None
AdaptersServiceUninitialize = lambda *a, **k: None

winrt_OCR = lambda *a, **k: None
winrt_OCR_check_language_valid = lambda *a, **k: False
winrt_OCR_get_AvailableRecognizerLanguages = lambda *a, **k: None
winrt_capture_window = lambda *a, **k: None

glens_create_request = lambda *a, **k: None
glens_create_request_CB = lambda cb: cb
glens_parse_response = lambda *a, **k: None
glens_parse_response_CB = lambda cb: cb

wcocr_init = lambda *a, **k: None
wcocr_destroy = lambda *a, **k: None
wcocr_ocr = lambda *a, **k: False
wcocr_ocr_CB = lambda cb: cb

webview_destroy = lambda *a, **k: None
webview_resize = lambda *a, **k: None
webview_setfocus = lambda *a, **k: None
webview_evaljs = lambda *a, **k: None
webview_bind = lambda *a, **k: None
webview_navigate = lambda *a, **k: None
webview_sethtml = lambda *a, **k: None
webview_put_PreferredColorScheme = lambda *a, **k: None
webview_put_ZoomFactor = lambda *a, **k: None
webview_get_ZoomFactor = lambda *a, **k: 1.0
html_get_current_url = lambda *a, **k: ""
html_get_select_text = lambda *a, **k: None
html_get_select_text_cb = lambda cb: cb
html_get_html = lambda *a, **k: ""
html_check_ctrlc = lambda *a, **k: False
html_version = lambda *a, **k: 0
html_new = lambda *a, **k: 0

SearchDllPath = lambda filename: None
AnalysisDllExports = lambda file: []
AnalysisDllImports = lambda file, needNameOnly=True, Allimports=True: []

bass_code_cast = lambda bs, to="mp3", mp3kbps=0, opusbitrate=0: bs
bass_handle_create = lambda *a, **k: 0
bass_handle_free = lambda *a, **k: None
bass_handle_play = lambda *a, **k: None
bass_handle_isplaying = lambda *a, **k: False
bass_stream_handle_create = lambda *a, **k: 0
bass_stream_push_data = lambda *a, **k: None


class dll:
    pass


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    # Last-resort no-op for Windows-only helpers not used on Linux paths.
    def _stub(*args, **kwargs):
        return None
    return _stub
