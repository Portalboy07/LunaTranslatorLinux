# LunaTranslator

> **Visual Novel Translator — Linux port edition**

[LunaTranslator](https://github.com/HIllya51/LunaTranslator) is a visual novel
translator with text hooking, OCR, translation engines, language-learning
tools, text-to-speech, and more. This repository is a Linux port of the upstream
Windows project, focused on a working native Linux experience.

## Community & Documentation

If you encounter difficulties, check the
[User Guide](https://docs.lunatranslator.org/en) or the Linux notes below.

## Linux status

The Linux port currently provides:

- **Local ONNX OCR** — the default `PP-OCRv5_mobile` model runs natively via
  `libCVUtils.so` + ONNX Runtime CPU (no cloud OCR required). The built-in
  offline OCR engine works out of the box with the bundled model.
- **OCR region selection** — instant Qt/X11 selector (translucent dim overlay
  over the live desktop on Wayland/XWayland; full-desktop grab on pure X11).
- **OCR overlay / in-place translation** — floating always-on-top overlay at
  the selected region, hidden during capture so OCR reads the underlying game
  screen, then restored with translations.
- **X11/XWayland window management** — the app forces `QT_QPA_PLATFORM=xcb`
  when `DISPLAY` is available so window positioning, always-on-top,
  click-through range frames, and region selection work.
- **Screen capture** — X11 uses `QScreen.grabWindow`; on KDE Wayland the app
  falls back to `spectacle` for actual pixel capture after selection.
- **Clipboard source/output** via Qt clipboard on demand.
- **FluentUI3 styling** — uses the official FluentUI3 Linux style plugin plus
  a small preload shim (`libQt5DeleteShim.so`) for Qt 5.15 compatibility on
  Fedora-style systems.
- **Qt HTML viewer** — dictionary lookup, history, and other HTML panes render
  with `QTextBrowser` on Linux (WebView2/EdgeHtml are Windows-only).
- **Local MeCab binding** — `libNativeUtils.so` provides MeCab parsing when a
  dictionary directory is configured; without one, parsing falls back safely.
- **Fixed path handling** — Windows backslash paths and case-sensitive module
  paths are handled so dictionary lookup, templates, and dynamic engines load
  on Linux.

### Disabled on Linux (kept visible in the UI)

These Windows-only features remain visible in settings but are disabled/greyed
out on Linux:

- Text hooking (`HOOK` / LunaHook injection, `LunaSubprocess` helpers)
- Live Captions / Windows Speech Recognition
- `WindowsOCR`, `SnippingTool`, and WeChat/QQ (`weixinocr`) OCR engines
- WebView2 / EdgeHtml / MSHTML rendering
- Windows TTS engines (SAPI, Tolk, VOICEROID/AIVOICE helpers)
- Windows-only translators (`atlas`, `dreye`, `eztrans`, `jb7`, `kingsoft`,
  `lec`, `chromeai`)
- Magpie window scaling and Locale Emulator game launching

### Linux limitations / known gaps

- **Wayland capture latency**: on KDE Wayland actual OCR pixel capture uses
  `spectacle` per frame (~0.7–1 s); replacing this with an
  xdg-desktop-portal ScreenCast + PipeWire stream is planned.
- **Global hotkeys / trigger keys**: X11 key grabbing and global hotkey
  registration are not wired yet; OCR auto mode works in periodic mode.
- **Pure Wayland (no XWayland)**: overlay positioning/always-on-top/click-
  through still depend on X11/XWayland window management.
- **Gamepad**, **Windows-style window following**, **audio loopback**, and
  **Magpie/Locale Emulator** features are not available on Linux.

See [`WINDOWS_APIS.md`](../WINDOWS_APIS.md) for the full Windows API/dependency
inventory and porting status.

## Building and running on Linux

Build prerequisites:

```bash
# Debian/Ubuntu
sudo apt-get install -y build-essential cmake ninja-build git libopencv-dev
# Fedora
sudo dnf install -y gcc-c++ cmake ninja-build git opencv-devel

python3 -m pip install PyQt5 tinycss2
```

Build native libraries, fetch the OCR model/style plugin, and package:

```bash
python3 src/scripts/build_linux.py all
```

This produces:

- `src/build/LunaTranslator_linux_x64/` — runnable staged directory
- `src/build/LunaTranslator_linux_x64.tar.gz` — distributable archive
- `src/build/LunaTranslator_<version>_x86_64.AppImage` — self-contained AppImage
  (bundles Python 3.12, PyQt5/tinycss2, OpenCV bits, libcurl, ONNX Runtime and
  the PP-OCRv5_mobile model)

Run the packaged app:

```bash
cd src/build/LunaTranslator_linux_x64
./lunatranslator
```

Or run directly from the source tree (from the `src/` directory):

```bash
python3 LunaTranslator/main.py
```

Runtime requirements for the packaged files: Python 3 with PyQt5 and
`tinycss2`, the matching distro OpenCV core/imgproc shared libraries, system
`libcurl.so.4`, and X11/XWayland libraries. See
[`BUILD_LINUX.md`](../BUILD_LINUX.md) for detailed build notes, packaging
layout, and CI information.

### Continuous integration

`.github/workflows/buildlinux.yml` builds and packages on `ubuntu-24.04` for
manual dispatch, tags `v*`, and pull requests touching `src/**`. It builds the
tar.gz + AppImage, smoke-runs the AppImage headless, and uploads
`LunaTranslator_linux_x64` as an artifact. Pushing a `v*` tag (or manually
dispatching with `publish_release` + `tag_name`) publishes a GitHub Release
with the tar.gz and AppImage attached.

## Features (upstream / Windows)

- **HOOK** — extracts game text from most popular and niche visual novels.
- **Embedded translation** — injects translations into supported games.
- **HOOK emulators** — text extraction for NS/PSP/PSV/PS2 emulator games.
- **OCR** — bundled high-precision offline OCR plus many online/offline OCR
  engines.
- **Rich translation APIs** — LLM translation, offline translation, and almost
  all online engines.
- **Language learning** — Japanese word segmentation, kana annotation,
  AnkiConnect, Yomitan support.
- **Text-to-speech** — many online and offline TTS engines.
- **Speech recognition** — Windows Speech Recognition on Windows 10/11.

## License

LunaTranslator uses the [GPLv3](../LICENSE) license.

## Sponsors (original project, not fork)

Software maintenance is not easy. If you find this software helpful, feel free
to support the original project's author via [Patreon](https://patreon.com/HIllya51).

<a href="https://patreon.com/HIllya51" target='_blank'><img width="200" src="../docs/become_a_patron_4x1_black_logo_white_text_on_coral.svg"></a>

| <img src="https://signpath.org/assets/favicon.png" width="25" height="25" align="center"> | Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/). |
| :--- | :--- |
