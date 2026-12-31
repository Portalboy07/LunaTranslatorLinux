"""Lightweight Qt HTML viewer used on Linux instead of WebView2/EdgeHtml.

Implements the small subset of the AbstractWebviewWidget interface used by
showword / auto_select_webview (setHtml, navigate, eval, bind, getHtml,
set_zoom, get_zoom) on top of QTextBrowser so dictionary results and other
HTML panes render without the Windows-only webview components.
"""
import os

from qtsymbols import *


class QtHtmlView(QTextBrowser):
    on_load = pyqtSignal(str)
    on_ZoomFactorChanged = pyqtSignal(float)

    def __init__(self, parent=None, *args, **kwargs):
        super().__init__(parent)
        self._raw_html = ""
        self._zoom = 1.0
        self._bound = {}
        self.on_menu = None
        self.html_limit = 1 << 30
        self.setOpenExternalLinks(True)
        self.setOpenLinks(False)

    def parsehtml(self, html):
        return html or ""

    def setHtml(self, html):
        self._raw_html = html or ""
        try:
            super().setHtml(self._raw_html)
        except Exception:
            try:
                self.setPlainText(self._raw_html)
            except Exception:
                pass

    def navigate(self, url):
        if not url:
            return
        try:
            target = url
            if target.startswith("file://"):
                target = target[7:]
            if os.path.isfile(target):
                with open(target, "r", encoding="utf8", errors="ignore") as f:
                    self.setHtml(f.read())
                return
            self.setSource(QUrl(url))
        except Exception:
            pass

    def getHtml(self, elementid=None):
        if elementid:
            return self._raw_html
        return self._raw_html

    def eval(self, js, callback=None):
        # No JavaScript engine in QTextBrowser; report nothing.
        if callback is not None:
            try:
                callback(None)
            except Exception:
                pass

    def bind(self, fname, func):
        self._bound[fname] = func

    def set_zoom(self, zoom):
        try:
            zoom = float(zoom)
        except Exception:
            return
        self._zoom = zoom
        try:
            self.zoomOut(0)
            self.zoomIn(0)
        except Exception:
            pass

    def get_zoom(self):
        return self._zoom

    def put_PreferredColorScheme(self, darklight):
        return None

    def set_callbacks(self, *args, **kwargs):
        return None

    def resize(self, *args, **kwargs):
        return super().resize(*args, **kwargs)

    def __getattr__(self, name):
        # Ignore the various webview-only callbacks used by optional features.
        def _noop(*_a, **_k):
            return None
        return _noop

    def mouseReleaseEvent(self, e):
        # Allow clicking links to navigate internally / open externally.
        try:
            anchor = self.anchorAt(eventpos(e))
            if anchor:
                if anchor.startswith(("http://", "https://")):
                    import subprocess
                    subprocess.Popen(["xdg-open", anchor],
                                     stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                    return
                self.navigate(anchor)
                return
        except Exception:
            pass
        return super().mouseReleaseEvent(e)
