# LunaTranslator → Linux: Windows API inventory and port plan

Clone: `https://github.com/HIllya51/LunaTranslator.git` @ `7f9a76fed`
Scope: every Windows-only API/dependency found by scanning `src/LunaTranslator` (Python) and `src/NativeImpl` (C++). No porting changes made yet.

---

## 1. Startup blockers (app cannot even import on Linux today)

| # | Where | What breaks |
|---|-------|-------------|
| 1 | `src/LunaTranslator/windows.py:1-15,218-224` | Top-level `from ctypes import windll` + `ctypes.wintypes`; module-level `_user32 = windll.User32`, `_gdi32`, `_kernel32`, `_shell32`, `_advapi32`, `_shlwapi`, `_ole32`. Imported by `main.py`, `LunaTranslator.py` and 20 other files. `ctypes.windll` does not exist on Linux → immediate `ImportError`. |
| 2 | `src/LunaTranslator/gobject.py:8-11,110-126` | `libcurl_dll = "libcurl.dll"`; `runtimedir` assumes Windows runtime folders; `platform.version()` on Linux is a string like `"6.x.y-arch"` / kernel build → `tuple(int(_) for _ in platform.version().split("."))` raises `ValueError` at import. `sys_le_xp`, `sys_ge_win_10`, etc. are computed from that. |
| 3 | `src/LunaTranslator/NativeUtils.py:46` | `CDLL(gobject.GetDllpath("NativeUtils.dll"))` at import, then resolves ~100 exported symbols on the next lines. Linux build produces `libNativeUtils.so` with only the cross-platform subset (`tools.cpp`) → `AttributeError` at import. |
| 4 | `src/LunaTranslator/CVUtils.py:32` | `CDLL(gobject.GetDllpath("CVUtils.dll"))` (also `_DelayLoadCVUtils`). Linux build produces a `.so`, not `.dll`. |
| 5 | `src/LunaTranslator/gui/fluent/__init__.py:16` | Top-level `from winreg import ConnectRegistry, OpenKey, QueryValueEx, HKEY_CURRENT_USER` → `ModuleNotFoundError` on Linux. |
| 6 | `src/LunaTranslator/myutils/regedit.py:1` | Top-level `import winreg`. Imported by `myutils/localetools.py`, `ocrengines/tesseract5.py`, `translator/*`. |
| 7 | `src/LunaTranslator/network/client/libcurl/libcurl.py:18` | `CDLL(gobject.GetDllpath(gobject.libcurl_dll))` → Windows DLL name. (Default network backend in `defaultconfig/config.json` is `"network": 1` = libcurl.) |
| 8 | `src/LunaTranslator/myutils/config.py:645-680` | `checkintegrity()` requires `NativeUtils.dll`, `onnxruntime.dll`, `DirectML.dll`, `CVUtils.dll`, `bass*.dll`, `libcurl*.dll`, `LunaHook/*.dll`, `LunaSubProcess*.exe`, `Magpie.Core.exe`; also rejects non-Win10. Called unconditionally in `main.py`. |
| 9 | `src/LunaTranslator/main.py:37-69,75-114` | `prepareqtenv()` loads `Qt5Core.dll` etc. from Windows runtime dirs; `overridepathexists()` uses `windows.PathFileExists` and `windows.ShellExecute`; sets `os.startfile` (does not exist on Linux Python — needs `xdg-open` shim). `checklang()` calls `windows.GetLocale()`. |
| 10 | `src/LunaTranslator/main.py:262-281` | `NativeUtils.SimpleCreateMutex` + `windows.GetLastError() == windows.ERROR_ALREADY_EXISTS` for single-instance check. |

---

## 2. Priority 1 — OCR translation overlay

### Where the code is
- `src/LunaTranslator/gui/ocrtranslationoverlay.py` — overlay window (`OCRTranslationOverlay`), capture guard (`_CaptureGuard` / `capture_without_overlays`), revision/provenance routing.
- `src/LunaTranslator/gui/rangeselect.py` — selection frame and region UI.
- `src/LunaTranslator/gui/translatorUI.py` + `LunaTranslator.py` — topmost/follow-window logic.

### Windows-specific APIs used
| API / call | File:line | Purpose | Linux problem / replacement |
|---|---|---|---|
| `windows.WindowFocus.giveup(hwnd)` / `retrieve` | `windows.py:150-165`; called in `ocrtranslationoverlay.py:383`, `rangeselect.py:414`, `LunaTranslator.py:1626` | `SetWindowLong(GWL_EXSTYLE, WS_EX_NOACTIVATE)` so overlay/selection never steals focus | X11: Qt `WindowDoesNotAcceptFocus` / `_NET_WM_STATE`; Wayland: usually honored via Qt flags, verify. |
| `windows.MouseTrans.set/unset(hwnd)` | `windows.py:168-183`; `ocrtranslationoverlay.py:384`, `translatorUI.py:1338-1343` | Toggle `WS_EX_TRANSPARENT` click-through | X11: Qt `WindowTransparentForInput` works; Wayland: Qt does **not** support `WindowTransparentForInput` reliably → input region needs layer-shell/xdg-shell workaround or XWayland/X11. |
| `windows.MoveWindow(hwnd, x, y, w, h, repaint)` | `ocrtranslationoverlay.py:497`, `rangeselect.py:601`, `translatorUI.py:1492`, `usefulwidget.py` | Position overlay at physical selection rect | Qt geometry is logical pixels; Wayland forbids client positioning of regular xdg-shell windows → overlay must use `wlr-layer-shell` (wlroots) / compositor-specific or KWin rules, or run on X11. |
| `ctypes.windll.dwmapi.DwmFlush()` | `ocrtranslationoverlay.py:177,237` | Wait for compositor to present after hide/exclude | Replace with Qt frame-settle / `QApplication.processEvents()` + short delay or compositor sync. |
| `NativeUtils.ExcludeFromCapture(hwnd)` / `ClearFromCapture(hwnd)` | `ocrtranslationoverlay.py:216,251` | `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` so overlay is not in screenshots | No cross-compositor equivalent. On X11, capture window pixels from root excluding overlay or temporarily hide; on Wayland, portal capture returns composited image → temporarily hide overlay before capture (already fallback path). |
| `NativeUtils.find_sole_opaque_window(...)` | `ocrtext.py:100` | Probe a unique opaque window to grab window DC without overlay | X11: `XCompositeNameWindowPixmap`/window pixmap if available; Wayland: not possible; use region screen capture with overlay hidden. |
| `windows.GetWindowRect(gobject.base.translation_ui.winid)` | `ocrtext.py:62` | White out own main window from desktop screenshot | Qt `frameGeometry()`/`geometry()` can replace. |
| `NativeUtils.SetWindowFrameRgn` / `ClearWindowRgn` | `rangeselect.py:485,489` | Frame-only region window (`SetWindowRgn`) | Qt `QRegion.setMask()` / `setMask`. |
| `NativeUtils.CreateSelectRangeWindow` | `rangeselect.py:702` | Native C++ transparent selection window + mouse hook | Reimplement in Qt (`QWidget` frameless translucent with mouse tracking) — Qt already has `rangeadjust`. |
| `windows.MonitorFromWindow`, `GetKeyState(VK_LBUTTON)`, `GetForegroundWindow` | `rangeselect.py:355-361` | Drag/click screen region selection across monitors | Qt `QGuiApplication.screens()`, `QGuiApplication.screenAt`; global mouse state via X11 or `/dev/input` (Wayland blocks global input) — selection widget can use normal Qt mouse events while it is on screen. |
| `windows.GetAsyncKeyState` (OCR trigger events, key state polling) | `ocrtext.py:484`, `LunaTranslator.py:1478`, `transhist.py:299,571`, `rendertext/webview.py:188-200`, `showword.py` | Poll global modifier/mouse/key state | X11: `XQueryKeymap`/XInput; Wayland: global key state not available to normal clients. |
| `window.setWindowFlags(... WindowStaysOnTopHint ...)` + `raise_()` | `ocrtranslationoverlay.py:356-362` | Always-on-top overlay | X11: `_NET_WM_STATE_ABOVE` works; Wayland: layer-shell needed for always-on-top above fullscreen games. |
| `Qt.WA_TranslucentBackground` | `ocrtranslationoverlay.py:363` | Transparent overlay | Works on X11 with compositor; Wayland works natively. |

