# Building LunaTranslator for Linux

## Quick build (everything)

```bash
# Debian/Ubuntu build deps
sudo apt-get install -y build-essential cmake ninja-build git libopencv-dev
# Fedora equivalent
# sudo dnf install -y gcc-c++ cmake ninja-build git opencv-devel

python3 -m pip install PyQt5 tinycss2

python3 src/scripts/build_linux.py all
```

Outputs:

- `src/build/LunaTranslator_linux_x64/` — runnable staged directory
- `src/build/LunaTranslator_linux_x64.tar.gz` — distributable archive
- `src/build/LunaTranslator_<version>_x86_64.AppImage` — self-contained AppImage
  (bundles Python 3.12 standalone, PyQt5/tinycss2, OpenCV core/imgproc bits,
  libcurl, ONNX Runtime + PP-OCRv5_mobile model)

Run the packaged app:

```bash
cd src/build/LunaTranslator_linux_x64
./lunatranslator
```

The launcher runs `python3 LunaTranslator/main.py` from the package root, and
`main.py` forces Qt onto X11/XWayland (`QT_QPA_PLATFORM=xcb`) when `DISPLAY`
is set.

## Partial commands

```bash
python3 src/scripts/build_linux.py deps     # OCR model + FluentUI3 plugin + Qt delete shim
python3 src/scripts/build_linux.py native   # CMake build: NativeUtils + CVUtils
python3 src/scripts/build_linux.py package  # stage dir + tar.gz
python3 src/scripts/build_linux.py appimage # AppImage (cached downloads under src/build/cache)
```

AppImage extra requirements: `mksquashfs` (`squashfs-tools`), network access
for the python-build-standalone runtime + PyQt5/tinycss2 wheels + appimagetool
(all cached under `src/build/cache`).

`deps` downloads:

- `PP-OCRv5_mobile` OCR model -> `src/files/ocrmodel/<md5>/{det.onnx,rec.onnx,dict.txt,info.json}`
- FluentUI3 Qt style plugin -> `src/files/DLL64/styles/FluentUI3StylePlugin.so`
- builds `src/files/DLL64/libQt5DeleteShim.so` (needed for the FluentUI3 Linux
  asset's `_ZdlPvm@@Qt_5` reference against Fedora's Qt 5.15)

`native` runs CMake/Ninja in `src/NativeImpl/build/linux` (Linux branch builds
`NativeUtils` from `tools.cpp` and `CVUtils` with system OpenCV + NuGet ONNX
Runtime 1.24.4 CPU), then copies the needed `.so` files into
`src/files/DLL64`.

## Runtime dependencies of the package

- `python3` + `PyQt5` + `tinycss2`
- distro OpenCV core/imgproc shared libraries matching the build host
  (Ubuntu 24.04: `libopencv-core406 libopencv-imgproc406`;
  Fedora: `opencv-core`/`opencv`)
- `libcurl.so.4` (system libcurl)
- X11/XWayland libraries and a compositor; on KDE Wayland capture uses
  `spectacle` as a fallback.

The package includes its own `README-Linux.md` and
`requirements-linux.txt` with the same notes.

## GitHub Actions

`.github/workflows/buildlinux.yml` builds and packages on `ubuntu-24.04` for
`workflow_dispatch`, tags `v*`, and pull requests touching `src/**`. It builds
the tar.gz + AppImage, smoke-runs the AppImage headless, and uploads
`LunaTranslator_linux_x64` (directory + `.tar.gz` + `.AppImage`) as an artifact.

Release publishing:
- Pushing a tag like `v1.2.3` creates/updates a GitHub Release with the tar.gz
  and AppImage attached.
- Manual `workflow_dispatch` supports `publish_release: true` plus a
  `tag_name` input to publish a release for that tag.
