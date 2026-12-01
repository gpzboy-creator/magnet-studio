"""Give freed image memory back to the operating system.

glibc (Linux – also the Codespaces live view) keeps freed buffers in its pools: after a print job of 300
camera photos the process stayed ~250 MB above where it was, although nothing was still in use (measured:
with the pools disabled it went back to the thumbnails' level; tools/stress_test.py). malloc_trim hands
those pages back. Windows and macOS return big blocks by themselves – there this is a no-op.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import logging
import sys

log = logging.getLogger(__name__)

_trim = None
if sys.platform.startswith("linux"):
    try:
        _libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
        _trim = getattr(_libc, "malloc_trim", None)       # glibc only (not musl)
        if _trim is not None:
            _trim.argtypes = [ctypes.c_size_t]
            _trim.restype = ctypes.c_int
    except OSError:
        _trim = None


def release_free_memory() -> None:
    """Call after big work (a print job, a batch of thumbnails). Cheap, thread-safe, never raises."""
    if _trim is None:
        return
    try:
        _trim(0)
    except Exception:  # noqa: BLE001 – memory housekeeping must never break the app
        log.debug("malloc_trim failed", exc_info=True)
