"""FrameChoiceMixin – choosing the magnet's frame (part of MainWindow; same object, same state).

Portrait / landscape is decided automatically:
- every photo gets the frame of its own orientation (after EXIF rotation) – core/frame_pairs decides by the
  frame files' real size, not by the slot they were loaded into;
- picking a PNG frame (list or upload) finds the same design in the other orientation by name
  ("wedding_portrait" ↔ "wedding_landscape", "אורך" ↔ "רוחב", "_P" ↔ "_L", "7.5x10" ↔ "10x7.5") – in the frames
  folder, and for an upload also next to the original file (copied in);
- with one orientation only, photos of the other one are cropped to the frame's shape – never a stretched
  frame. JSON pairs (both orientations in one file) need nothing of this.

Settings: "frame" = the frame shown in the list (any orientation), "frame_landscape" = the second frame of the
pair (kept under its old name – the slots are not trusted for orientation, `png_pair` sorts them).
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from PyQt6.QtWidgets import QFileDialog

from magnetstudio import paths
from magnetstudio.core.frame_pairs import (LANDSCAPE, PORTRAIT, SQUARE, find_partner, frame_orientation,
                                           png_pair)
from magnetstudio.core.sizes import MAGNET_SIZES
from magnetstudio.core.framer import is_template
from magnetstudio.core.templates import load_template

log = logging.getLogger(__name__)

_NAMES = {PORTRAIT: "מסגרת אורך", LANDSCAPE: "מסגרת רוחב", SQUARE: "מסגרת ריבועית"}


def frame_files() -> list[Path]:
    """Frames for the picker: the user's templates, then the bundled samples (user wins on a name
    clash). JSON templates first, then ready PNG overlays."""
    seen: dict[str, Path] = {}
    for d in paths.template_dirs():
        if d.is_dir():
            for f in d.iterdir():
                if f.suffix.lower() in (".json", ".png") and not f.name.startswith(("_", ".")):
                    seen.setdefault(f.name, f)
    return sorted(seen.values(), key=lambda f: (f.suffix.lower() != ".json", f.stem.lower()))


class FrameChoiceMixin:
    _pair_from_upload = False          # an upload sets both frames itself – no partner search on select

    # ---------------------------------------------------------------- state
    def _png_frames(self) -> tuple[str | None, str | None]:
        """(portrait, landscape) PNG frames in use – by the files' real orientation."""
        frame = self.settings.get("frame")
        if frame and is_template(frame):
            return None, None
        return png_pair(frame, self.settings.get("frame_landscape"))

    def _auto_partner(self, path: str | Path, extra_dirs: tuple = ()) -> str | None:
        """The same design in the other orientation: among the frames, or next to an uploaded file (then
        copied into the user's frames folder, like the upload itself)."""
        candidates = [f for f in frame_files() if f.suffix.lower() == ".png"]
        for d in extra_dirs:
            try:
                candidates += sorted(Path(d).glob("*.png")) + sorted(Path(d).glob("*.PNG"))
            except OSError:
                pass
        partner = find_partner(path, candidates)
        if partner is None:
            return None
        dest_dir = paths.user_templates_dir()
        if not any(partner.parent.resolve() == d.resolve() for d in paths.template_dirs() if d.is_dir()):
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / partner.name
            if not dest.exists():
                shutil.copy2(partner, dest)
            partner = dest
        log.info("Frame pair: %s ↔ %s (found automatically)", Path(path).name, partner.name)
        return str(partner)

    # ---------------------------------------------------------------- list
    def _reload_frames(self, select: str | None = None) -> None:
        current = select or self.frame_box.currentData() or self.settings.get("frame")
        self.frame_box.blockSignals(True)
        self.frame_box.clear()
        self.frame_box.addItem("ללא מסגרת", None)
        for f in frame_files():
            self.frame_box.addItem(f"{'📐' if f.suffix == '.json' else '🖼'} {f.stem}", str(f))
        idx = self.frame_box.findData(str(current)) if current else 0
        self.frame_box.setCurrentIndex(max(0, idx))
        self.frame_box.blockSignals(False)

    def _on_frame_changed(self) -> None:
        path = self.frame_box.currentData()
        if path and not self._ensure_event_date(path):
            # no event date → the frame is not applied (back to the previous one)
            self.frame_box.blockSignals(True)
            self.frame_box.setCurrentIndex(max(0, self.frame_box.findData(self.settings.get("frame"))
                                               if self.settings.get("frame") else 0))
            self.frame_box.blockSignals(False)
            self._update_frame_chips()
            return
        self.settings["frame"] = path
        partner = None
        if not self._pair_from_upload:
            # another design was picked: its own partner in the other orientation, or none (never a
            # leftover second frame of the previous design)
            if path and not is_template(path):
                partner = self._auto_partner(path)
            self.settings["frame_landscape"] = partner
        if path:  # a template / frame defines its own canvas size
            try:
                profile = self._profile_of(path)
                idx = self.size_box.findData(profile)
                if idx >= 0:
                    self.size_box.blockSignals(True)
                    self.size_box.setCurrentIndex(idx)
                    self.size_box.blockSignals(False)
            except Exception as e:
                log.exception("Cannot load frame %s", path)
                self.toast.show_message(f"לא ניתן לטעון תבנית: {e}", "error")
        log.info("Active frame: %s%s", Path(path).name if path else "none",
                 f" + {Path(partner).name}" if partner else "")
        self.persist_settings("frame")
        self._update_frame_chips()
        self._refresh_preview()
        if partner:
            self.toast.show_message(f"נמצאה גם {_NAMES[frame_orientation(partner)]} תואמת: {Path(partner).stem} – "
                                    "כל תמונה תקבל את המסגרת לפי הכיוון שלה", "success", 5000)

    @staticmethod
    def _profile_of(path: str) -> str | None:
        if is_template(path):
            return load_template(path).canvas.profile  # same profile for both variants of a pair
        from PIL import Image
        with Image.open(path) as im:
            size = im.size
        for key, ms in MAGNET_SIZES.items():
            if size in (ms.size_px, ms.size_px[::-1]):
                return key
        return None

    def _update_frame_chips(self) -> None:
        """The two chips show the frame each orientation really gets (by the files, not the slots)."""
        port, land = self._png_frames()
        for btn, name, other, orient in ((self.portrait_btn, port, land, PORTRAIT),
                                         (self.landscape_btn, land, port, LANDSCAPE)):
            on = bool(name)
            btn.setChecked(on)
            btn.setText(("✓ " if on else "") + btn.text().lstrip("✓ "))
            if on:
                tip = f"{Path(name).name} – לתמונות ל{'אורך' if orient == PORTRAIT else 'רוחב'}"
            elif other:
                tip = (f"אין {_NAMES[orient]}: תמונות ל{'אורך' if orient == PORTRAIT else 'רוחב'} ייחתכו "
                       f"לצורת המסגרת הקיימת ({Path(other).name}) – אפשר להעלות {_NAMES[orient]} תואמת")
            else:
                tip = ""
            btn.setToolTip((tip + " · " if tip else "") + "לחיצה: בחירת PNG שקוף · קליק ימני: הסרה")
        if hasattr(self, "grid"):
            self._update_summary()

    # ---------------------------------------------------------------- PNG upload / removal
    def _choose_png_frame(self, which: str) -> None:
        """Upload a PNG frame. Its real orientation decides where it goes (a landscape file chosen with the
        "portrait" chip is the landscape frame); the other orientation is filled by the same design if one is
        found – in the frames folder or next to the chosen file."""
        path, _ = QFileDialog.getOpenFileName(self, "בחר מסגרת PNG (שקופה, בגודל המגנט)", "", "מסגרת PNG (*.png)")
        self._update_frame_chips()            # undo the checkable toggle if cancelled
        if not path:
            return
        self._apply_png_upload(path, which)

    def _apply_png_upload(self, path: str, which: str = PORTRAIT) -> None:
        orient = frame_orientation(path)
        if orient is None:
            self.toast.show_message("לא ניתן לקרוא את קובץ המסגרת", "error")
            return
        dest_dir = paths.user_templates_dir()
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / Path(path).name
        if Path(path).resolve() != dest.resolve():
            shutil.copy2(path, dest)          # keep it even if the original moves
        if not self._ensure_event_date(str(dest)):
            return
        port, land = self._png_frames()
        if orient == LANDSCAPE:
            land = str(dest)
        else:
            port = str(dest)
        partner = None
        if not (port and land) and orient != SQUARE:
            partner = self._auto_partner(dest, extra_dirs=(Path(path).parent,))
            if partner:
                land, port = (partner, port) if orient == PORTRAIT else (land, partner)
        primary = port or land
        self.settings["frame_landscape"] = land if port else None
        self._pair_from_upload = True
        try:
            self._reload_frames(select=primary)
            if self.frame_box.currentData() != primary:
                return
            self._on_frame_changed()
        finally:
            self._pair_from_upload = False
        if self.settings.get("frame") != primary:     # date not given → not applied
            return
        said = _NAMES[orient]
        msg = f"הועלתה {said}"
        if which in (PORTRAIT, LANDSCAPE) and orient != which and orient != SQUARE:
            msg = f"הקובץ הוא {said} (לפי הגודל שלו) – הוגדר כ{said}"
        if partner:
            msg += f" · נמצאה גם {_NAMES[frame_orientation(partner)]} תואמת: {Path(partner).stem}"
        self.toast.show_message(msg, "success", 5000)

    def _clear_png_frame(self, which: str) -> None:
        """Right-click on a chip: remove the frame of that orientation (the other one stays)."""
        port, land = self._png_frames()
        if which == PORTRAIT:
            port = None
        else:
            land = None
        primary = port or land
        self.settings["frame_landscape"] = land if port else None
        self._pair_from_upload = True
        try:
            if primary:
                self._reload_frames(select=primary)
            else:
                self.frame_box.blockSignals(True)
                self.frame_box.setCurrentIndex(0)
                self.frame_box.blockSignals(False)
            self._on_frame_changed()
        finally:
            self._pair_from_upload = False

    def _clear_frames(self) -> None:
        self.settings["frame_landscape"] = None
        self.frame_box.setCurrentIndex(0)
        self._update_frame_chips()
        self._refresh_preview()

    def set_active_frame(self, path: str) -> None:
        """Make `path` (PNG or JSON) the overlay for the preview, prints and auto-print."""
        self._reload_frames(select=path)
        self._on_frame_changed()
        self.toast.show_message(f"מסגרת פעילה: {Path(path).stem}", "success")
