"""MagnetStudio – desktop app for framing and printing event photo magnets."""
__version__ = "1.0.0b1"

# Hebrew nikud on Windows/macOS: load the bundled FriBiDi before anything imports Pillow's text engine
from magnetstudio._native import enable_raqm as _enable_raqm  # noqa: E402

_enable_raqm()
