# MagnetStudio

> מסמך העבודה הראשי לכל סוכן AI ומפתח (Claude, Codex, Cursor, Gemini…). `AGENTS.md` מפנה לכאן.
> **בסוף כל עבודה:** לעדכן "סטטוס ומה הלאה" למטה + רשומה ב-[docs/JOURNAL.md](docs/JOURNAL.md).
> ארכיטקטורה ואלגוריתמים: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## מה זה
אפליקציית דסקטופ (Windows & macOS) להכנת תמונות מגנטים מאירועים: הלבשת מסגרות/תבניות על תמונות,
שיפור להדפסה והדפסה. בעלים: שחר לוי גונן (Gpzboy). ריפו פרטי: `gpzboy-creator/magnet-studio`.

## דרישות עיקריות
- **פלטפורמות:** Windows ו-macOS (Python 3.10+ + PyQt6). פיתוח/בדיקות גם על Linux (offscreen).
- **גדלים (ס"מ) ב-300 DPI:**
  | גודל | פיקסלים |
  |------|---------|
  | 7.5x10 | 886 x 1181 |
  | 10x10 | 1181 x 1181 |
  | 15x20 | 1772 x 2362 |
  | 5x15 סטריפ | 591 x 1772 |
- **מצבי הדפסה:**
  0. **דף מגנטים (ברירת מחדל)** – דף 15x20 (6x8", Mitsubishi CP-D80DW) בשורות × עמודות (7.5x10 → 2×2),
     שוליים במ"מ, סימוני חיתוך; תמונות לאורך ולרוחב באותו דף. `core/layout.py › build_grid_sheets`.
  1. **מדפסת טרמית** – תמונה אחת לכל הדפסה, בגודל המגנט המדויק.
  2. **פריסת A4** – כמה מגנטים על A4 (2480x3508 ב-300 DPI) עם קווי חיתוך.
     - **Auto-Orientation:** `core/layout.py` בודק כיוון מקורי מול סיבוב 90° ובוחר את המקסימום
       (7.5x10 → 6 לדף, 2x3 מסובב; 10x10 → 4; 15x20 → 1). גריד ממורכז, קווי חיתוך אפורים בהירים.
     - ברירת מחדל: שוליים 0.3 ס"מ, רווח 0.2 ס"מ (גדול יותר → 7.5x10 יורד ל-4 לדף).
  - "שמירה לקובץ PDF (בדיקה)" זמין תמיד – לפיתוח בלי מדפסת.
- **תיקייה במעקב (Hot Folder, watchdog):** תמונות חדשות מעובדות ומודפסות אוטומטית (באירועים).
- **תבניות (JSON):** חלונות תמונה (גם סטריפ 3-4), טקסט חי בעברית (RTL), גרפיקה PNG. עורך ויזואלי.
- **סגנון מגנטים ישראלי (ברירת מחדל במחולל):** חלון תמונה שקוף (alpha 0) · סרגל תחתון עם שמות + סמל
  (לב / טבעות / זר) + תאריך כפי שהוקלד · קרדיט צלם אנכי בשוליים הימניים (`CreditLayer`) · עיטורי פינות
  (ענפי זית / צבעי מים) שחופפים מעט את שולי התמונה.
- **זוג כיווניות:** כל מסגרת לתמונה בודדת נוצרת כ-`TemplatePair` (portrait + landscape) בקובץ JSON אחד;
  `render_magnet` / הדפסה בוחרים אוטומטית לפי כיוון התמונה מהמצלמה (אחרי סיבוב EXIF).
  **מסגרות PNG** (`core/frame_pairs`): הכיוון נקבע לפי גודל הקובץ (לא לפי הכפתור שדרכו נטען); כל תמונה מקבלת את המסגרת
  של הכיוון שלה; אין מסגרת לכיוון הזה → המגנט מקבל את צורת המסגרת שיש והתמונה נחתכת (לא מותחים מסגרת). בחירה / העלאה
  מוצאת את אותו עיצוב בכיוון השני לפי שם (portrait/landscape, אורך/רוחב, _P/_L, 7.5x10/10x7.5, tall/wide…) – גם ליד
  הקובץ המקורי (מועתק פנימה). הגדרות: `frame` = המוצגת ברשימה, `frame_landscape` = המסגרת השנייה בזוג (שם ישן).
- **מחולל מסגרות AI:** תיאור חופשי בעברית → תבנית. Gemini Structured Output (סכמת Pydantic `FrameDesign`),
  רקע אמנותי ממודל תמונה של Gemini עם Alpha Hole Punch, ו-Fallback דטרמיניסטי מלא באופליין.
- **גופנים:** מצורפים Heebo, Assistant, Rubik (Regular+Bold) ו-Varela Round – SIL OFL
  (`magnetstudio/assets/fonts/`, רישיונות ב-`licenses/`). גופני משתמש בתיקיית הנתונים שלו.
- **Fast AI Enhancer:** LUT מקומי (הרמת צללים + רוויה ל-Dye-Sub). סגנונות ענן Gemini אופציונליים עם Fallback.
- **כלים חכמים (1.0.0b2):** זיהוי פנים (YuNet, OpenCV, אופליין) → **🙂 עותקים לפי מספר האנשים** בכל תמונה (עד מקסימום;
  כרטיס ששונה ידנית / שהודפס לא משתנה) + **מרכוז החיתוך על האנשים** (ברירת מחדל) · **🎭 אפקטים** (10, שניים מהם AI לפי
  הפנים) · **⚡ הכן הכול בלחיצה אחת** (ספירה → מרכוז → שיפור → השלמת הדף האחרון → הדפסה / תצוגה מקדימה / JPEG).

## מבנה הפרויקט
```
pyproject.toml          חבילה, תלויות ([ai] אופציונלי, [dev] לבדיקות/בנייה), pytest
AGENTS.md               כניסה לסוכנים אחרים → מפנה לכאן
docs/                   ARCHITECTURE.md · JOURNAL.md (יומן) · FIELD-TEST.md (רשימת בדיקת שטח) · screenshots/ · history/
run.bat / run.command / run.sh   הרצה מהריפו בלי התקנה (.venv מקומית)
launcher/               MagnetStudio.bat / .command – מפעיל שמוריד את ה-build האחרון מהשחרור ומפעיל
.devcontainer/          Codespaces: התוכנה בענן בלשונית דפדפן (live.py, setup.sh, start.sh, LIVE.md)
packaging/              magnetstudio.spec + build.py (PyInstaller) + launcher.py + ensure_env.py
                        installer.iss (Inno Setup – התקנה ל-Windows) · icons/ + make_icon.py (האייקון) ·
                        constraints.txt (גרסאות הספריות הנעולות – מה שהבדיקות עברו איתו)
tools/stress_test.py    מבחן עומס: מהירות, זיכרון, דליפות, קפיאות UI (גם --old-pc) – PASS/FAIL מול מחשב ישן
tools/soak_test.py      יום אירוע מכווץ (Hot Folder + הכול ביחד): כל תמונה בדיוק פעם אחת, זיכרון/threads/קבצים/קפיאות
magnetstudio/
  __init__.py           __version__ + טעינת FriBiDi (לפני Pillow)
  _native.py            FriBiDi מצורף → libraqm של Pillow פעיל ב-Windows/Mac (ניקוד עברי במקום הנכון)
  __main__.py / app.py  נקודת כניסה: לוג, hooks, מיגרציה, keychain, גופנים, theme, חלון, SIGINT/SIGTERM
  paths.py              כל מיקום קובץ: משאבים מצורפים (לקריאה) מול תיקיות משתמש (platformdirs)
  core/                 Python טהור – בלי Qt
    sizes.py            גדלים והמרות ס"מ↔פיקסלים
    image_processor.py  load_image(path, min_size) – EXIF, פענוח JPEG מוקטן (≥2× ההדפסה); חיתוך לגודל היעד
    memory.py           tune_allocator() בהפעלה + release_free_memory() אחרי עבודה (Linux; no-op ב-Windows/Mac)
    framer.py           render_magnet: חיתוך → שיפור → מסגרת PNG / תבנית JSON
    frame_pairs.py      מסגרת אורך / רוחב אוטומטית: כיוון לפי הקובץ, בחירה לפי כיוון התמונה, בלי מתיחה, find_partner לפי שם
    templates.py        מודל תבנית, JSON, רינדור Pillow
    fonts.py            רישום גופנים: סריקה, מיפוי משפחה→קובץ ל-Pillow, הורדת חבילת ברירת מחדל
    ai_enhancer.py      LUT מקומי + Gemini (enhance_local / enhance_cloud / enhance)
    faces.py            זיהוי פנים (YuNet): detect, faces_for (cache לפי קובץ), people_count (בלי פנים ברקע), fit (חיתוך
                        ממורכז על האנשים; בלי פנים = ImageOps.fit בדיוק), warm_up (טעינת OpenCV ברקע בהפעלה)
    effects.py          אפקטים (EFFECTS: מפתח → שם בעברית, פונקציה); soft_skin / portrait לפי הפנים
    layout.py           פריסת A4 (best-fit)
    print_jobs.py       PrintJob (iter_pages – בנייה בזרם על כמה ליבות, skipped, sent_owners), PageStream, PageFile
    watcher.py          מעקב תיקייה (watchdog): created + moved, כל קובץ פעם אחת, מחכה שהתמונה שלמה; סריקה כל 10ש'
                        (התראות שאבדו), הפעלה מחדש של watcher מת, on_status כשהתיקייה לא זמינה
    print_history.py    מה הודפס בעבר (גם בין הפעלות): נתיב+גודל+זמן שינוי → מגנטים / הגדלות
    settings.py         הגדרות: שמירה אטומית, טעינה בטוחה
    secrets.py          מפתח Gemini ב-keychain (keyring) + Fallback
    migrate.py          העתקה חד-פעמית מהמבנה הישן (config/, assets/ בתוך הריפו)
    applog.py           לוג מתחלף + hooks לחריגות
    support.py          "📦 קובץ לתמיכה": ZIP עם לוגים, הגדרות (בלי מפתחות), גרסאות, מדפסות
  generator/            מחולל מסגרות (בלי Qt): parse · colors · layout · styles · ornaments · presets · ai · pipeline
  services/             Qt בלי widgets
    print_queue.py      PrintQueueController + Stage + QueueItem – כל מצב התור
    printer.py          זיהוי מדפסות, PrintWorker (QThread), QPainter→QPrinter, Dry Run ל-PDF
    thumbnails.py       רינדור תמונות ממוזערות ברקע (generation, נסגר כשאין עבודה)
    page_builder.py     בניית דפי הדפסה ברקע לתצוגה מקדימה / JPEG (דף → כרטיסים)
    generator_worker.py, fonts_qt.py
  ui/                   PyQt6 widgets בלבד
    main_window.py      חלון ראשי בסגנון MagnetOti: רשת תמונות + תור חי + הלוגיקה של פאנל ההדפסה; בונה PrintJob
    enlargements.py     EnlargementsMixin – הלוגיקה של מסך ההגדלות (חלק מ-MainWindow)
    frame_choice.py     FrameChoiceMixin – בחירת מסגרת: רשימה, העלאת PNG, זוג אורך/רוחב אוטומטי, כפתורי הצ'יפים
    smart_tools.py      SmartToolsMixin – 🙂 עותקים לפי אנשים, 🎭 אפקטים, ⚡ לחיצה אחת (המתכון נשמר ב-settings["one_click"])
    flow_layout.py      FlowLayout – שורות הכלים נשברות לשורה שנייה במסך צר (RTL) במקום להרחיב את החלון
    print_guards.py     PrintGuardsMixin – תאריך אירוע, סימוני "הודפס" + היסטוריה, שאלת הדפסה חוזרת (חלק מ-MainWindow)
    components/print_panel.py  PrintPanel – ווידג'טים של פאנל ההדפסה (אותות; החלון מחזיק את הלוגיקה)
    theme.py            ערכות בהירה/כהה (set_mode: auto/light/dark), ThemeColors, QSS, RTL גלובלי
    widgets.py          ltr(), fit_thumb(), pil_to_pixmap()
    components/photo_grid.py   PhotoGrid + PhotoCard (מגנט מוגמר, ☆, תג, − n +)
    components/enlarge_view.py EnlargeView – מסך "הגדלות" (תמונות בכוכב: גודל, מסגרת כן/לא, שוליים, התחל מ1/0, איפוס)
    components/queue_panel.py  QueuePanel (התור החי, "⚡ תור חי") + QueueCardWidget + ReprintGuard
    print_preview.py    "בחר דפים…": נפתח מיד, דפים מגיעים תוך כדי בנייה (add_page); סימון, הקלדת דפים, זום, הדפסה / JPEG
    event_date_dialog.py  "מה תאריך האירוע?" – לפני הלבשת מסגרת (תצוגת המסגרת עם התאריך; PNG – אישור ידני)
    designer.py, frame_generator_dialog.py, settings_dialog.py, toast.py
  assets/               לקריאה בלבד: fonts/, templates/ (sample_*), ui/ (SVG), models/ (YuNet, MIT – זיהוי פנים),
                        libs/ (FriBiDi 1.0.16, LGPL – נבנה ב-.github/workflows/fribidi.yml; לא לערוך ידנית)
tests/                  pytest; conftest מבודד (תיקיית בית זמנית + keyring בזיכרון)
```

## מוסכמות
- **MainWindow = מחלקה אחת בכמה קבצים:** `class MainWindow(EnlargementsMixin, PrintGuardsMixin, FrameChoiceMixin, SmartToolsMixin, QMainWindow)` – אותו
  אובייקט ואותו מצב; נושא חדש וגדול → mixin חדש ב-`ui/`, לא להגדיל את `main_window.py`.
- **פונקציות גופנים רק מ-`core/fonts`** (לא דרך `core/templates` – אין שם ייצוא חוזר).
- **שכבות:** `core/` ו-`generator/` לא מייבאים Qt (בדיקה אוכפת). `services/` – Qt בלי `QtWidgets`.
  `ui/` רק מציג ומבקש פעולות. אף שכבה לא מייבאת מ-`ui/`.
- **נתיבים:** רק דרך `magnetstudio/paths.py`. לעולם לא לכתוב לתוך `magnetstudio/` (במחשב מותקן זה
  Program Files / .app – לא כתיב, ועדכון מוחק). תבניות משתמש → `paths.user_templates_dir()`.
- **סודות:** מפתח API רק דרך `core/secrets.py` (`get_api_key`, `store_api_key`) – לא ב-settings.json.
- **תור הדפסה:** כל שינוי מצב דרך `PrintQueueController` (`window.queue`). לא להחזיק מצב תור בחלון.
  `Stage`: INCOMING → QUEUED → ENHANCING → COMPOSING → SPOOLING → PRINTED / FAILED.
  תג בכרטיסייה: QUEUED אחרי הדפסה קודמת מוצג "בהדפסה" (SPOOLING).
- כל חישובי הגודל דרך `core/sizes.py` – לא לכתוב מספרי פיקסלים בקוד.
- כל העיבוד ב-300 DPI; שמירה עם `dpi=(300, 300)`.
- **Gamma** (ניהול צבע) חל על הדפים הגמורים ב-`build_pages` (`layout_opts["gamma"]`) – אותם דפים למדפסת, לתצוגה
  המקדימה ול-JPEG. לא על התמונות הממוזערות. "זכור את הבחירה שלי" כבוי → מתחיל מ-1.00.
- **הגדלות:** `PrintJob(kind="enlarge")` – בלי tag (לא נוגע בכרטיסי המגנטים בתור), מזהים ב-`meta["ids"]`,
  לא נספר במונה המגנטים (רק בדפים/עלות). גדלים: `sizes.ENLARGE_SIZES` (+ `PHOTO_SIZES` 10x15, 13x18).
  הגדלה עם מסגרת (`meta["framed"][i]`): `framer.render_enlargement` מגדיל את המגנט הממוסגר כולו באותו יחס וממרכז על
  דף לבן – לא למתוח מסגרת PNG ליחס אחר.
- סדר עיבוד: טעינה → (פנים) → חיתוך לגודל הדפסה → שיפור (enhancer) → מחוונים → אפקט → מסגרת/תבנית.
- **PhotoPipeline** (`framer.make_enhance_filter(settings)`): הפרמטר `photo_filter` הוא אובייקט אחד שנושא את כל מה שנעשה לתמונה
  (שיפור, מחוונים, אפקט) **וגם** איך היא נחתכת (`center_faces` / `detect_faces`) – כך אותה הגדרה מגיעה לכרטיסים, לתצוגה,
  להדפסה ולהגדלות בלי פרמטרים חדשים. פנים: `faces.attach` אחרי הטעינה שם `img.info["faces"]`; כל חיתוך דרך `faces.fit`
  (לא `ImageOps.fit`) – הפנים עוברים לתמונה החתוכה בשביל האפקטים. מיקום פנים נשמר מנורמל (0…1) – אותה תוצאה בתמונה
  הממוזערת ובהדפסה. גלאי אחד משותף (נעילה) על קנבס קבוע 800² – OpenCV שומר buffer לכל גודל קלט (+150MB בלי זה).
- **ספירת אנשים** מגיעה עם התמונה הממוזערת (`_on_thumb` → `_people_seen` קורא `faces.cached` – בלי גישה לדיסק).
  `PhotoCard.manual_copies` = המשתמש לחץ − / + → "לפי אנשים" לא נוגע בכרטיס (רק "קבע עכשיו לכל התמונות").
- **ביצועים (מחשב ישן):** תמונות נטענות רק דרך `load_image(path, min_size)` – עם `min_size` (גודל ההדפסה) JPEG מפוענח
  מוקטן; להדפסה oversample=2 (אותה איכות), לתצוגה 1. אין פענוח תמונות ב-GUI thread (גם לא לכרטיס) – רק ב-
  `ThumbnailRenderer`. תמונות ממוזערות בגודל המוצג (`PhotoGrid.thumb_px`). "בחר דפים" – דפים בדיסק (`PageFile`,
  `job.scratch_dir`, נמחק בסוף) והחלון שלו נפתח לפני שהדפים מוכנים. Event filter ברמת האפליקציה – רק כשהתור החי פתוח. אחרי שינוי שנוגע במהירות/זיכרון:
  `python tools/stress_test.py` (+ `--old-pc` ב-Linux).
- **הדפסה מוקדמת וספירה:** במדפסת אמיתית כל דף = עבודת הדפסה (`printer.SPLIT_PRINTER_JOBS`). "בחר דפים" → "הדפס" יוצא מיד
  (`PageStream`; הבנייה עד הדף האחרון שנבחר). נספר רק מה שיצא: `job.sent_owners`/`sent_pages` (ה-Worker); עבודה שנעצרה
  באמצע → `queue.job_partial` → `_on_partial` (סימון, מונה, היסטוריה). Fake workers בבדיקות משאירים `sent_owners=None`.
- **רינדור על כמה ליבות:** `PrintJob._rendered` / `ThumbnailRenderer` – `render_threads()` (עד 4, `MAGNETSTUDIO_RENDER_THREADS`).
  מה שרץ ב-`_render_one` חייב להיות thread-safe (Pillow לתמונות נפרדות כן; טקסט FreeType רץ תחת ה-GIL).
- **עבודה רציפה:** דיאלוג עם החלון כהורה → `deleteLater()` אחרי `exec()` (אחרת נשאר עד סגירת התוכנה). כרטיסי התור החי
  נבנים רק כשהוא פתוח (`build_pending`; מידע לכרטיס – `set_card_info`). ב-`PhotoGrid` – `SetMinimumSize` (בלי "סערת resize").
  אחרי שינוי בזרימות האירוע: `python tools/soak_test.py`.
- **תמונה שלא נקראת באצווה** (פגומה / חתוכה / חסרה) – מדולגת (`PrintJob.skipped`), השאר מודפסות; הכרטיס FAILED עם סיבה,
  לא נספר ולא נרשם בהיסטוריה. תמונה בודדת שנכשלת – העבודה נכשלת.
- תבנית – שכבות: רקע → שכבות z<0 → חלונות תמונה (שקופים) → שכבות z≥0 → קרדיט צלם
  (תמיד עליון; מסובב ב-transpose מדויק, בלי resampling).
- JSON: `load_frame` / `save_frame` לתבנית בודדת או לזוג; `load_template` על זוג מחזיר גרסה אחת.
  גרפיקה מ-`_generated/` תמיד מועתקת ל-`<שם>_assets/` בשמירה.
- טקסט הקרדיט: הגדרה `photographer_credit` (ברירת מחדל: "שחר לוי גונן | 0525860073").
- שוליים בטוחים (≥3 מ"מ) נשמרים גם בתחתית הסרגל; צבע תאריך ושמות בניגודיות ≥ 4.5:1.
- **PIL → Qt רק דרך `widgets.pil_to_pixmap` / `thumbnails.to_qimage`.** לא `ImageQt` – Qt עלול להצביע על זיכרון
  ששוחרר (קריסת access violation ב-Windows).
- טקסט: גודל בפיקסלים של הקנבס. העורך מציג טקסט ברינדור Pillow עצמו – WYSIWYG.
- עברית: libraqm של Pillow (ב-Windows/Mac בזכות FriBiDi המצורף – `_native.enable_raqm()` רץ ב-`magnetstudio/__init__`
  לפני כל ייבוא של PIL.ImageFont), אחרת python-bidi. הלוג בהפעלה כותב "Hebrew shaping: raqm/basic".
  לעדכון FriBiDi: להריץ את ה-workflow "FriBiDi binaries" (בונה, מאמת מול Pillow ומכניס ל-assets/libs).
- כל גישה לגופנים דרך `core/fonts.py` (`get_font`, `resolve_font_path`) – לא `ImageFont.truetype` ישירות.
  רישום ל-Qt: `services/fonts_qt.register_qt_fonts()`.
- `render_text_layer` מרפד לפי גבולות הדיו האמיתיים ומחזיר `info["offset"]`; מי שממקם טקסט חייב
  להוסיף את ה-offset.
- **מראה:** MagnetOti הוא הרפרנס (docs/REFERENCE-MAGNETOTI.md). ערכה בהירה כברירת מחדל; `theme.set_mode` רץ
  לפני ייבוא/בניית widgets (חלק מהרכיבים קוראים צבעים בזמן import).
- UI: צבעים רק מ-`ThemeColors` (ui/theme.py). סגנון לפי property `class` או objectName;
  אחרי שינוי property → `theme.repolish`. חיצים: SVG ב-`assets/ui/`.
- RTL: `apply_theme` קובע `app.setLayoutDirection(RightToLeft)`. רצף LTR בתוך עברית ("+1", "×3")
  עוטפים ב-`widgets.ltr()`.
- מקלדת בתור (eventFilter ברמת האפליקציה ב-MainWindow, לא כשמקלידים בשדה טקסט/מספר):
  ↑/↓ בחירה · רווח מדפיס את הנבחרת וממשיך לבאה · תמונה שכבר הודפסה דורשת רווח כפול תוך 1.5 ש'
  (`ReprintGuard`) – Esc/↑/↓ מבטלים · כפתור "הדפס" בעכבר/מגע מדפיס מיד. כפתורי הכרטיסייה NoFocus.
  רווח מוחזק (auto-repeat) לא נחשב לחיצה כפולה. תמונה שכבר בתור לא נשלחת שוב ברווח.
- עבודה ארוכה (הדפסה, שיפור ענן, מחולל AI) – תמיד ב-QThread, אף פעם לא ב-GUI thread.
- **הדפסה בזרם:** `PrintJob.iter_pages()` בונה דף-דף; ה-Worker מדפיס תוך כדי (לא לבנות רשימת כל המגנטים).
  "הדפס" נעול 1.5 ש' / בזמן בניית דפים (לחיצה כפולה). המקלדת (רווח) מדפיסה רק כשהתור החי פתוח.
  Hot Folder "דף מלא" אוסף רק תמונות שלא הודפסו מעולם (`ever_printed == 0`) – הכמויות נשארות בכרטיסים.
- **הודפס / הדפסה חוזרת:** כל הדפסה מוצלחת נרשמת ב-`PrintHistory` (`_record_history`). כרטיס מודפס = `set_printed`
  (מסגרת ירוקה) + "✓ הודפס". "הדפס" עם מודפסים → `_ask_reprint` (חדשות / הכול / ביטול). תמונה שכבר בתור/בהדפסה
  לא נשלחת שוב: `_batch_job` מדלג + `queue.submit(..., allow_duplicate=False)`.
- **תאריך אירוע:** `_ensure_event_date(frame)` לפני כל הלבשת מסגרת / הדפסה עם מסגרת / Hot Folder אוטומטי – פעם בסשן.
  שורת תאריך בתבנית: `TextLayer.role="date"` (המחולל מסמן) או טקסט בפורמט תאריך; `with_event_date` ברינדור.
  בבדיקות: `_window()` עונה אוטומטית ל-`_ask_reprint` / `_ask_event_date` (דיאלוג מודאלי חוסם בדיקה).
- הגדרות: לשמור רק דרך `MainWindow.persist_settings(reason)` – אחרי כל הדפסה, שינוי מסגרת,
  Hot Folder, מתג שיפור, דיאלוג הגדרות וסגירה. `save_settings` אטומי ולא זורק.
- לוג: `log = logging.getLogger(__name__)` בכל מודול; שגיאה לא צפויה → `log.exception(...)`.
  1MB × 6 קבצים. כפתורי "פתח תיקיית לוגים" ו"תיקיית תבניות וגופנים" בהגדרות.
- כל קריאת ענן חייבת Fallback מקומי; האפליקציה עובדת מלא באופליין באירוע.
- Imagen הושבת ב-17.8.2026 – רקעים נוצרים במודל תמונה של Gemini (`gemini_art_model` בהגדרות).
- פלט AI עובר תמיד `design_to_template` (הידוק לשוליים בטוחים, ניגודיות, טקסט לא על חלון תמונה).
- **בדיקות:** לעולם לא לגעת בהגדרות/לוג/keychain אמיתיים – conftest נותן `MAGNETSTUDIO_HOME` זמני
  ו-keyring בזיכרון לכל בדיקה. חלון שנוצר בבדיקה נסגר ב-`close()` (לא `hide()` – ה-eventFilter נשאר).
  `QApplication.instance() or QApplication(...)` – אף פעם לא שני QApplication.
- **Git:** commit לכל שלב לוגי, הודעה באנגלית (שורת סיכום + נקודות). הבדיקות חייבות לעבור לפני commit.
- **גרסאות ספריות נעולות:** `packaging/constraints.txt` – CI (בנייה + בדיקות) ו-`ensure_env.py` מתקינים רק אותן. לעדכן
  ספרייה = לשנות שם ולתת ל-CI להחליט. `pip install -e ".[ai,dev]" -c packaging/constraints.txt`.
- **גרסה ושחרור:** `magnetstudio.__version__` (PEP 440, למשל `1.0.0b1`) → exe Properties, "Apps & features", DMG.
  כל push ל-main → "latest" (מתקין + DMG + zip). גרסה קבועה לבדיקה: `git tag v<ver> && git push origin v<ver>` → דף
  שחרור משלה. ה-CI מתקין את ה-Setup על Windows נקי, מריץ, ומסיר (נתוני משתמש נשארים) – לפני כל פרסום.
  ⚠️ מתוך סשן של Claude אי אפשר לדחוף tag (403 מהמדיניות) – tag יוצר שחר (git מקומי, או GitHub › Releases ›
  Draft a new release › tag חדש על main).

## הרצה, בדיקות, בנייה
**הרצה ישירות מהריפו (בלי התקנה):** לחיצה כפולה על `run.bat` (Windows) / `run.command` (Mac) / `./run.sh` (Linux).
בפעם הראשונה נוצרת `.venv` בתוך הריפו (uv אם קיים, אחרת Python 3.10+); `packaging/ensure_env.py` מתקין מחדש
רק כש-`pyproject.toml` משתנה. `MAGNETSTUDIO_EXIT_AFTER_MS` סוגר את האפליקציה אוטומטית (בדיקת CI של הסקריפטים).
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[ai,dev]"
python -m magnetstudio                                  # או: magnetstudio
pytest                                                  # ~45 ש', offscreen, תיקיות זמניות
pytest tests/test_print_queue.py -q                     # קובץ בודד
python packaging/build.py                               # → dist/MagnetStudio/ (PyInstaller)
```
משתני סביבה: `MAGNETSTUDIO_HOME` (כל נתוני המשתמש בתיקייה אחת) · `MAGNETSTUDIO_SETTINGS` ·
`MAGNETSTUDIO_LOG_DIR` · `GEMINI_API_KEY` · `QT_QPA_PLATFORM=offscreen` (בלי מסך) ·
`MAGNETSTUDIO_NO_SYSTEM_PRINTERS=1` (רק "שמירה ל-PDF"; הבדיקות תמיד – מדפסת ברירת מחדל ב-CI נתקעת על דיאלוג).

## סטטוס ומה הלאה (עודכן 20.12.2026)
**נעשה:** שלד, גדלים, פריסת A4, הדפסה (טרמי/A4/PDF), Hot Folder, תבניות + עורך + מחולל (אופליין + Gemini),
גופנים עבריים, Fast Enhancer, ממשק כהה, סגנון מגנטים ישראלי (אנכי+אופקי), הגנת הדפסה חוזרת.
**סקירת ארכיטקטורה – כל 6 השלבים הושלמו** (פירוט ביומן): שמירה מיידית + לוג · חבילה + pytest ·
פיצול המחולל · תיקיות משתמש + keychain + core בלי Qt + PyInstaller · PrintQueueController.
146 בדיקות עוברות (Linux; CI – Windows ו-Mac). גרסה **1.0.0b2** – לבדיקת שטח (ב-"latest" מ-16.12). הקוד בריפו הפרטי `gpzboy-creator/magnet-studio` (ענף `main`).
**הורדה (נבנית אוטומטית בכל push):** https://github.com/gpzboy-creator/magnet-studio/releases/tag/latest
**תצוגה חיה בדפדפן (בדיקת כל שינוי, בלי התקנה):** https://codespaces.new/gpzboy-creator/magnet-studio?quickstart=1
  (`.devcontainer/` – Xvfb + openbox + x11vnc + noVNC; `live.py` מושך מ-GitHub כל 20 ש' ומפעיל מחדש;
  לא להשתמש ב-QT_QPA_PLATFORM=vnc – צבעים הפוכים ומקלדת חלשה)
**מפעיל שמתעדכן לבד:** `launcher/MagnetStudio.bat` / `.command` – בודק עדכון, מוריד, מפעיל; מפתח GitHub לקריאה בלבד.
**הרצה מהריפו:** `run.bat` / `run.command` / `run.sh` (נבדק ב-Linux, וב-CI על Windows/Mac – עם Python ועם uv).

**לא נבדק במציאות:** מדפסת טרמית אמיתית (גודל נייר מותאם בדרייבר) · Gemini חי (שמות מודלים) ·
הרצה ובנייה על Windows/Mac (נבנה ונבדק רק על Linux) · מיגרציה מהתקנה ישנה אמיתית של שחר.

**מסך ראשי חדש (25.11):** בסגנון MagnetOti – רשת כרטיסים עם עותקים לכל תמונה, הדפסת דפי 15x20 (2×2), זוג מסגרות PNG,
מחוונים, מוני דפים/עלות, בהיר/כהה/אוטומטי, תור חי כפאנל אופציונלי.
**זרימת הדפסה (25.11):** הדפס → בניית דפים ברקע → תצוגה מקדימה עם בחירת דפים → הדפסה / JPEG · סיכום "מקומות פנויים" ·
"התחל מ1/מ0" · גודל מדיה מהדרייבר (158×206) · כמויות נשארות אחרי הדפסה. 41 בדיקות עוברות.

**1.12:** השחרור "latest" תוקן (נשאר בלי קובץ Windows אחרי שגיאת 500); ההעלאה ב-CI עם ניסיונות חוזרים.
~~הריפו ציבורי~~ – פרטי (נבדק 9.12).

**מ-MagnetOti (1.12):** מסך "★ הגדלות" (תמונות בכוכב, 7.5x10/10x15/13x18/15x20, עובי מסגרת, התחל מ1/0, איפוס, גרירה) ·
Gamma + "זכור את הבחירה שלי" · כפתור "⚙ מאפייני מדפסת" (Windows: printui /e). 48 בדיקות עוברות.
תוקנה קריסה אפשרית בתמונות הממוזערות ב-Windows (QImage מ-ImageQt זמני).

**הדפסה (1.12):** "🖨 הדפס" שולח את כל הדפים מיד · "☑ בחר דפים…" – תצוגה מקדימה עם תיבות סימון, סמן/נקה הכל,
והקלדת דפים (1,3,5-7). הגדלות גם עם מסגרת המגנט (לכולן / לכל כרטיס).
**סקירה שנייה (1.12):** 11 באגים תוקנו (ARCHITECTURE.md › סקירה שנייה) – בהם הדפסה כפולה ב-Hot Folder ובלחיצה
כפולה, רווח שהדפיס בלי תור חי, Hot Folder שפספס קבצים; הדפסה בזרם (זיכרון קבוע).
**נגד טעויות (1.12):** סימון ✓ להדפסות (גם מהפעלות קודמות) + שאלה לפני הדפסה חוזרת · תאריך אירוע לפני הלבשת מסגרת
(מחליף את שורת התאריך בתבנית) · תמונה שבדרך למדפסת לא נשלחת שוב.
**סקירה שלישית (1.12):** קוד מת הוסר (~170 שורות, כולל `enhancement_worker.py`), 3 באגים (שמירת תבנית מובנית לתוך
התוכנה, הדפסה מהתור החי בלי בדיקת תאריך, ספירה כפולה בהגדלות), `main_window.py` פוצל ל-mixins. 76 בדיקות.

**יציבות / מחשב ישן (1.12, לילה):** `tools/stress_test.py` + 10 תיקונים (ARCHITECTURE.md › ביצועים): הוספת תמונות בלי
קפיאה (119→2.4ms לתמונה), פענוח JPEG מוקטן (הדפסה פי ~1.6 מהר, רבע זיכרון, אותה איכות), "בחר דפים" בדיסק (75 דפים:
1.1GB→300MB), תמונה פגומה באצווה לא עוצרת הדפסה, תמונות 200MP, אין דליפות. 300 תמונות: שיא 474MB בהדפסה.

**תצוגה מקדימה חיה (1.12, לילה):** "בחר דפים…" נפתח מיד (0.07ש' במקום לחכות לכל הדפים) והדפים מופיעים כשהם מוכנים;
"הדפס" מוקדם מחכה רק לדפים שנבחרו, והבנייה נעצרת כשהחלון נסגר (`MainWindow._preview_live`). 88 בדיקות.

**הדפסה מוקדמת + יציבות ליום עבודה (2.12):** עבודה לכל דף (המדפסת מתחילה מיד), "בחר דפים" מדפיס תוך כדי בנייה,
ספירה לפי מה שיצא באמת, רינדור על כל הליבות (דף 0.85→0.59ש' ב-2 ליבות), soak test – 1,201 תמונות בדיוק פעם אחת;
תוקנו קפיאות שגדלו עם מספר התמונות, דיאלוגים שלא נמחקו, Hot Folder עם רשת ביטחון, עבודה ריקה, סגירה בזמן הדפסה.

**אורך / רוחב אוטומטי (2.12):** מסגרות PNG נבחרות לכל תמונה לפי הכיוון שלה וגודל הקובץ (גם כשנטענו "בכפתור הלא נכון"),
בן-הזוג בכיוון השני נמצא אוטומטית לפי השם, ובלי מתיחת מסגרת כשיש רק כיוון אחד. `ui/frame_choice.py` (mixin), 107 בדיקות.

**גרסה להתקנה – בדיקת שטח (9.12):** 1.0.0b1 · מתקין Windows (Inno Setup, בלי מנהל, עברית, קיצורי דרך, הסרה; שדרוג שומר
נתונים) + DMG ל-Mac · אייקון · ספריות נעולות · "📦 קובץ לתמיכה" · `docs/FIELD-TEST.md`. ה-CI בודק את המתקין עצמו.

**🆕 גרסה הבאה 1.0.0b2 – בענף `next` (11.12), עוד לא ב-main / "latest":** שחר ביקש (רשימת היכולות של MagnetOti):
החלת מסגרות אוטומטית · ספירת אנשים חכמה וכמות עותקים · מרכוז אוטומטי · עיצוב ועריכת מסגרות · סידור בדפים · ייצוא והדפסה ·
אפקטים AI · ממשק בעברית מלאה · כמה פעולות בלחיצה אחת. **חדש:** 🙂 עותקים לפי אנשים + 🎯 מרכוז (`core/faces.py`), 🎭 אפקטים
(`core/effects.py`), ⚡ לחיצה אחת (`ui/smart_tools.py`), עברית מלאה (Hot Folder → "תיקייה במעקב", גאמה, מסנני קבצים),
**תיקון:** החלון דרש ~1,670px רוחב (יצא ממסך של מחשב נייד) – שורות הכלים נשברות (`ui/flow_layout.py`), מינימום ~1,040.
**קיים כבר:** מסגרות אוטומטיות (זוג אורך/רוחב), עורך + מחולל, דפים 2×2, הדפסה/JPEG/PDF.
OpenCV (`opencv-python-headless` 4.13 – macOS 13+; 5.x דורש macOS 15) + numpy בתלויות; ה-CI בודק "Face detection: YuNet ready"
במתקין. ⚠ ב-`build.yml` ה-release רץ רק מ-main / tag – כדי לבדוק ענף: Actions › Build app › Run workflow על `next`.
CI של הענף ירוק (Windows: מתקין + בדיקות; Mac: DMG + בדיקות). **לפני מיזוג ל-main:** לשאול את שחר (מיזוג = "latest"
מתחלף, באמצע בדיקת השטח של b1). אחרי מיזוג: לעדכן את `docs/FIELD-TEST.md` בבדיקות ל-🙂 / 🎭 / ⚡.
**16.12:** שחר לא מצא את ה-Artifacts → אישר לפרסם: `next` מוזג ל-main → **1.0.0b2 = "latest"**. `docs/FIELD-TEST.md` עודכן
(סעיף 3א). הענף `next` נשאר לעבודה הבאה (או למחוק). שחר בודק את b2 עכשיו.

**⏸ החלטה פתוחה – "גרסה בסיסית, יציבה וחזקה" (שחר, 2.12 – "נחזור אליה אחר כך"):**
הבסיס נשאר תמיד: תמונות → מסגרת → הדפסת דף 15x20 במדפסת המגנטים, סימון "הודפס", תאריך אירוע.
לשאול את שחר: (1) אילו יכולות נוספות נשארות גלויות – Hot Folder · בחר דפים (תצוגה מקדימה / JPEG) · הגדלות ·
תור חי + מקלדת; (2) איך – **ההנחה עד שיחליט: "מצב בסיסי" בהגדרות** (המתקדם – עורך, מחולל AI, Gemini, A4/טרמי –
מוסתר ולא נמחק, חוזר במתג אחד) ולא מחיקה מהקוד. לא להתחיל לפני תשובה.

**🎯 משימה (שחר, 20.12) – תהליך אוטומטי מלא, כולל חיתוך:** כרטיס → סינון → עריכה → מסגרת → דף → הדפסה → חיתוך; עבודה במנות.
חסר: סינון, "מנה חדשה", חיתוך. נרשם בלבד – לפני קוד: תשובות לשאלות הפתוחות ואישור השלבים (JOURNAL.md › 20.12.2026).

**הבא בתור (הצעות):**
0. **בדיקת שטח של 1.0.0b1 לפי `docs/FIELD-TEST.md`** – שחר; תקלות → "📦 קובץ לתמיכה".
   שחר: להריץ `python tools/stress_test.py` ו-`python tools/soak_test.py` על המחשב של האירועים (Windows) ולשלוח סיכום.
   במדפסת האמיתית: לוודא שהדפסה מתחילה מיד (עבודה לכל דף) ושתור ההדפסה של Windows מסודר.
   להדפיס דף אמיתי ב-CP-D80DW (לוודא 158×206 וגבולות), לנסות "מאפייני מדפסת" ב-Windows, ולהדפיס דף הגדלות
   10x15 (2 בדף). לבדוק ש-Gamma באמת מתקן את ההדפסה מול MagnetOti (אותו ערך → אותה תוצאה?).
1. ~~ניקוד עברי ב-Windows/Mac~~ – תוקן 1.12: הסיבה הייתה ש-libraqm של Pillow כבוי בלי FriBiDi (הניקוד זז, לא נחתך).
   FriBiDi מצורף ונטען לפני Pillow. CI ירוק ב-Windows, Mac ו-Linux (49 בדיקות).
2. לפתוח את התצוגה החיה ב-Codespaces בפעם הראשונה ולוודא שעולה (setup.sh לא נבדק ב-Codespaces אמיתי; הקלדה בעברית ב-noVNC).
   אחר כך: להריץ על Windows/Mac אמיתי ולבדוק עם מדפסת אמיתית באירוע ניסיון.
3. ~~אייקון + installer~~ (9.12). נשאר: חתימה דיגיטלית (Windows – תעודת code signing; macOS – notarization) כדי
   שלא תופיע אזהרת "Windows protected your PC".
5. מבנה: ~~לוגיקת ההגדלות~~ (enlargements.py) · נשאר: זרימת ההדפסה (`_print_all`…`_submit_pages`) ל-mixin משלה;
   לפצל את `designer.py` (1,095 שורות); לאחד סגנון ייבוא (ruff I) בפרויקט.
4. ~~בדיקות חוסמות~~ – 1.12: השחרור "latest" מתפרסם רק אם הבדיקות ב-Windows עברו (Mac – מדווח, לא חוסם).
   בדיקה שנכשלה = אין הורדה חדשה, המפעיל ממשיך עם הגרסה הטובה האחרונה. לבדוק מה נכשל: Actions › Build app.
