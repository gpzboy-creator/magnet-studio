"""A support file: one ZIP with what is needed to understand a problem from an event – logs, settings
(without secrets), versions, the system, the printers. Settings › "📦 קובץ לתמיכה" saves it to the Desktop.

Never in it: the Gemini key (or any setting named *key* / *token* / *secret* / *password* – the key falls back
to settings.json when there is no keychain), photos, fonts, frames themselves (only their names).
"""
from __future__ import annotations

import json
import logging
import os
import platform
import sys
import time
import zipfile
from pathlib import Path

from magnetstudio import __version__, paths

log = logging.getLogger(__name__)

_SECRET_WORDS = ("key", "token", "secret", "password", "passwd")


def _redact(obj):
    if isinstance(obj, dict):
        return {k: ("***" if any(w in str(k).lower() for w in _SECRET_WORDS) and v else _redact(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


def _names(folder: Path, limit: int = 300) -> list[str]:
    try:
        return sorted(f.name for f in folder.iterdir())[:limit] if folder.is_dir() else []
    except OSError:
        return []


def system_info(extra: dict | None = None) -> dict:
    info = {
        "app_version": __version__,
        "frozen": bool(getattr(sys, "frozen", False)),
        "python": sys.version.split()[0],
        "os": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "time": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "paths": {"config": str(paths.config_dir()), "data": str(paths.data_dir()), "logs": str(paths.log_dir())},
        "user_templates": _names(paths.user_templates_dir()),
    }
    try:
        import PIL
        info["pillow"] = PIL.__version__
        from magnetstudio.core.fonts import HAS_RAQM
        info["hebrew_shaping"] = "raqm" if HAS_RAQM else "basic"
    except Exception as e:  # noqa: BLE001 – best effort
        info["pillow"] = f"? ({e})"
    try:
        import psutil
        vm = psutil.virtual_memory()
        info["ram_gb"] = round(vm.total / 2**30, 1)
        info["ram_free_gb"] = round(vm.available / 2**30, 1)
        info["disk_free_gb"] = round(psutil.disk_usage(str(paths.data_dir().anchor or "/")).free / 2**30, 1)
    except Exception:  # noqa: BLE001 – psutil is optional in the app
        pass
    info.update(extra or {})
    return info


def make_support_bundle(dest_dir: str | Path, extra: dict | None = None) -> Path:
    """→ the ZIP written in dest_dir (MagnetStudio-support-<date-time>.zip)."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"MagnetStudio-support-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("system.json", json.dumps(system_info(extra), ensure_ascii=False, indent=2))
        for f in sorted(paths.log_dir().glob("*.log*")):
            try:
                z.write(f, f"logs/{f.name}")
            except OSError as e:
                log.warning("Support file: cannot add %s: %s", f, e)
        settings = paths.settings_file()
        try:
            data = json.loads(settings.read_text(encoding="utf-8"))
            z.writestr("settings.json", json.dumps(_redact(data), ensure_ascii=False, indent=2))
        except (OSError, ValueError) as e:
            z.writestr("settings.json", json.dumps({"unreadable": str(e)}))
        history = paths.data_dir() / "print_history.json"
        if history.exists():
            try:
                z.write(history, "print_history.json")
            except OSError:
                pass
    log.info("Support file written: %s", out)
    return out
