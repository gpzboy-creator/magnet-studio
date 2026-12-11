"""SmartToolsMixin – part of MainWindow (same object, same state): the "smart" tools.

- 🙂 people: copies = the number of people in each photo (face detection, core/faces), at most N;
  cards changed by hand (− / +) and printed photos are left alone. The count shows on the card ("🙂 3").
  Also: crop centred on the people (on by default).
- 🎭 effects: one effect for every photo (core/effects) – on the cards, in the preview and in print.
- ⚡ one click: count the people → centre → print enhancer → fill the last sheet → print / preview / JPEG,
  as chosen in the button's menu (remembered).
"""
from __future__ import annotations

import logging
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QMenu, QToolButton

from magnetstudio.core import effects, faces
from magnetstudio.core.print_jobs import PrintMode

log = logging.getLogger(__name__)

PEOPLE_MAX_CHOICES = (2, 3, 4, 5, 6, 8, 10, 12, 15, 20)
ONE_CLICK_DEFAULT = {"people": True, "center": True, "enhance": True, "fill": False, "action": "preview"}
ONE_CLICK_ACTIONS = (("preview", "פתח תצוגה מקדימה (בחר דפים)"), ("print", "הדפס מיד"),
                     ("jpeg", "שמור דפים כ-JPEG"))
ONE_CLICK_WAIT_S = 120          # counting the people of every photo: at most this long, then print anyway