### Key takeaway
Qt-level overlay drawing/text layout in `OCRTranslationOverlay` is portable (`paintEvent` only uses QPainter/QFont). The non-portable parts are:
1. window positioning/stacking/click-through/always-on-top (especially on Wayland),
2. global screen capture and capture exclusion,
3. global key/mouse state and selection-window creation,
4. physical-pixel coordinate handling (Windows DPI model vs X11/Wayland DPR).

**Decision required:** target X11 (or XWayland) first, or Wayland-first (needs layer-shell + PipeWire/portal capture). X11 is far simpler and is what most Wine/Proton setups use; Wayland requires a platform-specific backend.

---

## 3. Priority 1 — OCR pipeline

### 3.1 Screen capture feeding OCR
| API / call | File:line | Purpose |
|---|---|---|
| `NativeUtils.GdiCropImage(x1,y1,x2,y2,hwnd,curr)` | `myutils/ocrutil.py:12`; `ocrtext.py:31` | Capture region from a window DC (`BitBlt`/`PrintWindow` in `src/NativeImpl/NativeUtils/screenshot.cpp`) or desktop (`curr=1`). `curr=-1` auto tries window then desktop. |
| `NativeUtils.GdiGrabWindow(hwnd)` | `myutils/hwnd.py:87` | Grab whole window screenshot (BitBlt/PrintWindow). |
| `NativeUtils.WinRT.capture_window(hwnd)` | `myutils/hwnd.py:91` | `Windows.Graphics.Capture` fallback (`NativeUtils/winrt/winrtsnapshot.cpp`). |
| `_desktopshot()` | `ocrtext.py:50-68` | Desktop capture then white-out own window (`GetWindowRect`). |
| `ocrtext.py:98-114` (`imageCutEx`, `_imageCutInplace`) | `ocrtext.py` | Window-first capture; on failure, desktop capture with overlay exclusion/hide. |

Linux replacements needed in `myutils/ocrutil.py`:
- X11: `XGetImage` (XShmGetImage) of root window or `QScreen.grabWindow(0, x, y, w, h)`; window pixmap via XComposite if targeting a specific window.
- Wayland: `xdg-desktop-portal` `org.freedesktop.portal.Screenshot` (prompts user each time, slow) or `ScreenCast` + PipeWire capture pipeline (one-time portal permission, continuous frames) — this is the real Wayland capture solution.
- Hide overlay around capture as existing fallback logic already does.

### 3.2 OCR engines — compatibility matrix
| Engine | File | Windows dependency | Linux status / plan |
|---|---|---|---|
| `local` (default, `"use": true` in default config) | `ocrengines/local.py` | Loads `CVUtils.dll`; ONNX Runtime binary; GPU via DirectML/OpenVINO; `GetDeviceInfoD3D12`, `OcrIsProviderAvailable`. C++ has `_WIN32` branches with Linux CPU stub already (`CVUtils/localocr.cpp:245-305`, `libonnxruntime.cmake` downloads Linux CPU onnxruntime 1.24.4). | **Best native OCR candidate.** Build `CVUtils.so` with Linux branch, fix Python `.dll`→`.so`, fix `wchar_t*` model paths on Linux (`OcrInit`), disable GPU UI on Linux, verify OpenCV/ORT linking. |
| `windowsocr` | `ocrengines/windowsocr.py` | `NativeUtils.WinRT.OCR*` (`NativeUtils/winrt/winrtocr.cpp`) — Windows 10 WinRT OCR languages | Windows-only; drop on Linux (or hide). |
| `SnippingTool` | `ocrengines/SnippingTool.py` | `LunaSubProcess.SnippingTool` (`LunaSubprocess/SnippingTool.cpp`) + Windows package APIs (`GetPackagePathByPackageFamily`) | Windows-only; drop. |
| `weixinocr` | `ocrengines/weixinocr.py` | `NativeUtils.wcocr_*` (`NativeUtils/needprotobuf/wcocr.cpp`), WeChat/QQ DLLs, `QueryVersion` | Windows-only; drop. |
| `googlelens` | `ocrengines/googlelens.py` | `NativeUtils.glens_create_request` / `glens_parse_response` (protobuf C++ `needprotobuf/glens.cpp`; pure protobuf, already compiled on Linux per CMake) | Port C++/Python glue (no Win32 in glens.cpp? verify) or call Google Lens HTTP from Python. |
| `tesseract5` | `ocrengines/tesseract5.py` | `myutils/regedit.py` `LOCAL_MACHINE.open(r"SOFTWARE\Tesseract-OCR")`, hardcodes `tesseract.exe`, invokes via `subprochiderun` | Easy port: `shutil.which("tesseract")`, fix `--list-langs` parsing, quote handling (POSIX shlex/subprocess list). |
| `mangaocr` | `ocrengines/mangaocr.py` | Pure Python HTTP to local `127.0.0.1:port` | Works as-is (needs external manga-ocr server). |
| `selfbuild` | `ocrengines/selfbuild.py` | User script | Works. |
| Cloud engines: `baiduocr_X`, `txocr`, `ocrspace`, `googlecloudvision`, `bing`, `xunfei`, `youdaocr`, `volcengine`, `chatgptlike` | `ocrengines/*.py` | HTTP via custom `requests.py` → `network.client.libcurl` (`libcurl.dll`) or `winhttp` | Work once network transport is fixed (use system libcurl.so or Python `requests`/urllib). |

