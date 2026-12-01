"""Hebrew shaping engine: on Windows / macOS the bundled FriBiDi must turn on Pillow's raqm
(without it nikud is misplaced – see magnetstudio/_native.py)."""
import sys


def test_raqm_available():
    from magnetstudio import _native
    from magnetstudio.core.fonts import HAS_RAQM
    if sys.platform in ("win32", "darwin"):
        assert HAS_RAQM, f"raqm off – {_native.STATUS}"
        assert _native.STATUS.startswith("bundled FriBiDi loaded"), _native.STATUS
    else:
        assert _native.STATUS == "system FriBiDi (Linux)"