class SmartToolsMixin:
    # ================================================================ build (tool row / print panel)
    def _build_smart_tools(self) -> list:
        """The 🙂 and 🎭 buttons for the tool row."""
        ok = faces.available()
        s = self.settings
        self.people_act = QAction("🙂  לפי אנשים", self, checkable=True)
        self.people_act.setToolTip("עותקים לפי מספר האנשים בתמונה")
        self.people_act.setChecked(bool(s.get("people_copies")) and ok)
        self.people_act.toggled.connect(self._toggle_people)
        self.center_act = QAction("🎯  מרכוז אוטומטי על האנשים", self, checkable=True)
        self.center_act.setChecked(bool(s.get("face_center")) and ok)
        self.center_act.toggled.connect(self._toggle_center)

        menu = QMenu(self)
        menu.addAction(self.people_act)
        menu.addAction(self.center_act)
        menu.addSeparator()
        menu.addAction("קבע עכשיו לכל התמונות (גם מה ששיניתי ידנית)", lambda: self._apply_people_all(force=True))
        max_menu = menu.addMenu("מקסימום עותקים לתמונה")
        group = QActionGroup(self)
        current = int(s.get("people_max") or 10)
        for n in PEOPLE_MAX_CHOICES:
            act = QAction(str(n), self, checkable=True)
            act.setChecked(n == current)
            act.triggered.connect(lambda _=False, v=n: self._set_people_max(v))
            group.addAction(act)
            max_menu.addAction(act)
        btn = QToolButton()
        btn.setObjectName("ToolMenu")
        btn.setDefaultAction(self.people_act)
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        btn.setEnabled(ok)
        btn.setToolTip("כל תמונה מקבלת עותק לכל אדם שמופיע בה (זיהוי פנים). כרטיס ששיניתם ידנית לא משתנה.\n"
                       "בחץ: מרכוז על האנשים, מקסימום עותקים, החלה על הכול"
                       if ok else "זיהוי פנים לא זמין במחשב הזה")
        self.people_btn = btn

        fx_menu = QMenu(self)
        self._effect_group = QActionGroup(self)
        current = s.get("effect") or effects.NONE
        face_section = False
        for key, (label, _fn) in effects.EFFECTS.items():
            if key in effects.FACE_EFFECTS and not face_section:
                fx_menu.addSeparator()                   # the AI ones (by the faces) apart
                face_section = True
            act = QAction(label, self, checkable=True)
            act.setData(key)
            act.setChecked(key == current)
            act.setEnabled(ok or key not in effects.FACE_EFFECTS)
            act.triggered.connect(lambda _=False, k=key: self._set_effect(k))
            self._effect_group.addAction(act)
            fx_menu.addAction(act)
            if key == effects.NONE:
                fx_menu.addSeparator()
        fx = QToolButton()
        fx.setObjectName("ToolMenu")
        fx.setMenu(fx_menu)
        fx.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        fx.setToolTip("אפקט לכל התמונות – בכרטיסים, בתצוגה המקדימה ובהדפסה.\n"
                      "(AI) = לפי זיהוי הפנים: עור חלק, או רקע מטושטש מאחורי האנשים")
        self.effects_btn = fx
        self._label_effect()
        return [btn, fx]

    def _build_one_click_menu(self) -> None:
        self._one_click_state: dict | None = None        # running: waiting for the people to be counted
        r = self._recipe()
        menu = QMenu(self)
        menu.addSection("מה לעשות:")
        self._one_click_acts = {}
        for key, text in (("people", "🙂  עותקים לפי מספר האנשים"), ("center", "🎯  מרכוז על האנשים"),
                          ("enhance", "✨  שיפור להדפסה"),
                          ("fill", "▦  השלמת מקומות פנויים בדף האחרון")):
            act = QAction(text, self, checkable=True)
            act.setChecked(bool(r.get(key)))
            act.toggled.connect(lambda on, k=key: self._set_recipe(k, on))
            menu.addAction(act)
            self._one_click_acts[key] = act
        menu.addSection("ובסוף:")
        group = QActionGroup(self)
        for key, text in ONE_CLICK_ACTIONS:
            act = QAction(text, self, checkable=True)
            act.setChecked(r.get("action") == key)
            act.triggered.connect(lambda _=False, k=key: self._set_recipe("action", k))
            group.addAction(act)
            menu.addAction(act)
        self.one_click_btn.setMenu(menu)
        self.one_click_btn.clicked.connect(self._one_click)
        self._label_one_click()

    # ================================================================ people
    def _toggle_people(self, on: bool) -> None:
        self.settings["people_copies"] = on
        self.persist_settings("people copies")
        if on:
            n = self._apply_people_all()
            self.toast.show_message("🙂 עותקים לפי מספר האנשים בכל תמונה" + (f" – עודכנו {n} תמונות" if n else ""),
                                    "info", 3500)
        self._refresh_preview()          # the faces are found while the cards render

    def _toggle_center(self, on: bool) -> None:
        self.settings["face_center"] = on
        self.persist_settings("face centre")
        self.statusBar().showMessage("🎯 החיתוך ממורכז על האנשים" if on else "החיתוך ממורכז על אמצע התמונה", 3000)
        self._refresh_preview()

    def _set_people_max(self, n: int) -> None:
        self.settings["people_max"] = int(n)
        self.persist_settings("people max")
        if self.settings.get("people_copies"):
            self._apply_people_all()

    def _can_change_copies(self, item_id: str) -> bool:
        item = self.queue.get(item_id)
        return item is not None and not item.in_flight and item.ever_printed == 0

    def _people_seen(self, item_id: str) -> None:
        """A card's thumbnail arrived – its faces were looked at (if the pipeline uses them)."""
        item, card = self.queue.get(item_id), self.grid.cards.get(item_id)
        if item is None or card is None:
            return
        found = faces.cached(item.path)
        card.set_people(faces.people_count(found) if found is not None else None)
        if found is not None and self.settings.get("people_copies"):
            self._apply_people(item_id)

    def _apply_people(self, item_id: str, force: bool = False) -> bool:
        """copies = people in the photo (at most people_max). Not on cards changed by hand (unless force),
        printed / printing photos, or photos with nobody in them."""
        card, item = self.grid.cards.get(item_id), self.queue.get(item_id)
        if card is None or item is None or not self._can_change_copies(item_id):
            return False
        if card.manual_copies and not force:
            return False
        found = faces.cached(item.path)
        n = faces.people_count(found) if found is not None else 0
        if not n:
            return False
        if force:
            card.manual_copies = False
        copies = faces.copies_for_people(n, card.copies(), int(self.settings.get("people_max") or 10))
        if copies == card.copies():
            return False
        card.set_copies(copies, emit=True)
        return True

    def _apply_people_all(self, force: bool = False) -> int:
        changed = sum(self._apply_people(i, force) for i in list(self.grid.order))
        if force:
            self.toast.show_message(f"🙂 עודכנו {changed} תמונות לפי מספר האנשים", "info", 3000)
        return changed

    def _uncounted(self) -> list[str]:
        """Photos whose copies may still change and whose people were not counted yet."""
        failed = getattr(self, "_thumb_failed", set())
        return [i for i in self.grid.order
                if self._can_change_copies(i) and i not in failed
                and faces.cached(self.queue.items[i].path) is None]

    # ================================================================ effects
    def _set_effect(self, key: str) -> None:
        self.settings["effect"] = key
        self.persist_settings("effect")
        self._label_effect()
        self.statusBar().showMessage(f"🎭 {effects.label(key)}", 3000)
        self._refresh_preview()

    def _label_effect(self) -> None:
        key = self.settings.get("effect") or effects.NONE
        self.effects_btn.setText("🎭  אפקטים" if key == effects.NONE else f"🎭  {effects.short_label(key)}")
        for act in self._effect_group.actions():
            act.setChecked(act.data() == key)

    # ================================================================ ⚡ one click
    def _recipe(self) -> dict:
        r = dict(ONE_CLICK_DEFAULT)
        r.update(self.settings.get("one_click") or {})
        return r

    def _set_recipe(self, key: str, value) -> None:
        r = self._recipe()
        r[key] = value
        self.settings["one_click"] = r
        self.persist_settings("one click")
        self._label_one_click()

    def _label_one_click(self) -> None:
        r = self._recipe()
        steps = [t for k, t in (("people", "עותקים לפי אנשים"), ("center", "מרכוז"), ("enhance", "שיפור"),
                                ("fill", "השלמת הדף האחרון")) if r.get(k)]
        end = dict(ONE_CLICK_ACTIONS).get(r.get("action"), "")
        self.one_click_btn.setToolTip("בלחיצה אחת: " + " → ".join(steps + [end]) +
                                      "\nבחץ שבצד: בוחרים מה לעשות")

    def _one_click(self) -> None:
        if self._one_click_state:
            return                                           # already running
        if self._view != "magnets":
            self.enlarge_btn.setChecked(False)
        if not self.grid.order:
            self.toast.show_message("העלו תמונות קודם (📂 העלאת תמונות)", "info")
            return
        r = self._recipe()
        if r.get("center") and self.center_act.isEnabled() and not self.center_act.isChecked():
            self.center_act.setChecked(True)
        if r.get("enhance") and not self.enhance_act.isChecked():
            self.enhance_act.setChecked(True)
        people = bool(r.get("people")) and faces.available()
        if people and not self.people_act.isChecked():
            self.people_act.setChecked(True)
        log.info("One click: %s", r)
        self._one_click_state = {"recipe": r, "people": people, "deadline": time.monotonic() + ONE_CLICK_WAIT_S}
        self.one_click_btn.setEnabled(False)
        self._one_click_step()

    def _one_click_step(self) -> None:
        st = self._one_click_state
        if st is None:
            return
        r = st["recipe"]
        if st["people"]:
            pending = self._uncounted()
            if pending and time.monotonic() < st["deadline"]:
                total = sum(1 for i in self.grid.order if self._can_change_copies(i))
                self.statusBar().showMessage(f"⚡ סופר אנשים בתמונות… {total - len(pending)}/{total}")
                QTimer.singleShot(250, self._one_click_step)
                return
            if pending:
                log.warning("One click: %d photos not counted in time", len(pending))
                self.toast.show_message(f"{len(pending)} תמונות לא נספרו בזמן – נשארו עם הכמות שלהן", "info", 4000)
            self._apply_people_all()
        added = self._fill_last_sheet() if r.get("fill") else 0
        self._one_click_state = None
        self.one_click_btn.setEnabled(True)
        self.statusBar().showMessage("⚡ מוכן" + (f" – נוספו {added} עותקים להשלמת הדף" if added else ""), 4000)
        self._print_all(action=r.get("action") or "preview")

    def _fill_last_sheet(self) -> int:
        """Sheet mode: add copies until the last sheet is full – one more of the photos with the most people
        first. → copies added."""
        if self.mode_box.currentData() != PrintMode.SHEET.value:
            return 0
        rows, cols = self._layouts["magnets"]
        per = max(1, rows * cols)
        total = self.grid.total_copies()
        free = (-total) % per
        cands = [i for i in self.grid.order if self.grid.cards[i].copies() > 0 and self._can_change_copies(i)]
        if not total or not free or not cands:
            return 0
        order = {i: n for n, i in enumerate(self.grid.order)}
        cands.sort(key=lambda i: (-(self.grid.cards[i].people_count() or 0), order[i]))
        for k in range(free):
            card = self.grid.cards[cands[k % len(cands)]]
            card.set_copies(card.copies() + 1, emit=True)
        return free