Also OCR-related utilities:
- `myutils/ocrutil.py` `imageCut()` calls `NativeUtils.GdiCropImage`.
- `ocrtext.py` uses `CVUtils.cvMat` MSSIM stability comparison (`NativeUtils.distance`, `imageCut`, `ocr_run`); `CVUtils` Linux build must work.
- `CVUtils.py`: `LocalOCR`, `cvMat`, `MSSIM`, `OcrIsProviderAvailable("DML")`, `GetDeviceInfoD3D12()` — on Linux return CPU only.
- `core/ocrenignes/baseocrclass.py` pure Python.
- OCR output routing and overlay provenance (`OCRRegionText`, `overlay_source_displays`, etc.) is pure Python and portable.

---

## 4. Other text sources

| Source | File | Windows APIs | Linux |
|---|---|---|---|
| Text hook | `textio/textsource/texthook.py`, `LunaSubProcess.py`, `NativeImpl/LunaHook`, `LunaSubprocess` | Injects `LunaHook32/64.dll` into game process via `LunaSubprocess.dllinject_run`, `ListProcess`, `GetWindowThreadProcessId`, `GetProcessFileName`, `Is64bit`, `test_injectable`, `collect_running_pids`, named pipes, file mappings, `WaitForSingleObject`, `OpenProcess`, `ShellExecute`, `LunaHost32/64.dll` | **Windows-only** (x86/x64 process injection + hooking). On Linux: disable/hide; alternatively text hook under Wine/Proton is a separate large project. Native Linux games would need per-engine hooking (not in scope initially). |
| Clipboard | `textio/textsource/copyboard.py`, `myutils/hwnd.py` | `NativeUtils.ClipBoardListenerStart/Stop` (Win32 clipboard listener/global message), `.text`, `.files`, `.image` get/set | Replace with Qt `QClipboard` (`dataChanged`, `text()`, `mimeData()` URLs, image). |
| Live Captions | `textio/textsource/mssr.py` | `LiveCaptions.exe` under `C:\Windows`, `MicrosoftWindows.Speech.*` packages, WinRT/SAPI via `NativeUtils`, `ShowLiveCaptionsWindow`, `GetLiveCaptionsText`, `ListEndpoints`, `GetParentProcessID`, `QueryVersion` | Windows-only; drop or replace with Linux speech-to-text (not priority). |
| File trans | `textio/textsource/filetrans.py` | Pure Python | Works. |

---

## 5. Native libraries (`src/NativeImpl`)

### 5.1 What is already Linux-aware
`src/NativeImpl/CMakeLists.txt` has Linux branch:
- `NativeUtils`: **only `tools.cpp`** (levenshtein/similarity, natural sort, mecab, Markdown2Html, AES, protobuf glens/wcocr sources? `needprotobuf` compiled on both, though `needprotobuf/CMakeLists.txt` maybe Windows-only for wcocr).
- `CVUtils`: compiles `similarity.cpp`, `ortwrapper.cpp`, `dbcrnn.cpp`, `localocr.cpp` with Linux OpenCV + ONNX Runtime CPU (`libonnxruntime.cmake` Linux path exists, downloads `Microsoft.ML.OnnxRuntime` 1.24.4 linux-x64/arm64, creates `libonnxruntime.so.1` symlink).
- Scripts exist: `scripts/configure64linux.sh`, `scripts/build64linux.sh` (copies `*.so*` to `files/DLL64`).
- **Not built on Linux:** `exec` (PyStand launcher), `LunaSubprocess`, `LunaHook`, `NativeUtils/{loopbackaudio,winrt,webview,bass}` and all Windows `.cpp`.

### 5.2 `NativeUtils.dll` → needs Linux `libNativeUtils.so` reimplementation/stubs
Python `NativeUtils.py` binds all of these at import (must be lazy/guarded on Linux). Groups and Python-facing functions:

