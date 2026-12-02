"""Guards against print mistakes – part of MainWindow (a mixin: same object, same state).

- Event date before a frame is applied (a frame from an earlier event carries its old date): asked once
  per session before choosing a frame, printing with one, or starting Hot Folder auto-print.
- Printed marks across sessions (core/print_history) and the question before printing marked photos
  again; the card menu's deliberate "print this one again".
- No photo twice in one print cycle (the batch skips what is queued / printing – see _batch_job).
"""
from __future__ import annotations

from collections import Counter

import logging

from PyQt6.QtWidgets import QMessageBox

from magnetstudio.services.printer import PrintJob
from magnetstudio.ui.event_date_dialog import EventDateDialog
from magnetstudio.ui.widgets import ltr

log = logging.getLogger(__name__)


class PrintGuardsMixin:
    """Mixin for MainWindow – uses its widgets and state (self.queue, self.settings, …)."""

    def _frame_in_use(self, view: str) -> str | None:
        """The frame the next print of this screen applies (None = no frame)."""
        frame = self.frame_box.currentData() or self.settings.get("frame_landscape")
        if view == "enlarge":
            cards = self.enlarge_view.grid.cards.values()
            return frame if any(c.has_frame() and c.copies() for c in cards) else None
        return frame

    def _ensure_event_date(self, frame: str | None) -> bool:
        """Before a frame is applied (chosen, printed, auto-print): the event's date, confirmed once per
        session – a frame from an earlier event must not print its old date unnoticed."""
        if not frame or (self._date_ok and self.settings.get("event_date")):
            return True
        date = self._ask_event_date(frame)
        if not date:
            self.statusBar().showMessage("בלי תאריך אירוע המסגרת לא מולבשת", 5000)
            return False
        self._set_event_date(date)
        return True

    def _ask_event_date(self, frame: str | None = None) -> str | None:
        dlg = EventDateDialog(self.settings.get("event_date", ""), frame, self)
        try:
            return dlg.date() if dlg.exec() else None
        finally:
            dlg.deleteLater()        # dialogs with the window as parent stay alive until deleted

    def _set_event_date(self, date: str) -> None:
        changed = date != self.settings.get("event_date")
        self.settings["event_date"] = date
        self._date_ok = True
        self._update_date_chip()
        log.info("Event date: %s", date)
        self.persist_settings("event date")
        if changed:
            self._refresh_preview()

    def _change_event_date(self) -> None:
        date = self._ask_event_date(self.frame_box.currentData() or self.settings.get("frame_landscape"))
        if date:
            self._set_event_date(date)

    def _update_date_chip(self) -> None:
        date = self.settings.get("event_date", "")
        self.date_chip.setText(ltr(f"📅 {date}") if date else "📅 תאריך האירוע")

    @staticmethod
    def _printed_text(now: int, before: int) -> str:
        """Card badge: ✓ printed this session (and before), or only in an earlier session."""
        if now:
            return f"✓ הודפס ×{now + before}"
        return f"✓ הודפס בעבר ×{before}" if before else ""

    def _was_printed(self, item_id: str, view: str) -> int:
        item = self.queue.get(item_id)
        if item is None:
            return 0
        if view == "enlarge":      # the history includes this session's enlargements
            return max(self._enlarge_printed.get(item_id, 0), self.history.count(item.path, "enlarge"))
        return item.ever_printed

    def _ask_reprint(self, printed: int, fresh: int) -> str | None:
        """Some photos were printed already (✓). → "new" (only the others) | "all" | None (cancel)."""
        box = QMessageBox(QMessageBox.Icon.Question, "תמונות שכבר הודפסו",
                          (f"{printed} מהתמונות כבר הודפסו (מסומנות ✓).\nלהדפיס רק את {fresh} החדשות?" if fresh
                           else f"כל {printed} התמונות כבר הודפסו (מסומנות ✓).\nלהדפיס אותן שוב?"), parent=self)
        new_btn = box.addButton(f"רק החדשות ({fresh})", QMessageBox.ButtonRole.AcceptRole) if fresh else None
        all_btn = box.addButton("הכול, כולל מה שהודפס" if fresh else "הדפס שוב", QMessageBox.ButtonRole.YesRole)
        box.addButton("ביטול", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(new_btn or all_btn)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()            # asked at every print with printed photos – one leaked box each time
        return "new" if clicked is new_btn and new_btn else "all" if clicked is all_btn else None

    def _reprint_one(self, item_id: str, view: str) -> None:
        """Card menu "הדפס שוב רק את זו" – a deliberate reprint (no question), never twice in one cycle."""
        grid = self.enlarge_view.grid if view == "enlarge" else self.grid
        card, item = grid.cards.get(item_id), self.queue.get(item_id)
        if card is None or item is None:
            return
        framed = view == "magnets" or card.has_frame()
        if framed and not self._ensure_event_date(self._frame_in_use("magnets")):
            return
        job = self._make_job([item.path], [max(1, card.copies())], item_id, view=view)
        if self.queue.submit(job, allow_duplicate=False):
            self.statusBar().showMessage(f"נשלח שוב להדפסה: {item.name} ×{max(1, card.copies())}", 5000)
        else:
            self.toast.show_message("התמונה כבר בהדפסה עכשיו", "info")

    def _record_history(self, job: PrintJob) -> None:
        """Remember what was printed (core/print_history) – a restart must not forget the ✓ marks."""
        if job.kind == "enlarge":
            for item_id, n in printed_enlargements(job).items():
                item = self.queue.get(item_id)
                if item is not None:
                    self.history.add(item.path, int(n), "enlarge")
        else:
            for item in self.queue.items_of(job):
                n = self.queue.copies_in(job, item)
                if n:                                   # 0 = skipped (unreadable) – not printed
                    self.history.add(item.path, n)
        self.history.save()


def printed_enlargements(job: PrintJob) -> dict[str, int]:
    """Enlargement copies per card that really printed (skipped unreadable photos left out; a job stopped
    half-way – only the pages that went out, from job.sent_owners)."""
    if job.sent_owners is not None:
        return dict(Counter(o for o in job.sent_owners if o))
    skipped = set(job.skipped_ids())
    return {i: n for i, n in (job.meta.get("counts") or {}).items() if i not in skipped}
