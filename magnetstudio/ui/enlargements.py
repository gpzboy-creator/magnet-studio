"""The enlargements screen ("★ הגדלות") – part of MainWindow (a mixin: same object, same state).

Starred photos printed in a photo size, with the magnet frame (scaled whole) or a plain border, with
their own copies. The view is ui/components/enlarge_view.py; this is its logic: starring, the bar's
options, thumbnails, printed marks. Printing goes through the window's normal print flow (_make_job with
view="enlarge").
"""
from __future__ import annotations

import logging

from PyQt6.QtWidgets import QMessageBox

from magnetstudio.core.framer import is_template, make_enhance_filter
from magnetstudio.core.layout import auto_grid
from magnetstudio.core.sizes import get_size
from magnetstudio.services.thumbnails import ThumbParams
from magnetstudio.ui.theme import ThemeColors

log = logging.getLogger(__name__)


class EnlargementsMixin:
    """Mixin for MainWindow – uses its widgets and state (self.queue, self.settings, …)."""

    def _enlarge_frames(self) -> tuple[str | None, str | None]:
        """The magnet frame(s) chosen on the magnets screen – used by framed enlargements."""
        frame = self.frame_box.currentData()
        landscape = None if is_template(frame) else self.settings.get("frame_landscape")
        return frame, landscape

    def _enlarge_params(self, item_id: str | None = None) -> ThumbParams:
        ev = self.enlarge_view
        card = ev.grid.cards.get(item_id) if item_id else None
        framed = card.has_frame() if card is not None else ev.framed()
        frame, landscape = self._enlarge_frames() if framed else (None, None)
        return ThumbParams(ev.size_key(), frame, landscape, make_enhance_filter(self.settings),
                           max_side=ev.grid.thumb_px(),
                           border_px=ev.border_px(),
                           enlarge_frame_size=self.size_box.currentData() if frame or landscape else "",
                           event_date=self.settings.get("event_date", ""))

    def _rethumb_enlargement(self, item_id: str) -> None:
        item = self.queue.get(item_id)
        if item is not None and item_id in self.enlarge_view.grid.cards:
            self.enlarge_thumbs.request(item_id, item.path, self._enlarge_params(item_id))

    def _on_enlarge_thumb(self, item_id: str, gen: int, img) -> None:
        cards = self.enlarge_view.grid.cards
        if gen == self.enlarge_thumbs.generation and item_id in cards:
            cards[item_id].set_image(img)

    def _on_star(self, item_id: str, on: bool) -> None:
        """☆ on a main-grid card: the photo joins / leaves the enlargements."""
        ev = self.enlarge_view
        item = self.queue.get(item_id)
        if on and item is not None and item_id not in ev.grid.cards:
            card = ev.grid.add_card(item_id, item.name)
            card.set_starred(True)
            card.set_frame(ev.framed())
            card.set_copies(ev.start_copies())
            done = self._enlarge_printed.get(item_id, 0)
            # the history already holds this session's prints – "before" is only the earlier sessions
            before = max(0, self.history.count(item.path, "enlarge") - done)
            if done or before:
                card.set_badge(self._printed_text(done, before), ThemeColors.ACCENT_MINT)
                card.set_printed(True)
            self.enlarge_thumbs.request(item_id, item.path, self._enlarge_params(item_id))
        elif not on and item_id in ev.grid.cards:
            ev.grid.remove_card(item_id)
        self._update_summary()

    def _set_starred(self, item_id: str, on: bool) -> None:
        card = self.grid.cards.get(item_id)
        if card is not None and card.is_starred() != on:
            card.set_starred(on, emit=True)        # → star_toggled → _on_star

    def _on_enlarge_size(self, key: str) -> None:
        self.settings["enlarge_size"] = key
        self._layouts["enlarge"] = auto_grid(get_size(key).size_px, self.paper_box.currentData())
        if self._view == "enlarge":
            self._show_layout()
        self._update_summary()
        self._refresh_preview()

    def _on_enlarge_border(self, px: int) -> None:
        self.settings["enlarge_border_px"] = int(px)
        self._refresh_preview()

    def _on_enlarge_frame_mode(self, on: bool) -> None:
        """"מסגרת" in the enlargements bar: all cards (and new ones) with / without the magnet frame."""
        self.settings["enlarge_framed"] = bool(on)
        for card in self.enlarge_view.grid.cards.values():
            card.set_frame(on)
        if on and not any(self._enlarge_frames()):
            self.toast.show_message("לא נבחרה מסגרת במסך המגנטים – בחרו מסגרת שם", "info")
        self._refresh_preview()

    def _on_enlarge_start(self, n: int) -> None:
        old = 1 - n
        self.settings["enlarge_start_copies"] = n
        for item_id, card in self.enlarge_view.grid.cards.items():   # untouched cards follow the switch
            if card.copies() == old and not self._enlarge_printed.get(item_id):
                card.set_copies(n)
        self._update_summary()

    def _reset_enlargements(self) -> None:
        ids = list(self.enlarge_view.grid.order)
        if not ids:
            return
        if QMessageBox.question(self, "איפוס הגדלות", f"להסיר את כל {len(ids)} התמונות מרשימת ההגדלות?\n"
                                "התמונות עצמן נשארות במסך הראשי.") != QMessageBox.StandardButton.Yes:
            return
        for item_id in ids:
            self._set_starred(item_id, False)
        self.toast.show_message("ההגדלות אופסו", "success")

    def _mark_enlargements_printed(self, counts: dict[str, int]) -> None:
        """Enlargement copies stay on the cards (like the magnets); the badge shows what was printed."""
        for item_id, n in counts.items():
            self._enlarge_printed[item_id] = self._enlarge_printed.get(item_id, 0) + int(n)
            card = self.enlarge_view.grid.cards.get(item_id)
            if card is not None:
                card.set_badge(f"✓ הודפס ×{self._enlarge_printed[item_id]}", ThemeColors.ACCENT_MINT)
                card.set_printed(True)