- **Process / window**: `ListProcess`, `GetProcessFileName`, `GetProcessFirstWindow`, `GetParentProcessID`, `IsProcessRunning`, `Is64bit`, `collect_running_pids`, `test_injectable`, `mouseselectwindow`, `find_sole_opaque_window`, `IsWindowViewable`, `GetSelectedText`, `GetProcessListenPort`, `SuspendResumeProcess`, `CreateProcessWithJob`, `CreateJobForProcess`, `SetJobAutoKill`, `AutoKillProcess`, `GetCurrentExe`/`getcurrexe`, `IsDLLBit64`, `IsDLLBitSameAsMe`, `AnalysisDllImports/Exports`, `SearchDllPath`, `IsRunningOnWine`, `WinErrorMessage`, `GetLastError` (windows.py), `CreateShortcut`, `GetLnkTargetPath`, `QueryVersion`, `ExtractExeIconData`, `OpenFileEx`, `CheckMaybeUNCFile`.
- **Screenshot / overlay**: `GdiCropImage`, `GdiGrabWindow`, `WinRT.capture_window`, `ExcludeFromCapture`, `ClearFromCapture`, `SetWindowFrameRgn`, `ClearWindowRgn`, `find_sole_opaque_window`, `IsMultiDifferentDPI`, `GetDevicePixelRatioF`.
- **Clipboard**: `ClipBoard.text/files/image` getters/setters, `ClipBoardListenerStart/Stop`.
- **Win32 messages/events**: `CreateMessageWindow`, `WindowMessageCallback_t`, `globalmessagelistener`, `dispatchcloseevent`, `WinEventHookCALLBACK_t`, `CreateEventW`/`SimpleCreateEvent`, `SimpleCreateMutex`, `SysRegisterHotKey`/`RegisterHotKey`, `CreateUrlProtocol`, `SetWindowExtendFrame`, `SetTheme`, `SetCornerNotRound`, `SetWindowInTaskbar`, `SetProp`, `SetFocus` (in windows.py).
- **Audio**: `loopbackrecorder` (WASAPI loopback), `bass_*` (bass.dll, bass_spx/aac), `SetCurrProcessMute`, `MonitorPidVolume`, `StartMonitorVolume`.
- **TTS**: `SAPI_List`, `SAPI_Speak` (`implsapi.hpp`).
- **WebView**: `WebView2`, `EdgeHtml`, `MSHTML`, `webview_*` (`NativeUtils/webview`, `webview2_*`, `edgehtml_*`, `html_*`).
- **OCR helpers**: `WinRT.OCR*`, `wcocr_*`, `glens_*` (protobuf), `FindPackages`.
- **Locale/misc**: `LCIDToLocaleNameEx`, `IsDark`, `SetTheme`, `setAeroEffect`/`setAcrylicEffect`/`clearEffect`, `MouseMoveWindow`, `GetDevicePixelRatioF`, `AdaptersService*` (DXGI adapter enumeration), `Markdown2Html`, `AES_decrypt`.

C++ Windows source files (include `<windows.h>` / Win32 APIs):
- `NativeUtils/`: `adapters.cpp`, `AreoAcrylic.cpp`, `icon.cpp`, `screenshot.cpp`, `theme.cpp`, `memory.cpp`, `devices.cpp`, `dllanalysis.cpp`, `globalmessagelistener.cpp`, `hwnd.cpp`, `lnk.cpp`, `muteprocess.cpp`, `sapi_dll.cpp`, `tools.cpp` (cross-platform), `winmisc.cpp`, `winutils.cpp`, `clipboard.hpp`, `filemapping.hpp`, `osversion.hpp`, `loopbackaudio/*`, `winrt/*`, `webview/*`, `bass/*`.
- `CVUtils/`: `localocr.cpp`, `similarity.cpp`, `ortwrapper.cpp` (has Linux ifdefs but still DML/OpenVINO/D3D12 under `_WIN32`; verify `wchar_t` path handling on Linux).
- `LunaHook/` (text hooking engine, Windows x86/x64 DLL + LunaHost): entire directory, `include/pch.h`, `winevent.hpp`, `yapi.hpp`, engine32/64 emulators, `veh_hook.cpp`, `LunaHost/GUI/QtLoader.cpp`, `processlistwindow.cpp`, etc.
- `LunaSubprocess/` (Windows helper EXEs): entire directory — `Atlas`, `dreye`, `eztrans`, `jbj7`, `kingsoft`, `lec`, `msnaturalvoice`, `mssr`, `neospeech`, `SnippingTool`, `voiceroid_aivoice`, `vad`, `dllinject`, `aspatch`, `update`, `pipehost`.
- `exec/` (PyStand launcher) and `NativeUtils/needprotobuf/*` (protobuf only? check).

---

## 6. Other Windows-specific Python modules / usages

### 6.1 `windows.py` (full Win32 wrapper)
Provides:
- Window management: `FindWindow`, `GetForegroundWindow`, `SetForegroundWindow`, `GetWindowText`, `GetClassName`, `GetWindowRect`, `MoveWindow`, `SetWindowPos`, `ShowWindow`, `DestroyWindow`, `SetFocus`, `IsZoomed`, `GetAncestor`, `GetWindowLong`, `SetWindowLong`, `MonitorFromWindow`, `RedrawWindow`, `SetProp`, `SetCursorPos`, `GetCursorPos`, `GetKeyState`, `GetAsyncKeyState`, `keybd_event`, `mouse_event`, `SendMessage`, `RegisterWindowMessage`, `MapVirtualKey`, `WindowFocus`, `MouseTrans`.
- Process/thread/IO: `CreateFile`, `CreateProcess`, `OpenProcess`, `WaitForSingleObject`, `GetWindowThreadProcessId`, `ReadFile`, `WriteFile`, `CreatePipe`, `GetBinaryType`, `WaitNamedPipe`, `ShellExecute`, `PathFileExists`, `GetLocale`, `LoadLibrary`, `GetModuleHandle`, `OpenFileMapping`, `MapViewOfFile`, `CopyFile`, `CreateEventW`, `CreateMutexW`, `GetLastError`, `IsUserAnAdmin`, `CO_INIT` (Ole32 CoInitialize/CoUninitialize), `StrCmpLogicalW`, `GetUserDefaultLCID`/`GetLocaleInfoW`.
- `ctypes.wintypes` types throughout.

### 6.2 Input / hotkeys
- `gui/setting/hotkey.py`: `NativeUtils.RegisterHotKey/UnRegisterHotKey` (Win32 RegisterHotKey with callback), `windows.keybd_event`, `windows.mouse_event`, `windows.GetCursorPos`. → Linux: X11 `XGrabKey`/XRecord, or `evdev` (needs root/input group), or Qt `QKeySequenceEdit` + global shortcut portal (Wayland).
- `myutils/keycode.py`: Windows VK code map; used to parse hotkey strings and OCR trigger keys (`parsekeystringtomodvkcode`). → Linux mapping needed (X11 keysyms / evdev / Qt).
- `myutils/gamepad.py`: XInput (`xinput1_4.dll` via `ctypes.windll`). → Linux evdev/js (`/dev/input/js*`, `/dev/input/event*`) or SDL2; currently returns None gracefully if `ctypes.windll` missing (does not crash).
- `gui/setting/hotkey.py`, `gui/showword.py`, `gui/transhist.py`, `gui/translatorUI.py`, `gui/usefulwidget.py`, `gui/rangeselect.py`, `gui/rendertext/webview.py`: key state, synthetic key/mouse events, cursor positioning.

