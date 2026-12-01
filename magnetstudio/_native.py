"""Hebrew text shaping on Windows / macOS: load the bundled FriBiDi before Pillow.

Pillow's wheels include libraqm (correct placement of nikud, mixed Hebrew/English), but it only turns on
when libfribidi can be loaded at runtime. Linux has it from the system; Windows and macOS usually don't –
then Pillow falls back to its basic layout and nikud dots land in the wrong place (CI: 0.2–1% of the ink
off). magnetstudio/assets/libs/ carries FriBiDi (LGPL-2.1, built by .github/workflows/fribidi.yml):
loading it here first makes Pillow's own lookup ("fribidi-0" on Windows, "libfribidi.dylib" on macOS)
find the already-loaded library.

Must run before anything imports PIL.ImageFont – magnetstudio/__init__.py calls enable_raqm(). Pure
stdlib, never raises (no logging configured yet – the outcome is kept in STATUS for the startup log).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

STATUS = "not attempted"
_HANDLE = None          # keep the library loaded for the life of the process


def _libs_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) / "magnetstudio" if getattr(sys, "frozen", False) and base else Path(__file__).parent
    return root / "assets" / "libs"


def enable_raqm() -> str:
    global STATUS, _HANDLE
    if _HANDLE is not None or os.environ.get("MAGNETSTUDIO_NO_FRIBIDI") == "1":
        return STATUS
    try:
        import ctypes
        libs = _libs_dir()
        if sys.platform == "win32":
            lib = libs / "windows-x64" / "fribidi-0.dll"
            if not lib.is_file():
                STATUS = f"no bundled FriBiDi ({lib})"
                return STATUS
            os.environ["PATH"] = str(lib.parent) + os.pathsep + os.environ.get("PATH", "")
            os.add_dll_directory(str(lib.parent))
            _HANDLE = ctypes.WinDLL(str(lib))
        elif sys.platform == "darwin":
            import platform
            lib = libs / "macos-arm64" / "libfribidi.dylib"
            if platform.machine() != "arm64" or not lib.is_file():
                STATUS = f"no bundled FriBiDi for {platform.machine()}"
                return STATUS
            _HANDLE = ctypes.CDLL(str(lib), mode=ctypes.RTLD_GLOBAL)
        else:
            STATUS = "system FriBiDi (Linux)"
            return STATUS
        STATUS = f"bundled FriBiDi loaded: {lib.name}"
    except Exception as e:  # noqa: BLE001 – text still renders (basic layout); never block startup
        STATUS = f"FriBiDi load failed: {e!r}"
    return STATUS
