# PyInstaller spec – build with:  python packaging/build.py   (or: pyinstaller packaging/magnetstudio.spec)
# Produces dist/MagnetStudio/ (a folder app; on macOS also dist/MagnetStudio.app).
# Bundled assets (fonts, sample templates, icons) go to <bundle>/magnetstudio/assets, which is
# where magnetstudio/paths.py:resource_dir() looks when sys.frozen is set.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
APP = "MagnetStudio"

hidden = (
    collect_submodules("keyring.backends")      # keychain backends are loaded by entry point
    + collect_submodules("magnetstudio")
    + ["platformdirs", "bidi", "bidi.algorithm", "cv2"]
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "magnetstudio" / "assets"), "magnetstudio/assets")],
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "pypdf"],        # numpy stays: OpenCV (face detection) needs it
    noarchive=False,
)
# OpenCV's video plugin (FFmpeg, ~25 MB on Windows) – the app only reads photos
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in b[0]]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=APP,
    console=False,                              # GUI app: no terminal window on Windows
    icon=str(ROOT / "packaging" / "icons" / ("MagnetStudio.icns" if sys.platform == "darwin" else "MagnetStudio.ico")),
    version=str(ROOT / "packaging" / "_version_info.txt") if sys.platform == "win32" else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP)

if sys.platform == "darwin":
    from magnetstudio import __version__
    app = BUNDLE(coll, name=f"{APP}.app", bundle_identifier="com.gpzboy.magnetstudio",
                 icon=str(ROOT / "packaging" / "icons" / "MagnetStudio.icns"), version=__version__,
                 info_plist={"NSHighResolutionCapable": True, "LSApplicationCategoryType": "public.app-category.photography",
                             "CFBundleShortVersionString": __version__, "CFBundleDisplayName": "MagnetStudio"})