### 6.3 Window/process tracking, foreground-game integration
- `myutils/somedatabase.py`: `GetForegroundWindow`, `GetWindowThreadProcessId`, `GetProcessFileName` to detect running game/exe for game records.
- `gui/translatorUI.py`: foreground-window follow, `SetWindowPos`/`GetWindowLong` topmost toggle, `SetForegroundWindow`, `keybd_event` (focus return), `FindWindow("Window_Magpie_...")`, `GetWindowRect`, `IsWindowViewable`, `MonitorFromWindow`.
- `gui/edittext.py`: follow external window geometry via `windows.GetWindowRect(self.followhwnd)`.
- `gui/attachprocessdialog.py`: `NativeUtils.ListProcess`, `GetProcessFileName`, `GetWindowText`, `mouseselectwindow`, `test_injectable`, `IsUserAnAdmin`, `GetProcessFirstWindow`.
- `gui/selecthook.py`, `gui/showword.py`, `gui/usefulwidget.py`: clipboard, `SetForegroundWindow`, `SetFocus`, `GetWindowRect`, `SetCursorPos`, `keybd_event`, `webview`, `NativeUtils.QueryVersion(getcurrexe())`, `IsMultiDifferentDPI`/`MouseMoveWindow` (custom window move), `IsZoomed`.
- `gui/gamemanager/*`: game launcher / save paths; depends on `localetools`, `.lnk`, registry, `startfile`.
- `myutils/magpie_builtin.py` + `defaultconfig/Magpie`: launches `Magpie.Core.exe`, IPC via `FindWindow`/`SendMessage`/`RegisterWindowMessage`, `WaitForSingleObject`, `SimpleCreateEvent`; `magpie_builtin` uses `NativeUtils.AdaptersService*` (DXGI adapters). → Windows-only; disable on Linux.
- `myutils/localetools.py`: Locale Emulator (`LEProc.exe`), `CURRENT_USER`/`LOCAL_MACHINE` registry CLSID lookup, `.lnk` target resolution, `LunaSubProcess.shellexecutehelper/createprocesshelper`. → mostly Windows-only; on Linux launch via `subprocess`/Wine.
- `myutils/hwnd.py`: window screenshot (`GdiGrabWindow`, `WinRT.capture_window`), game icon extraction (`ExtractExeIconData`), clipboard image, `.lnk` parsing.
- `myutils/config.py`: `checkintegrity`; default `Magpie` config; `findgameuidofpath` etc.
- `myutils/utils.py`: `IsDark` (registry), `OpenFileEx`, `loopbackrecorder`, `AutoKillProcess`, `GetWindowText`, `startfile` wrappers.
- `myutils/updater.py`: uses LunaSubProcess update helper / Windows executable update; check and disable on Linux.
- `myutils/wrapper.py`, `language.py`, `sometypes.py` — pure Python.

### 6.4 UI / theming / window chrome
- `gui/fluent/frameless.py`: `ctypes.windll.user32` (`GetSystemMenu`, `TrackPopupMenu`, `ScreenToClient`, `DefWindowProcW`), `DwmSetWindowAttribute`, `WM_NCCALCSIZE`/`WM_NCHITTEST`/`WM_SYSCOMMAND` native events, Win11 rounded corners / Snap Layouts. → Windows-only; Linux needs Qt frameless window or standard WM decorations (KDE/GNOME). 
- `gui/fluent/__init__.py`: `winreg` accent color; `dwmapi.DwmSetWindowAttribute`; `app.setStyle("FluentUI3")` (FluentUI3 Qt style plugin is Windows-built; must provide a Linux Qt style or fall back gracefully). Check whether plugin is shipped in runtime; not in repo (`src/files` has no style plugin).
- `gui/fluent/*` otherwise Qt widgets; `gui/fluent/messagebox.py` etc.
- `NativeUtils.SetTheme(id, dark, 3)`, `setAeroEffect`, `setAcrylicEffect`, `clearEffect`, `SetCornerNotRound`, `SetWindowInTaskbar`, `IsDark`: Windows DWM/acrylic/taskbar. → Linux: no acrylic; use Qt/compositor blur or plain translucency; taskbar skip via `Qt.WindowType.Tool`.
- `gui/usefulwidget.py` webview embedding: `NativeUtils.WebView2`, `EdgeHtml`, `MSHTML` used for rendered text / HTML/markdown display; Windows-only. → Linux: `QWebEngineView` (PyQtWebEngine) or `QTextBrowser` fallback.
- `gui/rendertext/webview.py`: wraps webview, calls `GetDevicePixelRatioF`, `windows.GetKeyState`; depends on WebView backend.

### 6.5 WebView / browser-related
- `NativeUtils.py:553-1065`: WebView2 / EdgeHtml / MSHTML APIs.
- `translator/chromeai.py`: creates a hidden message window (`CreateMessageWindow`) + `NativeUtils.WebView2(devtool)` + `RunMessageLoop`; uses `windows.SendMessage` with `WM_APP`. Windows-only.
- `gui/usefulwidget.py`, `gui/rendertext/webview.py`; maybe `htmlcode/*` rendering uses webview.

### 6.6 TTS / audio / speech
- `tts/windowstts.py`: `NativeUtils.SAPI.List/Speak`, `FindPackages("MicrosoftWindows.Voice.")`, Windows Speech Synthesizer paths (`C:\Windows\SystemApps\...`, `os.walk(r"C:\Windows\SystemApps")`), LunaSubprocess `msnaturalvoice`; Windows-only.
- `tts/tolk.py`: Tolk.dll screen reader via `ctypes.CDLL`, `SetDllDirectoryW`; Windows-only.
- `tts/voiceroid2.py`: `NativeUtils.AES_decrypt` (cross-platform? tiny-aes is in Linux build) + `LunaSubProcess.voiceroid_aivoice`; Windows-only TTS engine.
- `myutils/utils.py` `loopbackrecorder` / `bass_*`: WASAPI loopback/BASS audio capture used by audio transcription; Windows-only (Linux: PulseAudio/PipeWire monitor source, ffmpeg/sox).
- `NativeUtils.SetCurrProcessMute` / `MonitorPidVolume` / `StartMonitorVolume`: per-process audio volume/mute (WASAPI); Linux needs PulseAudio/PipeWire per-sink-input control or skip.
- `tts/*` network engines (edge-tts, gtts, chatgptts) are HTTP-based; note `tts/edgetts_drm.py` mentions Windows file time only as timestamp format — not a Windows API dependency.

