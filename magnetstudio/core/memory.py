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
_mallopt = None
if sys.platform.startswith("linux"):
    try:
        _libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
        _trim = getattr(_libc, "malloc_trim", None)       # glibc only (not musl)
        if _trim is not None:
            _trim.argtypes = [ctypes.c_size_t]
            _trim.restype = ctypes.c_int
        _mallopt = getattr(_libc, "mallopt", None)
        if _mallopt is not None:
            _mallopt.argtypes = [ctypes.c_int, ctypes.c_int]
            _mallopt.restype = ctypes.c_int
    except OSError:
        _trim = _mallopt = None

_M_TRIM_THRESHOLD, _M_MMAP_THRESHOLD = -1, -3


def tune_allocator() -> bool:
    """Once at startup (Linux / glibc): image buffers of 1 MB and more get their own memory mapping, given
    back to the system the moment they are freed – as Windows does by itself. glibc otherwise raises that
    limit to 32 MB after the first big image, keeping every later page / photo buffer in pools that only
    malloc_trim returns: in a soak test RSS kept the peak of the last print job (+100-250 MB).
    → True when applied."""
    if _mallopt is None:
        return False
    try:
        return bool(_mallopt(_M_MMAP_THRESHOLD, 1 << 20)) and bool(_mallopt(_M_TRIM_THRESHOLD, 4 << 20))
    except Exception:  # noqa: BLE001
        return False


def release_free_memory() -> None:
    """Call after big work (a print job, a batch of thumbnails). Cheap, thread-safe, never raises."""
    if _trim is None:
        return
    try:
        _trim(0)
    except Exception:  # noqa: BLE001 – memory housekeeping must never break the app
        log.debug("malloc_trim failed", exc_info=True)
