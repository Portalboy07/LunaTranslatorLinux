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
    all      Run deps + native + package (default).

Requirements (Debian/Ubuntu):
    sudo apt-get install -y build-essential cmake ninja-build git libopencv-dev
    python3 -m pip install PyQt5 tinycss2

Requirements (Fedora):
    sudo dnf install -y gcc-c++ cmake ninja-build git opencv-devel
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & package LunaTranslator for Linux")
    parser.add_argument("command", nargs="?", default="all",
                        choices=["all", "deps", "native", "package"])
    args = parser.parse_args()
    log(f"platform: {platform.platform()}  python: {sys.version.split()[0]}")
    if args.command in ("all", "deps"):
        cmd_deps()
    if args.command in ("all", "native"):
        cmd_native()
    if args.command in ("all", "package"):
        cmd_package()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