### 6.7 Shell / filesystem / OS integration
- `os.startfile` used in ~30 places (`LunaTranslator.py:1497,1513,1685`, `gui/dialog_memory.py:249,642`, `gui/gamemanager/*`, `gui/selecthook.py:818`, `gui/setting/*`, `gui/showword.py`, `gui/usefulwidget.py`, `metadata/bangumi.py:87`, etc.). On Linux `os.startfile` raises `AttributeError` → global shim using `xdg-open` (or `gio open`) must replace `main.py:overridepathexists` assignment.
- `windows.ShellExecute` / `LunaSubProcess.shellexecutehelper` (`LunaTranslator.py:1501`, `LunaSubProcess.py:418`, `main.py:53`) → `xdg-open`/`subprocess`.
- `os.startfile` overridden path check `windows.PathFileExists` → `os.path.exists`.
- Paths with backslashes in `gobject.getcachedir(r"screenshot\{}\{}")`, `texthook.py:388` `C:\Windows\explorer.exe`, TTS Windows paths, `NewProcess`/`CreateProcess` etc. → normalize to `os.path.join`.
- `myutils/regedit.py` (`winreg`) used by locale tools/CLSID, `tesseract5`; `gui/fluent/__init__.py` accent color; `myutils/config.py` maybe registry? (grep only those 2 files import winreg).
- `myutils/localetools.py` `.lnk` resolution via `NativeUtils.GetLnkTargetPath`; Linux `.desktop`/symlink.
- `LunaTranslator.py:1497-1513` markdown link handling (`OPEN-`, `URL-`, `os.startfile`).

### 6.8 Single instance / inter-process / URL protocol
- `main.py:checkrunning`: `NativeUtils.SimpleCreateMutex` + `windows.GetLastError` (`ERROR_ALREADY_EXISTS`); `LunaTranslator.py:1870-1871` save-config mutex. → Linux `fcntl.flock` lock file in userconfig dir / `QtSingleApplication`-style local socket.
- `LunaTranslator.py:1815`: `NativeUtils.CreateUrlProtocol(getcurrexe())` registers `lunatranslator://` in Windows registry. → Linux `.desktop` `MimeType=x-scheme-handler/lunatranslator;` + `update-desktop-database` (optional).
- `LunaTranslator.py:1782-1794`: `NativeUtils.globalmessagelistener` (message window + WinEvent hook + hotkeys) — core of hotkey/window callbacks; needs Linux event source implementation (X11 event filter / evdev / Qt native event filter).
- `LunaTranslator.py:1832-1839`: `WinEventHook` callbacks for `EVENT_SYSTEM_FOREGROUND` / `EVENT_OBJECT_DESTROY`; → X11 `_NET_ACTIVE_WINDOW` property notifications / `XDestroyWindow` events; Wayland has no global window tracking.
- `LunaTranslator.py:1903`: `SetProp(hwnd, "Magpie.ToolWindow", ...)` for Magpie (Windows-only).
- `gui/usefulwidget.py:772` `IsZoomed`, `987` `IsMultiDifferentDPI`/`MouseMoveWindow`.
- `gui/usefulwidget.py:1241-1245` `GetWindowRect` + `SetCursorPos`.

### 6.9 Networking
- `network/client/winhttp/winhttp.py`: `ctypes.windll.Winhttp`/kernel32 — Windows-only backend (index 0).
- `network/client/libcurl/libcurl.py`: loads Windows `libcurl.dll` via `gobject.libcurl_dll`; index 1 is default in `config.json`. Uses libcurl symbols incl. `curl_ws_*` (needs libcurl ≥ 7.86); on Linux use system `libcurl.so.4` or rewrite requester with Python `http.client`/`requests`.
- `requests.py`: own `Response`/`Session` wrapper selecting backend by `globalconfig["network"]`; all HTTP engines/translators go through it → fix this once and all cloud OCR/translation/TTS/network features work.
- `network/server/*`: pure Python HTTP/WebSocket server (works).
- `myutils/proxy.py`: likely pure Python; check if uses Windows registry proxy settings (`grep` shows no windows import; verify later).
- `translator/*`: cloud translators mostly pure HTTP; local Windows engines via LunaSubprocess: `atlas.py`, `dreye.py`, `eztrans.py`, `jb7.py`, `kingsoft.py`, `lec.py`; also `chromeai.py` (WebView2); others (google, bing, deepl, baidu, tencent, huoshan, yandex, chatgpt etc.) HTTP-based. `transoptimi/*` mostly pure Python.
- `tts/tolk.py`, `windowstts.py`, `voiceroid2.py` Windows-specific; network TTS engines (edge, gtts, chatgpt, etc.) HTTP.

### 6.10 Locale / fonts / misc
- `language.py` / `windows.GetLocale()` → `GetUserDefaultLCID`/`GetLocaleInfoW` → on Linux use `locale`/`QLocale.system()`.
- `myutils/localetools.py` uses locale emulator for Japanese games.
- Default font `"Microsoft YaHei"` in `ocrtranslationoverlay.py:549`; check other defaults/fonts in config; Linux needs fallback fonts (Noto Sans CJK etc.). `main.py:prepareqtenv` sets QLocale default to C/AnyCountry (portable).
- `myutils/config.py:645` `runtime_for_win10`/`sys_win10_release_supported` checks — Linux must bypass.

---

## 7. Proposed implementation order

