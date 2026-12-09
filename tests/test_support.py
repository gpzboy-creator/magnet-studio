"""Support file (Settings › 📦 קובץ לתמיכה): logs, settings, versions – never a secret."""
import json
import zipfile

from magnetstudio import paths
from magnetstudio.core.settings import load_settings, save_settings
from magnetstudio.core.support import make_support_bundle


def test_support_bundle_has_logs_settings_info_and_no_secrets(tmp_path):
    s = load_settings()
    s.update(gemini_api_key="AIza-SECRET-123", photographer_credit="צלם", event_date="1.1.2026")
    save_settings(s)
    paths.log_dir().mkdir(parents=True, exist_ok=True)
    (paths.log_dir() / "magnetstudio.log").write_text("hello log\n", encoding="utf-8")
    out = make_support_bundle(tmp_path, {"printers": ["CP-D80DW"]})
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert {"system.json", "settings.json", "logs/magnetstudio.log"} <= set(names)
        everything = b"".join(z.read(n) for n in names)
        settings = json.loads(z.read("settings.json"))
        info = json.loads(z.read("system.json"))
    assert b"AIza-SECRET-123" not in everything, "the key never leaves the computer"
    assert settings["gemini_api_key"] == "***" and settings["event_date"] == "1.1.2026"
    assert info["printers"] == ["CP-D80DW"] and info["app_version"] and info["hebrew_shaping"] in ("raqm", "basic")


def test_settings_button_saves_to_desktop(qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import QStandardPaths
    from PyQt6.QtWidgets import QMessageBox

    from magnetstudio.ui.settings_dialog import SettingsDialog
    monkeypatch.setattr(QStandardPaths, "writableLocation", staticmethod(lambda loc: str(tmp_path / "Desktop")))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    opened = []
    monkeypatch.setattr(SettingsDialog, "_open_dir", staticmethod(lambda d: opened.append(d)))
    dlg = SettingsDialog(load_settings())
    try:
        dlg._support_file()
        made = list((tmp_path / "Desktop").glob("MagnetStudio-support-*.zip"))
        assert len(made) == 1 and opened == [tmp_path / "Desktop"]
    finally:
        dlg.deleteLater()
