import sys
from traceback import print_exc

if sys.platform == "win32":
    import winreg
else:
    winreg = None


class HKey:
    def __init__(self, hkey):
        self.hkey = hkey

    def __del__(self):
        try:
            if winreg is not None:
                winreg.CloseKey(self.hkey)
        except Exception:
            pass

    def query(self, key: str):
        if winreg is None:
            return None
        try:
            return winreg.QueryValueEx(self.hkey, key)[0]
        except FileNotFoundError:
            return None

    def open(self, subpath: str, read: bool = False, query: bool = False):
        if winreg is None:
            return None
        access = winreg.KEY_QUERY_VALUE if query else (winreg.KEY_READ if read else 0)
        try:
            h = winreg.OpenKey(self.hkey, subpath, 0, access)
            return HKey(h)
        except FileNotFoundError:
            return None

    def enum(self):
        if winreg is None:
            return
        idx = 0
        while True:
            try:
                yield winreg.EnumKey(self.hkey, idx)
                idx += 1
            except OSError:
                break


if winreg is not None:
    CURRENT_USER = HKey(winreg.HKEY_CURRENT_USER)
    LOCAL_MACHINE = HKey(winreg.HKEY_LOCAL_MACHINE)
else:
    CURRENT_USER = HKey(None)
    LOCAL_MACHINE = HKey(None)