### Phase 0 — Import/runtime foundation (must be first, small but touches everything)
1. `gobject.py`: add `IS_LINUX = sys.platform.startswith("linux")`; safe `platformversion` parsing; `runtimedir`/`libcurl_dll` per-platform; `GetDllpath` return `.so` names on Linux (and `files/DLL64` layout).
2. `windows.py`: make it a platform facade. Keep Win32 implementation under `if sys.platform == "win32"`; provide a Linux backend module (or split `windows_win.py` / `windows_linux.py`) exposing the same names (`WindowFocus`, `MouseTrans`, `MoveWindow`, `GetWindowRect`, `GetForegroundWindow`, key state, etc.) either implemented with X11/Qt or safe no-ops. Avoid importing `ctypes.windll`/`wintypes` on Linux.
3. `NativeUtils.py`: lazy-load DLL functions / platform dispatch; keep pure-Python implementations for `distance`/`similarity` (rapidfuzz or difflib), `Markdown2Html`, etc.; implement Linux stubs/shims where needed so import succeeds.
4. `CVUtils.py`: load `CVUtils.so` (fix naming), graceful CPU-only mode (`GetDeviceInfoD3D12` → `[]`, `OcrIsProviderAvailable` → False).
5. `config.py checkintegrity()`: platform check (`IS_LINUX` skip Windows DLL/exe list; check Linux `.so` list instead); `gobject.platformversion` usage guarded.
6. `myutils/regedit.py`, `gui/fluent/__init__.py`: guard `winreg` import; Linux accent color fallback (or palette).
7. `network/client/libcurl/libcurl.py` + `requests.py`: load system `libcurl.so.4` or replace default backend with Python HTTP; verify HTTPS plus streaming works.
8. `main.py`: skip `prepareqtenv` Windows DLL loading on Linux; `os.startfile` → `xdg-open`; `checklang` Linux locale.

### Phase 1 — OCR capture + local OCR (the core feature)
1. **Screen capture backend**:
   - Decide display server target (see questions).
   - X11 path first: implement `myutils/ocrutil.py` `imageCut()` via `QScreen.grabWindow(0, ...)` / XShm, handle `curr=0`/desktop; remove overlay from capture by hiding/excluding (existing guard logic).
   - Wayland path (if required): xdg-desktop-portal ScreenCast + PipeWire frame grab; hide overlay around capture; handle geometry/DPR.
2. **OCR engine `local`**:
   - Build `NativeImpl` `CVUtils` on Linux (`configure64linux.sh` variables currently hardcode proxy env; remove/fix), fix `CVUtils` C++ for `_WIN32` guards and `std::filesystem`/`wchar_t` paths; verify ONNX Runtime CPU + OpenCV.
   - Fix `CVUtils.py` loading and `localocr.cpp` `OcrInit` signature/content on Linux.
   - Local OCR model downloader: fix `local.py` `requests`/zip; ensure model paths under `files/ocrmodel`/`cache/ocrmodel` work.
3. **OCR text source**: `ocrtext.py` remove Windows dependencies (`GetWindowRect` → Qt geometry; `GetAsyncKeyState` triggers via Linux input; `GetWindowThreadProcessId`/foreground check via X11 if available; trigger modes can degrade to "period" if global input unavailable).
4. **Verify**: screenshot → OCR → text output pipeline works on a simple test image and live screen region.

### Phase 2 — Overlay rendering/positioning on Linux
1. Replace `WindowFocus.giveup`, `MouseTrans.set`, `MoveWindow`, `DwmFlush`, `ExcludeFromCapture` with Linux backend.
2. Selection widget (`rangeselect.py`): replace `CreateSelectRangeWindow`, `SetWindowFrameRgn`, `MonitorFromWindow`, `GetKeyState` with Qt widget + `QRegion` mask; verify multi-monitor and DPR.
3. Overlay window flags/position:
   - X11: `WindowTransparentForInput`, `WindowDoesNotAcceptFocus`, `WindowStaysOnTopHint`, `WA_TranslucentBackground`, set geometry in screen coordinates; verify with a compositor (KWin/Mutter/Xfwm).
   - Wayland: evaluate `wlr-layer-shell`/gtk-layer-shell or input-region extension; if not feasible initially, document X11/XWayland requirement and auto-fallback (or use `QWindow.setMask`/transparent click-through hacks).
4. in-place overlay text drawing: already Qt portable; test DPI scaling/fonts (replace Microsoft YaHei default fallback).

### Phase 3 — Other sources & UX parity
1. Clipboard source: Qt clipboard (`copyboard.py`, output clipboard).
2. Global hotkeys & OCR triggers: X11 XGrabKey/XRecord or evdev; Wayland global shortcuts portal; `keycode.py` mapping.
3. Game/process tracking: replace `ListProcess`/process name lookup (`psutil` or `/proc`), foreground window via X11 (`_NET_ACTIVE_WINDOW`) — Wayland impossible globally; `attachprocessdialog` can list processes.
4. `os.startfile`/`ShellExecute` → `xdg-open`; fix backslash paths.
5. TTS: disable Windows-only ones; check which HTTP TTS works; skip SAPI; audio capture (`loopbackrecorder`) optional.
6. Drop/disable Magpie, Locale Emulator, LunaHook text hook, WindowsOCR/SnippingTool/weixin OCR, WebView2-dependent UI (provide QTextBrowser/QWebEngine fallback), Fluent frameless native hooks (use native/Qt title bar), DWM effects.
7. Single instance/mutex, URL scheme `.desktop`, updater.

### Phase 4 — Build/packaging/tests
1. Linux launcher script + dependency check (PyQt5/PyQt6? note: code currently prefers PyQt5 and falls back PyQt6; on Linux both available? check environment), Python deps.
2. `CMakeLists`/build script cleanup: remove hardcoded proxy in `scripts/configure64linux.sh`; build `.so`s; package.
3. Smoke tests: startup, OCR capture+local OCR, overlay in-place, translation text display, clipboard.

---

## 8. Open decisions to confirm

1. **Target display server**: X11/XWayland first (far simpler: window positioning, always-on-top, global input, screen capture; works under Wine/Proton desktops) vs Wayland-first (needs layer-shell + portal/PipeWire capture; global input/window tracking limited) vs X11 + minimal Wayland fallback.
2. **Priority OCR engine**: default `local` (ONNX Runtime + OpenCV, CVUtils — already partly Linux-portable in C++) vs `tesseract5` (simple external `tesseract` CLI) vs cloud engines first. Recommendation: local ONNX first for offline parity, Tesseract as quick fallback.
3. **Windows-only features**: confirm it is acceptable to disable/hide on Linux (LunaHook text hook, Magpie, Locale Emulator, WindowsOCR/SnippingTool/weixinOCR, WebView2 UI, SAPI/Tolk TTS, WASAPI loopback, LunaSubprocess translators) rather than emulate.
4. **Qt version**: PyQt5 (current default, `qtsymbols` tries PyQt5 then PyQt6) — confirm install target (PyQt5 + PyQt6? Python version?).

---

## 9. Linux port progress (implemented so far)

