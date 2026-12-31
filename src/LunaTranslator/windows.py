import sys

if sys.platform == "win32":
    from windows_win import *
else:
    from windows_linux import *
