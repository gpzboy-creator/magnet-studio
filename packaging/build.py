"""Build the desktop app:  python packaging/build.py  →  dist/MagnetStudio/  (macOS: also dist/MagnetStudio.app)

On Windows it first writes packaging/_version_info.txt (the version, product name and company shown in the
exe's Properties and in "Apps & features"), from magnetstudio.__version__.
The installer (Windows: packaging/installer.iss, macOS: a DMG) is made from dist/ by the CI workflow.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def version_tuple(v: str) -> tuple[int, int, int, int]:
    """'1.0.0b1' → (1, 0, 0, 1); '1.2.3' → (1, 2, 3, 0) – Windows wants four numbers."""
    nums = [int(x) for x in re.findall(r"\d+", v)][:4]
    return tuple((nums + [0, 0, 0, 0])[:4])


def write_version_info(version: str) -> Path:
    t = version_tuple(version)
    out = ROOT / "packaging" / "_version_info.txt"   # generated (git-ignored); --clean empties build/
    out.parent.mkdir(exist_ok=True)
    out.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Gpzboy'),
      StringStruct('FileDescription', 'MagnetStudio – magnets from event photos'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'MagnetStudio'),
      StringStruct('LegalCopyright', 'Shahar Levi Gonen'),
      StringStruct('OriginalFilename', 'MagnetStudio.exe'),
      StringStruct('ProductName', 'MagnetStudio'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")
    return out


if __name__ == "__main__":
    from magnetstudio import __version__
    if sys.platform == "win32":
        write_version_info(__version__)
    sys.exit(subprocess.call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                              "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"),
                              str(ROOT / "packaging" / "magnetstudio.spec")], cwd=ROOT))
