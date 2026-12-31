#!/usr/bin/env python3
"""Build and package LunaTranslator for Linux (x64).

Usage:
    python3 src/scripts/build_linux.py [all|deps|native|package]

Commands:
    deps     Download the default OCR model and the FluentUI3 Qt style plugin,
             and build the small Qt5 delete-symbol shim used on Fedora.
    native   Build NativeUtils + CVUtils with CMake/Ninja and install the .so
             files into src/files/DLL64.
    package  Stage a runnable Linux directory and create a .tar.gz in src/build.
    appimage Build a self-contained AppImage (bundles Python/PyQt5/OpenCV bits).
    all      Run deps + native + package + appimage (default).

Extra tools for appimage: mksquashfs (squashfs-tools), network access for the
python-build-standalone runtime, PyQt5/tinycss2 wheels, and appimagetool.

Requirements (Debian/Ubuntu):
    sudo apt-get install -y build-essential cmake ninja-build git libopencv-dev squashfs-tools
    python3 -m pip install PyQt5 tinycss2

Requirements (Fedora):
    sudo dnf install -y gcc-c++ cmake ninja-build git opencv-devel squashfs-tools
    python3 -m pip install PyQt5 tinycss2
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SRC_DIR.parent
FILES_DIR = SRC_DIR / "files"
DLL_DIR = FILES_DIR / "DLL64"
OCR_DIR = FILES_DIR / "ocrmodel"
NATIVE_DIR = SRC_DIR / "NativeImpl"
NATIVE_BUILD = NATIVE_DIR / "build" / "linux"
NATIVE_OUT = NATIVE_DIR / "builds" / "Release_x64"
DIST_DIR = SRC_DIR / "build"
PACKAGE_NAME = "LunaTranslator_linux_x64"
STAGE_DIR = DIST_DIR / PACKAGE_NAME

OCR_MODEL_URL = "https://lunatranslator.org/r2/luna/ocr_models_v6/jazhchten.zip"
OCR_MODEL_NAME = "PP-OCRv5_mobile"
FLUENT_RELEASE_URL = (
    "https://github.com/HIllya51/FluentUIStyle/releases/download/common/"
    "FluentUI3-SDK-common-Linux-Qt5.15.2-x64.tar.gz"
)
FLUENT_PLUGIN_MEMBER = "plugins/styles/FluentUI3StylePlugin.so"

SHIM_SOURCE = r"""
#include <stdlib.h>
void shim_del(void *p, unsigned long sz) { (void)sz; free(p); }
__asm__(".symver shim_del, _ZdlPvm@@Qt_5");
"""
SHIM_MAP = "Qt_5 { global: _ZdlPvm; local: *; };\n"


def log(msg: str) -> None:
    print(f"[build_linux] {msg}", flush=True)


def run(cmd: list[str] | str, cwd: Path | None = None, **kwargs) -> None:
    log("+ " + (cmd if isinstance(cmd, str) else " ".join(map(str, cmd))))
    subprocess.run(cmd, cwd=cwd, check=True, **kwargs)


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"downloading {url} -> {dest}")
    # lunatranslator.org rejects urllib's default Python-urllib UA with 403
    req = urllib.request.Request(
        url, headers={"User-Agent": "curl/8.0", "Accept": "*/*"}
    )
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    if dest.stat().st_size == 0:
        raise RuntimeError(f"downloaded empty file: {url}")


def find_ocr_model() -> Path | None:
    if not OCR_DIR.is_dir():
        return None
    for p in sorted(OCR_DIR.iterdir()):
        info = p / "info.json"
        if p.is_dir() and info.is_file():
            try:
                if OCR_MODEL_NAME in info.read_text(encoding="utf8"):
                    return p
            except OSError:
                pass
    return None


def ensure_ocr_model() -> None:
    found = find_ocr_model()
    if found is not None:
        log(f"OCR model {OCR_MODEL_NAME} already present: {found}")
        return
    model_dir = OCR_DIR / hashlib.md5(OCR_MODEL_URL.encode()).hexdigest()
    model_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="luna-ocrmodel-") as td:
        zpath = Path(td) / "model.zip"
        download(OCR_MODEL_URL, zpath)
        with zipfile.ZipFile(zpath) as zf:
            for name in zf.namelist():
                # protect against path traversal; model zips are flat files
                base = os.path.basename(name)
                if not base:
                    continue
                with zf.open(name) as src, open(model_dir / base, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    if find_ocr_model() is None:
        raise RuntimeError("OCR model download/extract did not produce info.json")
    log(f"OCR model installed: {model_dir}")


def ensure_fluent_plugin() -> None:
    plugin = DLL_DIR / "styles" / "FluentUI3StylePlugin.so"
    plugin.parent.mkdir(parents=True, exist_ok=True)
    if not plugin.is_file():
        with tempfile.TemporaryDirectory(prefix="luna-fluent-") as td:
            tpath = Path(td) / "fluent.tar.gz"
            download(FLUENT_RELEASE_URL, tpath)
            with tarfile.open(tpath, "r:gz") as tf:
                try:
                    member = tf.getmember(FLUENT_PLUGIN_MEMBER)
                except KeyError:
                    member = tf.getmember("./" + FLUENT_PLUGIN_MEMBER)
                with tf.extractfile(member) as src, open(plugin, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        log(f"FluentUI3 style plugin installed: {plugin}")
    else:
        log(f"FluentUI3 style plugin already present: {plugin}")


def ensure_qt_delete_shim() -> None:
    """The FLuentUI3 Linux asset references _ZdlPvm@@Qt_5 (Ubuntu Qt);
    Fedora's Qt 5.15 does not export that versioned symbol, so preload a tiny
    shim that forwards sized delete to free()."""
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        raise RuntimeError("C compiler (gcc/cc) is required")
    shim = DLL_DIR / "libQt5DeleteShim.so"
    build = NATIVE_BUILD / "shim"
    build.mkdir(parents=True, exist_ok=True)
    cfile = build / "qt5_delete_shim.c"
    mapfile = build / "qt5_delete_shim.map"
    cfile.write_text(SHIM_SOURCE, encoding="utf8")
    mapfile.write_text(SHIM_MAP, encoding="utf8")
    run([cc, "-shared", "-fPIC", str(cfile),
         f"-Wl,--version-script={mapfile}", "-o", str(shim)])
    log(f"Qt5 delete shim built: {shim}")


def cmd_deps() -> None:
    ensure_ocr_model()
    ensure_fluent_plugin()
    ensure_qt_delete_shim()


def cmd_native() -> None:
    for tool in ("cmake",):
        if not shutil.which(tool):
            raise RuntimeError(f"missing build tool: {tool}")
    generator = "Ninja" if shutil.which("ninja") else "Unix Makefiles"
    if not (NATIVE_BUILD / "CMakeCache.txt").is_file():
        run(["cmake", "CMakeLists.txt", "-B", "build/linux",
             "-G", generator, "-DCMAKE_BUILD_TYPE=Release"], cwd=NATIVE_DIR)
    else:
        # pick up any CMakeLists/CMake option changes
        run(["cmake", "CMakeLists.txt", "-B", "build/linux",
             "-DCMAKE_BUILD_TYPE=Release"], cwd=NATIVE_DIR)
    jobs = str(os.cpu_count() or 2)
    run(["cmake", "--build", "build/linux", "-j", jobs], cwd=NATIVE_DIR)
    DLL_DIR.mkdir(parents=True, exist_ok=True)
    copied = []
    wanted = ("libNativeUtils.so", "libCVUtils.so", "libonnxruntime.so", "libonnxruntime.so.1")
    for so in [NATIVE_OUT / n for n in wanted]:
        if not so.exists() and not so.is_symlink():
            continue
        dst = DLL_DIR / so.name
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        if so.is_symlink():
            os.symlink(os.readlink(so), dst)
        else:
            shutil.copy2(so, dst)
        copied.append(so.name)
    log(f"installed native libraries into {DLL_DIR}: {', '.join(copied)}")
    for required in ("libNativeUtils.so", "libCVUtils.so", "libonnxruntime.so"):
        if not (DLL_DIR / required).exists():
            raise RuntimeError(f"native build did not produce {required}")


def _copytree_clean(src: Path, dst: Path, ignore=None) -> None:
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=ignore)


def _ignore_pycache(dirpath, names):
    return [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo"))]


def write_launcher(stage: Path) -> None:
    launcher = stage / "lunatranslator"
    launcher.write_text(
        "#!/usr/bin/env bash\n"
        "set -e\n"
        'DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"\n'
        'cd "$DIR"\n'
        'exec python3 LunaTranslator/main.py "$@"\n',
        encoding="utf8",
    )
    launcher.chmod(0o755)


def write_linux_readme(stage: Path) -> None:
    (stage / "README-Linux.md").write_text(
        """# LunaTranslator Linux package

