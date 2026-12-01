"""Printed photos are marked (also after a restart) and not printed again by mistake; the same photos
never go out twice in one print cycle."""
import threading

from tests.test_main_screen import _photos, _wait, _window


def _printed(items):
    return [i.copies_printed for i in items]


def test_printed_mark_survives_a_restart(qapp, tmp_path):
    from magnetstudio.services.print_queue import Stage
    photos = _photos(tmp_path, 3)
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 0})
    try:
        items = [win.add_photo(p, "manual", select=False) for p in photos]
        win.grid.cards[items[0].id].set_copies(2, emit=True)
        win.print_btn.click()
        assert _wait(lambda: items[0].stage == Stage.PRINTED)
        card = win.grid.cards[items[0].id]
        assert card.is_printed() and "✓ הודפס ×2" in card.badge.text()
        assert not win.grid.cards[items[1].id].is_printed()
    finally:
        win.close()
    win = _window({"output_folder": str(tmp_path / "out")})             # the app was restarted
    try:
        again = [win.add_photo(p, "manual", select=False) for p in photos]
        assert again[0].printed_before == 2 and again[0].copies_printed == 0
        assert win.grid.cards[again[0].id].is_printed()
        assert "הודפס בעבר ×2" in win.grid.cards[again[0].id].badge.text()
        assert again[1].printed_before == 0 and not win.grid.cards[again[1].id].is_printed()
    finally:
        win.close()


def test_print_asks_before_printing_marked_photos_again(qapp, tmp_path):
    from magnetstudio.services.print_queue import Stage
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 3)]
        win.print_btn.click()
        assert _wait(lambda: all(i.stage == Stage.PRINTED for i in items) and not win.queue.is_busy)
        new = win.add_photo(_photos(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, 1)[0],
                            "manual", select=False)
        asked = []

        def answer(choice):
            def ask(printed, fresh):
                asked.append((printed, fresh))
                return choice
            return ask

        win._ask_reprint = answer(None)                                   # cancel → nothing
        win._print_lock_until = 0
        win._print_all()
        assert asked == [(3, 1)] and not win.queue.is_busy and new.copies_printed == 0

        win._ask_reprint = answer("new")                                  # default: only the new one
        win._print_lock_until = 0
        win._print_all()
        assert _wait(lambda: new.copies_printed == 1 and not win.queue.is_busy)
        assert _printed(items) == [1, 1, 1], "the marked photos were not printed again"

        win._ask_reprint = answer("all")                                  # the user wants them again
        win._print_lock_until = 0
        win._print_all()
        assert _wait(lambda: _printed(items) == [2, 2, 2] and not win.queue.is_busy)
    finally:
        win.close()


def test_card_menu_reprints_one_without_asking(qapp, tmp_path):
    from magnetstudio.services.print_queue import Stage
    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 2)]
        win.print_btn.click()
        assert _wait(lambda: all(i.stage == Stage.PRINTED for i in items) and not win.queue.is_busy)
        win._ask_reprint = lambda *a: (_ for _ in ()).throw(AssertionError("must not ask"))
        win.grid.reprint_requested.emit(items[1].id)
        assert _wait(lambda: items[1].copies_printed == 2 and not win.queue.is_busy)
        assert items[0].copies_printed == 1
    finally:
        win.close()


def test_hot_folder_skips_photos_printed_in_an_earlier_session(qapp, tmp_path):
    from magnetstudio.core.print_history import PrintHistory
    photos = _photos(tmp_path, 4)
    h = PrintHistory()
    h.add(photos[0], 1)
    h.save()
    win = _window({"output_folder": str(tmp_path / "out")})
    try:
        win.fill_sheet.setChecked(True)
        for p in photos:
            win._on_new_photo(p)
        _wait(lambda: False, 0.8)
        assert win.settings["event_sheets"] == 0, "3 new photos – the printed one does not fill the sheet"
    finally:
        win.close()


def test_no_photo_twice_in_one_print_cycle(qapp, tmp_path):
    """While a job is still printing, 'Print' again must not send the same photos (pages) once more."""
    from magnetstudio.core.print_jobs import PrintJob, PrintMode
    from magnetstudio.services.print_queue import Stage
    from magnetstudio.services.printer import PrintWorker
    release = threading.Event()

    class SlowPrinter(PrintWorker):
        def run(self):
            release.wait(20)
            super().run()

    win = _window({"output_folder": str(tmp_path / "out"), "start_copies": 1})
    try:
        win.queue._worker_cls = SlowPrinter
        items = [win.add_photo(p, "manual", select=False) for p in _photos(tmp_path, 2)]
        win.print_btn.click()
        assert _wait(lambda: win.queue.is_busy)
        win._print_lock_until = 0                       # the 1.5 s double-click lock has passed
        win._print_all()
        win._print_all(action="preview")
        assert win.queue.waiting == 0, "nothing new queued while the same photos are printing"
        # the queue itself refuses too (e.g. a race between two buttons)
        dup = PrintJob(mode=PrintMode.SHEET, printer_name=win.queue.active_job.printer_name, images=[],
                       pages_ready=True, magnets=1, tag=items[0].id)
        assert win.queue.submit(dup, allow_duplicate=False) is False and win.queue.waiting == 0
        # a photo that is not in the running job can still go
        extra = win.add_photo(_photos(tmp_path / "e" if (tmp_path / "e").mkdir() is None else tmp_path, 1)[0],
                              "manual", select=False)
        win._print_all()
        assert win.queue.waiting == 1 and win.queue.jobs[0].tag == extra.id
        release.set()
        assert _wait(lambda: not win.queue.is_busy)
        assert _printed(items) == [1, 1] and extra.copies_printed == 1
        assert all(i.stage == Stage.PRINTED for i in items + [extra])
    finally:
        release.set()
        win.close()


def test_enlargement_printed_count_is_not_doubled(qapp, tmp_path, monkeypatch):
    import magnetstudio.ui.main_window as mw
    from tests.test_main_screen import FakePreview
    monkeypatch.setattr(mw, "PrintPreviewDialog", FakePreview)
    FakePreview.select = None
    win = _window({"output_folder": str(tmp_path / "out")})
    try:
        item = win.add_photo(_photos(tmp_path, 1)[0], "manual", select=False)
        win._set_starred(item.id, True)
        win._set_view("enlarge")
        win.print_btn.click()
        assert _wait(lambda: win._enlarge_printed.get(item.id) == 1 and not win.queue.is_busy)
        win._set_starred(item.id, False)
        win._set_starred(item.id, True)                    # star again in the same session
        badge = win.enlarge_view.grid.cards[item.id].badge.text()
        assert "×1" in badge and "×2" not in badge, badge
        assert win._was_printed(item.id, "enlarge") == 1
    finally:
        win.close()