Decisions confirmed: X11/XWayland first, local ONNX OCR first, Windows-only features stay visible but disabled (not hidden).

### Done
- **Platform bootstrapping**
  - `gobject.py`: Linux detection (`is_linux`), safe `platformversion`, Linux `.so` name mapping in `GetDllpath`, Linux runtimedir/libcurl handling.
  - `windows.py` split into `windows_win.py` + `windows_linux.py` (X11 via libX11 for geometry/foreground window/cursor; no-op/safe stubs elsewhere; `PathFileExists`, `ShellExecute` via `xdg-open`, `GetLocale` via locale).
  - `NativeUtils.py` split into `NativeUtils_win.py` + Linux facade implemented in Python (clipboard via Qt, process helpers via `/proc`, capture, `AutoKillProcess` via subprocess, `distance`/`similarity` pure Python, Windows-only APIs explicit stubs).
  - `CVUtils.py`: CPU-only fallbacks (`GetDeviceInfoD3D12`/`GetOpenVINODeviceTypes` return `[]` when missing).
  - `myutils/regedit.py`, `gui/fluent/__init__.py`: `winreg` guarded; accent color falls back.
  - `gui/fluent/frameless.py`: Win32 user32/DWM code guarded; Linux falls back to Qt/no-op native hooks.
  - `myutils/proxy.py`: uses `urllib.request.getproxies` on Linux instead of `getproxies_registry`.
  - `network/client/libcurl/libcurl.py`: loads system `libcurl.so.4`.
  - `main.py`: forces `QT_QPA_PLATFORM=xcb` when `DISPLAY` is set; `locale.setlocale(LC_NUMERIC, "C")` after `QApplication` (critical: Qt's `setlocale(LC_ALL,"")` makes ONNX Runtime's locale-sensitive graph parsing produce ~zero detection output on comma-decimal locales); Windows Qt DLL preload is a no-op.
  - `myutils/config.py`: Linux `checkintegrity` checks `libNativeUtils.so`/`libCVUtils.so`/`libonnxruntime.so`.
- **Native builds**
  - Built `src/NativeImpl/build/linux` with CMake/Ninja: `libNativeUtils.so` (tools.cpp: levenshtein/similarity/mecab/Markdown2Html/AES), `libCVUtils.so` (OpenCV + ONNX Runtime 1.24.4 CPU), copied to `src/files/DLL64/`.
  - Skipped `needprotobuf` (protobuf dev headers unavailable/conflicting) on Linux — only used by `googlelens` OCR for now; Linux Python facade stubs it.
  - Added `$ORIGIN` RPATH for `libNativeUtils.so`; removed hardcoded WSL proxy from Linux build scripts.
  - Downloaded default model `PP-OCRv5_mobile` (`jazhchten.zip`) to `src/files/ocrmodel/18f4b76789900b1a41744bb829f91fa4/{det.onnx,rec.onnx,dict.txt,info.json}`.
- **OCR + capture**
  - `NativeUtils._grab_full_desktop_qimage()` / `GdiCropImage`: uses `QScreen.grabWindow` on pure X11; on Wayland (including XWayland sessions) falls back to `spectacle -b -n -f -o <temp>` with file polling (~0.7 s/frame).
  - `myutils/ocrutil.py` `imageCut()` works via the above; OCR preprocessing/resizing/box mapping tested.
  - Verified: screenshot region → local ONNX OCR returns correct text (`Hello OCR World 123`), including Chinese/English model.
- **Range selection + overlay**
  - `gui/rangeselect.py`: replaced `NativeUtils.CreateSelectRangeWindow` with Qt `_LinuxRangeSelector` (fullscreen dimmed screenshot overlay, drag rectangle, Esc/right-click cancel, returns cropped image + global QRect); `rangeadjust` click-through mask uses Qt `setMask` instead of `SetWindowFrameRgn`; `windows.MoveWindow`/`GetWindowRect` work via X11 for `rangeadjust` and `OCRTranslationOverlay`.
  - `gui/ocrtranslationoverlay.py`: capture guard flushes/hides overlays and waits 80 ms before screen capture on Linux; verified translation overlay is hidden during capture and restored after (OCR of background under overlay returns the background text, not overlay text).
  - Verified overlay window `MoveWindow` positioning/visibility at selection rectangle.
- **Windows-only features disabled (kept visible)**
  - `myutils/config.py`: on Linux force-disables `texthook`/`mssr` sources, Windows-only OCR engines (`windowsocr`, `SnippingTool`, `weixinocr`), TTS (`windowstts`, `tolk`, `voiceroid2`), translators (`atlas`, `dreye`, `eztrans`, `jb7`, `kingsoft`, `lec`, `chromeai`), forces `rendertext_using="textbrowser"`; defaults OCR source active if no other source set.
  - UI settings: switches/buttons for those engines are `setEnabled(False)` with tooltip "Not supported on Linux"; text source switches/mssr/WebView2 combo item disabled; wrappers/buttons wired to disabled state.
  - `LunaTranslator.starttextsource`: excludes Windows-only sources from runtime class mapping.

### Known remaining / next steps
- Wayland capture currently spawns `spectacle` per frame (~0.7 s); optimize with xdg-desktop-portal ScreenCast + PipeWire stream for continuous fast capture.
- X11-only window management requires `QT_QPA_PLATFORM=xcb`; pure Wayland (no XWayland) still needs layer-shell/portal work for overlay positioning/always-on-top/click-through.
- Features still stubbed/disabled on Linux: global hotkeys & OCR trigger key polling (`RegisterHotKey`/X11 XGrabKey/TODO; OCR auto mode falls back to periodic), clipboard listener (Qt clipboard only on demand), foreground-window tracking/follow-window, gamepad (XInput), Audio loopback/BASS/TTS SAPI, Magpie page (needs full page disable), Locale Emulator/game launch integration, `.lnk`, tray/theme effects, WebView2 rendering, LunaHook/text hook/LunaSubprocess translators & TTS, URL protocol registration, single-instance mutex, updater.
- Game manager/HTML pages using `NativeUtils.WebView2`/`EdgeHtml`/`MSHTML` are stubbed; render text uses Qt `QTextBrowser`.
- Linux packaging/launcher script and model provisioning in build scripts still to do.
- `python3-tinycss2` (or pip `tinycss2`) is a runtime dependency (`cishu/cishubase.py`).