Run:
    ./lunatranslator

This launcher uses `python3` (3.9+ recommended) and forces Qt onto
X11/XWayland (`QT_QPA_PLATFORM=xcb`) when `DISPLAY` is available.

Python dependencies:
    python3 -m pip install PyQt5 tinycss2

System runtime libraries:
- OpenCV core/imgproc (needed by `files/DLL64/libCVUtils.so`, built against
  the distro's OpenCV):
    Fedora:      sudo dnf install opencv-core opencv
    Ubuntu 24.04: sudo apt install libopencv-core406 libopencv-imgproc406
- libcurl 4 (`libcurl.so.4`) for HTTP/WebSocket requests.
- X11/XWayland libraries and a working compositor (KWin/Mutter/Xfwm, etc.).

Notes:
- OCR uses the bundled local PP-OCRv5_mobile ONNX model in
  `files/ocrmodel/`.
- On Wayland sessions (including KDE Wayland with XWayland), screen capture
  falls back to the `spectacle` CLI (KDE) if available.
- Windows-only features (HOOK text source, Live Captions, WindowsOCR /
  SnippingTool / Weixin OCR, SAPI/Tolk TTS, WebView2, Magpie, Locale Emulator,
  LunaSubprocess engines) are shown in the UI but disabled on Linux.
""",
        encoding="utf8",
    )
    (stage / "requirements-linux.txt").write_text(
        "PyQt5>=5.15\ntinycss2>=1.2\n", encoding="utf8"
    )


def cmd_package() -> None:
    if STAGE_DIR.exists():
        # only ever touches our own build artifact directory
        shutil.rmtree(STAGE_DIR)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)

    _copytree_clean(
        SRC_DIR / "LunaTranslator",
        STAGE_DIR / "LunaTranslator",
        ignore=lambda d, names: _ignore_pycache(d, names)
        + (["userconfig"] if Path(d) == SRC_DIR / "LunaTranslator" else []),
    )
    for sub in ("lang", "static"):
        src = FILES_DIR / sub
        if src.is_dir():
            _copytree_clean(src, STAGE_DIR / "files" / sub)
    model = find_ocr_model()
    if model is not None:
        _copytree_clean(model, STAGE_DIR / "files" / "ocrmodel" / model.name)
    else:
        log("WARNING: no default OCR model found; run `build_linux.py deps`")

    # only ship what Linux needs from files/DLL64
    out_dll = STAGE_DIR / "files" / "DLL64"
    out_dll.mkdir(parents=True, exist_ok=True)
    for name in ("libNativeUtils.so", "libCVUtils.so", "libonnxruntime.so",
                 "libonnxruntime.so.1", "libQt5DeleteShim.so"):
        src = DLL_DIR / name
        if not src.exists() and not src.is_symlink():
            raise RuntimeError(f"missing build artifact: {src}")
        dst = out_dll / name
        if src.is_symlink():
            os.symlink(os.readlink(src), dst)
        else:
            shutil.copy2(src, dst)
    style_src = DLL_DIR / "styles" / "FluentUI3StylePlugin.so"
    if not style_src.is_file():
        raise RuntimeError(f"missing style plugin: {style_src}")
    (out_dll / "styles").mkdir(parents=True, exist_ok=True)
    shutil.copy2(style_src, out_dll / "styles" / "FluentUI3StylePlugin.so")

    for extra in ("LICENSE",):
        src = REPO_ROOT / extra
        if src.is_file():
            shutil.copy2(src, STAGE_DIR / extra)
    write_launcher(STAGE_DIR)
    write_linux_readme(STAGE_DIR)

    tar_path = DIST_DIR / f"{PACKAGE_NAME}.tar.gz"
    log(f"creating {tar_path}")
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(STAGE_DIR, arcname=PACKAGE_NAME)
    log(f"package directory: {STAGE_DIR}")
    log(f"package archive:   {tar_path} ({tar_path.stat().st_size / 1024 / 1024:.1f} MiB)")


PYTHON_STANDALONE_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/"
    "20261215/cpython-3.12.16+20261215-x86_64-unknown-linux-gnu-install_only.tar.gz"
)
APPIMAGETOOL_URL = (
    "https://github.com/AppImage/appimagetool/releases/download/"
    "continuous/appimagetool-x86_64.AppImage"
)
CACHE_DIR = DIST_DIR / "cache"
SVG_ICON = """<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#7b61ff"/><stop offset="1" stop-color="#e91e8c"/>
  </linearGradient></defs>
  <rect x="16" y="16" width="224" height="224" rx="56" fill="url(#g)"/>
  <circle cx="128" cy="128" r="72" fill="none" stroke="#fff" stroke-width="12"/>
  <path d="M92 88v84h72" fill="none" stroke="#fff" stroke-width="14"
        stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""
DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=LunaTranslator
Comment=Visual Novel Translator (Linux port)
Exec=lunatranslator
Icon=lunatranslator
Categories=Utility;Translation;
Terminal=false
StartupWMClass=LunaTranslator
"""


def app_version() -> str:
    try:
        return (SRC_DIR / "version.txt").read_text(encoding="utf8").strip()
    except OSError:
        return "0.0.0"


def _clean_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _cache_download(url: str, name: str) -> Path:
    dest = CACHE_DIR / name
    if not dest.is_file() or dest.stat().st_size == 0:
        download(url, dest)
    return dest


def _write_desktop_assets(root: Path, bin_name: str = "lunatranslator") -> None:
    (root / "usr" / "share" / "applications").mkdir(parents=True, exist_ok=True)
    icon_dir = root / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"
    icon_dir.mkdir(parents=True, exist_ok=True)
    (root / f"{bin_name}.desktop").write_text(
        DESKTOP_ENTRY.replace("Exec=lunatranslator", f"Exec={bin_name}"),
        encoding="utf8",
    )
    (root / "usr" / "share" / "applications" / f"{bin_name}.desktop").write_text(
        DESKTOP_ENTRY.replace("Exec=lunatranslator", f"Exec={bin_name}"),
        encoding="utf8",
    )
    (root / f"{bin_name}.svg").write_text(SVG_ICON, encoding="utf8")
    (icon_dir / f"{bin_name}.svg").write_text(SVG_ICON, encoding="utf8")
    png_src = SRC_DIR / "files" / "static" / "lunatranslator.png"
    if png_src.is_file():
        png_dir = root / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
        png_dir.mkdir(parents=True, exist_ok=True)
        for dest in (root / f"{bin_name}.png", root / ".DirIcon",
                     png_dir / f"{bin_name}.png"):
            shutil.copy2(png_src, dest)


def _ldd_deps(path: Path) -> list[Path]:
    try:
        out = subprocess.run(["ldd", str(path)], capture_output=True, text=True,
                             check=True).stdout
    except Exception:
        return []
    result = []
    for line in out.splitlines():
        if "=>" not in line:
            continue
        rhs = line.split("=>", 1)[1].strip()
        if not rhs or rhs.startswith("not found"):
            continue
        p = rhs.split("(", 1)[0].strip()
        if p and os.path.exists(p):
            result.append(Path(p))
    return result


def _copy_lib(lib: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    real = Path(os.path.realpath(lib))
    dest = dest_dir / lib.name
    if not dest.exists():
        shutil.copy2(real, dest)
    # also provide the resolved basename if different (DT_SONAME)
    real_dest = dest_dir / real.name
    if not real_dest.exists():
        shutil.copy2(real, real_dest)


def cmd_appimage() -> None:
    if not STAGE_DIR.is_dir():
        raise RuntimeError("package stage missing; run `build_linux.py package` first")
    version = app_version()
    appdir = DIST_DIR / "AppDir"
    _clean_dir(appdir)
    # 1. relocatable Python runtime
    py_tar = _cache_download(PYTHON_STANDALONE_URL, "python-build-standalone.tar.gz")
    py_extract = DIST_DIR / "appimage_python_extract"
    _clean_dir(py_extract)
    log(f"extracting {py_tar.name}")
    with tarfile.open(py_tar, "r:gz") as tf:
        try:
            tf.extractall(py_extract, filter="data")
        except TypeError:
            tf.extractall(py_extract)
    tops = [p for p in py_extract.iterdir() if p.is_dir()]
    py_root = tops[0] if len(tops) == 1 else py_extract
    if not (py_root / "bin" / "python3").exists() and not (py_root / "bin" / "python3.12").exists():
        raise RuntimeError("unexpected python-build-standalone layout")
    _copytree_clean(py_root, appdir / "usr")
    # 2. Python packages (PyQt5 + tinycss2) inside the bundle
    site = appdir / "usr" / "lib" / "python3.12" / "site-packages"
    if not site.is_dir():
        # fall back to discovery under usr/lib
        cands = list((appdir / "usr" / "lib").glob("python3.*/site-packages"))
        if cands:
            site = cands[0]
    site.mkdir(parents=True, exist_ok=True)
    pybin = appdir / "usr" / "bin" / "python3"
    if not pybin.exists():
        pybin = appdir / "usr" / "bin" / "python3.12"
    env = os.environ.copy()
    env["PYTHONHOME"] = str(appdir / "usr")
    env["PYTHONNOUSERSITE"] = "1"
    run([str(pybin), "-m", "ensurepip", "--default-pip"], env=env)
    # Pin PyQt5 5.15.11 + bundled Qt 5.15.2: PyQt5 5.15.13 / Qt 5.15.19
    # segfaults in QXcbIntegration::wmClass() with python-build-standalone
    # on xcb; 5.15.11/5.15.2 also matches the FluentUI3 plugin build.
    run([str(pybin), "-m", "pip", "install", "--no-cache-dir",
         "--disable-pip-version-check", "--target", str(site),
         "PyQt5==5.15.11", "PyQt5-Qt5==5.15.2", "tinycss2"], env=env)
    # 3. app payload
    app_root = appdir / "usr" / "share" / "lunatranslator"
    _copytree_clean(STAGE_DIR, app_root)
    # 4. bundle shared libs that may not match the host distro
    lib_dest = appdir / "usr" / "lib"
    lib_dest.mkdir(parents=True, exist_ok=True)
    for path in (DLL_DIR / "libCVUtils.so", DLL_DIR / "libNativeUtils.so"):
        for dep in _ldd_deps(path):
            n = dep.name
            # Keep OpenCV and its TBB dependency; do NOT bundle flexiblas /
            # libgfortran / libquadmath (FlexiBLAS requires matching backend
            # modules under its own config path and aborts if copied alone).
            if n.startswith(("libopencv_", "libtbb")):
                _copy_lib(dep, lib_dest)
    for cand in (Path("/lib64/libcurl.so.4"), Path("/usr/lib64/libcurl.so.4"),
                 Path("/lib/x86_64-linux-gnu/libcurl.so.4"),
                 Path("/usr/lib/x86_64-linux-gnu/libcurl.so.4")):
        if cand.exists():
            _copy_lib(cand, lib_dest)
            break
    # 5. desktop / icon / AppRun
    _write_desktop_assets(appdir)
    qt_plugins = site / "PyQt5" / "Qt5" / "plugins"
    qt_lib = site / "PyQt5" / "Qt5" / "lib"
    apprun = appdir / "AppRun"
    apprun.write_text(
        "#!/bin/sh\n"
        'HERE="$(dirname "$(readlink -f "$0")")"\n'
        'export APPDIR="${APPDIR:-$HERE}"\n'
        'export PYTHONHOME="$APPDIR/usr"\n'
        'export PYTHONPATH="$APPDIR/usr/lib/python3.12/site-packages:$APPDIR/usr/lib/python3.12"\n'
        'export PATH="$APPDIR/usr/bin:$PATH"\n'
        'export LD_LIBRARY_PATH="$APPDIR/usr/lib:$APPDIR/usr/share/lunatranslator/files/DLL64:'
        '$APPDIR/usr/lib/python3.12/site-packages/PyQt5/Qt5/lib:'
        '${LD_LIBRARY_PATH:-}"\n'
        'export QT_PLUGIN_PATH="$APPDIR/usr/lib/python3.12/site-packages/PyQt5/Qt5/plugins"\n'
        "export PYTHONNOUSERSITE=1\n"
        # The AppImage mount is read-only, while LunaTranslator writes
        # userconfig/ and cache/ relative to its working directory. Run from
        # a writable per-user data dir with symlinks to the bundled app/files.
        'DATA="${XDG_DATA_HOME:-$HOME/.local/share}/LunaTranslator"\n'
        'mkdir -p "$DATA" || exit 1\n'
        'ln -sfnT "$APPDIR/usr/share/lunatranslator/LunaTranslator" "$DATA/LunaTranslator"\n'
        'ln -sfnT "$APPDIR/usr/share/lunatranslator/files" "$DATA/files"\n'
        'cd "$DATA" || exit 1\n'
        'exec "$APPDIR/usr/bin/python3" "$DATA/LunaTranslator/main.py" "$@"\n',
        encoding="utf8",
    )
    apprun.chmod(0o755)
    # 6. appimagetool
    tool = _cache_download(APPIMAGETOOL_URL, "appimagetool-x86_64.AppImage")
    tool.chmod(0o755)
    out = DIST_DIR / f"LunaTranslator_{version}_x86_64.AppImage"
    if out.exists():
        out.unlink()
    env2 = os.environ.copy()
    env2["ARCH"] = "x86_64"
    env2["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    run([str(tool), "--no-appstream", str(appdir), str(out)], env=env2)
    log(f"AppImage: {out} ({out.stat().st_size / 1024 / 1024:.1f} MiB)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & package LunaTranslator for Linux")
    parser.add_argument("command", nargs="?", default="all",
                        choices=["all", "deps", "native", "package", "appimage"])
    args = parser.parse_args()
    log(f"platform: {platform.platform()}  python: {sys.version.split()[0]}")
    if args.command in ("all", "deps"):
        cmd_deps()
    if args.command in ("all", "native"):
        cmd_native()
    if args.command in ("all", "package"):
        cmd_package()
    if args.command in ("all", "appimage"):
        cmd_appimage()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
