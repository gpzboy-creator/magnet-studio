# ארכיטקטורה – MagnetStudio 0.9

מסמך לסוכנים ולמפתחים: מה האפליקציה עושה, איך היא בנויה, ואילו אלגוריתמים יש בה.
מוסכמות קוד ופקודות – ב-[CLAUDE.md](../CLAUDE.md). היסטוריה והחלטות – ב-[JOURNAL.md](JOURNAL.md).

## מה האפליקציה עושה
צלם באירוע (חתונה, בר/בת מצווה) מצלם; התמונות נכנסות לתיקייה (Hot Folder) או נגררות לחלון.
כל תמונה נחתכת לגודל מגנט מדויק ב-300 DPI, משופרת להדפסת Dye-Sub, מולבשת עליה מסגרת (PNG או תבנית
JSON עם שמות הזוג, תאריך וקרדיט צלם), ומודפסת – במדפסת טרמית (מגנט לדף) או כדף A4 עם כמה מגנטים
וקווי חיתוך. הכול עובד **באופליין**; Gemini (מחולל מסגרות, סגנונות ענן) הוא תוספת עם Fallback.

## שכבות

```mermaid
flowchart TB
  subgraph ui["ui/ – PyQt6 widgets"]
    MW[MainWindow] --- QP[QueuePanel + ReprintGuard]
    MW --- DS[TemplateDesigner]
    MW --- DLG[Settings / Generator dialogs]
  end
  subgraph services["services/ – Qt, בלי widgets"]
    PQC[PrintQueueController] --> PW[PrintWorker QThread]
    PW --> QPR[QPrinter / PDF]
    EW[EnhancementWorker] 
    GW[FrameGeneratorWorker]
    FQ[fonts_qt]
  end
  subgraph core["core/ + generator/ – Python טהור, בלי Qt"]
    PJ[print_jobs] --> LAY[layout A4]
    FR[framer] --> IP[image_processor] & ENH[ai_enhancer] & TPL[templates] 
    TPL --> FON[fonts]
    GEN[generator/*] --> TPL
    SET[settings] & SEC[secrets] & MIG[migrate] & LOG[applog]
  end
  PATHS[paths.py – כל המיקומים]
  ui --> services --> core
  ui --> core
  core --> PATHS
```

| שכבה | מותר לייבא | אסור |
|------|-----------|------|
| `core/`, `generator/` | Pillow, stdlib, `paths` | **Qt** (נאכף ב-`tests/test_user_data.py`), `services`, `ui` |
| `services/` | Qt Core/Gui/PrintSupport, `core` | `QtWidgets`, `ui` |
| `ui/` | הכול | – |

## זרימת הדפסה
```
תמונה חדשה (Hot Folder / גרירה / "הוסף")
  → PrintQueueController.add_photo()            → כרטיסייה INCOMING
  → "🖨 הדפס" (כל הכרטיסים עם כמות) / Hot Folder / רווח בתור החי
       → PrintJob (גודל, מסגרת, מדפסת, כמות לכל תמונה) → submit(): מדפסת זמינה? → תור FIFO   QUEUED
  → PrintWorker (QThread, אחד בכל פעם):
       PrintJob.iter_pages() – זרם: לכל תמונה load_image (EXIF) → fit → enhancer → מסגרת/תבנית,  ENHANCING / COMPOSING
       מגנט נכנס לדף, דף מלא → Gamma → QPainter → QPrinter (או PDF) → המגנטים משתחררים      SPOOLING
       (זיכרון ≈ דף אחד, לא כל האירוע: 100 תמונות – 147MB במקום 795MB)
  → succeeded → מונים (+n מגנטים, +דפים) → persist_settings מיידי                         PRINTED
  → failed → הודעת שגיאה, ממשיכים לעבודה הבאה                                               FAILED

"☑ בחר דפים…": PageBuilder (QThread) בונה את כל הדפים (רק הדפים בזיכרון) → PrintPreviewDialog →
  PrintJob(pages_ready) עם הדפים שנבחרו. "⬇ JPEG": אותם דפים לקבצים.
הגדלות: אותה זרימה, PrintJob(kind="enlarge") – render_enlargement, לא נספר במונה המגנטים.
```
**הגנות:** לחיצה כפולה על "הדפס" – נעילה (1.5 ש' / עד שהדפים נבנו) · סגירה באמצע הדפסה למדפסת אמיתית – שאלה
(לחכות / לסגור / ביטול) · Worker שתקוע בדרייבר – מנותק ונשמר חי (QThread רץ שנהרס מפיל את התהליך) ·
טרמי: כל דף מסובב לכיוון המדיה של הדף הראשון · מקלדת (רווח) מדפיסה רק כשהתור החי פתוח.

## אלגוריתמים
- **חיתוך לגודל** (`core/image_processor.py`): טעינה עם סיבוב EXIF; אם התמונה אופקית והמגנט אנכי (או
  להפך) – המגנט "מסתובב" לכיוון התמונה (רוחב↔גובה); ואז cover-crop ממורכז (LANCZOS) לגודל המדויק
  בפיקסלים (`core/sizes.py`, ס"מ × 300 / 2.54).
- **פריסת A4** (`core/layout.py › plan_grid`): לכל מגנט שני מועמדים – מקורי ומסובב 90°; לכל אחד
  `cols = ⌊(W − 2·margin + gap) / (w + gap)⌋` (וכן לשורות); בוחרים את המקסימום. 7.5x10 → 6 לדף (2×3 מסובב).
  גריד ממורכז, קווי חיתוך אפורים בהירים מחוץ למגנטים.
- **Fast Enhancer** (`core/ai_enhancer.py`): טבלת LUT של 256 ערכים (הרמת צללים, גמא, קונטרסט –
  מונוטונית) + מטריצת רוויה 3×3 ששומרת על אפור ניטרלי. 24MP < 150ms. ענן Gemini → על כל כשל: LUT מקומי.
- **תבניות** (`core/templates.py`): שכבות לפי z – רקע → גרפיקה z<0 → חלונות תמונה (חורים שקופים) →
  גרפיקה/טקסט z≥0 → קרדיט צלם (תמיד עליון, סיבוב transpose מדויק בלי resampling). זוג אנכי+אופקי
  (`TemplatePair`) נבחר לפי כיוון התמונה אחרי EXIF.
- **טקסט עברי:** libraqm אם קיים ב-Pillow, אחרת python-bidi. ריפוד לפי גבולות הדיו האמיתיים (ניקוד,
  זנבות) והחזרת offset – אחרת אותיות נחתכות.
- **מחולל מסגרות** (`generator/`): `parse` (Regex: סוג אירוע, שמות, תאריך) → `styles`/`presets`
  (דטרמיניסטי, אופליין) או `ai` (Gemini Structured Output לסכמת Pydantic `FrameDesign`) →
  `pipeline.design_to_template` (הידוק לשוליים בטוחים ≥3 מ"מ, ניגודיות ≥4.5:1, טקסט לא על חלון תמונה).
- **הגנת הדפסה חוזרת** (`ui/components/queue_panel.py › ReprintGuard`): רווח על תמונה שהודפסה
  "חומש" את הכרטיסייה ל-1.5 ש' (הבהוב ענבר); רווח שני בחלון הזמן = הדפסה. חצים/Esc מבטלים;
  רווח מוחזק (auto-repeat) לא נחשב; הבקר מסרב לשלוח שוב תמונה שכבר בתור (`allow_duplicate=False`).
- **Hot Folder** (`core/watcher.py`): watchdog `on_created` → המתנה עד שגודל הקובץ יציב (המצלמה/העתקה
  סיימה לכתוב) → callback דרך signal ל-GUI thread.
- **הגדרות** (`core/settings.py`): כתיבה אטומית (temp → fsync → `os.replace`); קובץ פגום → שינוי שם
  ל-`.corrupt-<time>` וברירות מחדל; `save_settings` לא זורק.

## מיקומי קבצים (`magnetstudio/paths.py`)
| מה | Windows | macOS |
|----|---------|-------|
| הגדרות | `%LOCALAPPDATA%\MagnetStudio\settings.json` | `~/Library/Application Support/MagnetStudio/settings.json` |
| תבניות/גופנים של המשתמש | `…\MagnetStudio\data\templates`, `…\data\fonts` | `…/MagnetStudio/data/…` |
| לוג | `%LOCALAPPDATA%\MagnetStudio\Logs` | `~/Library/Logs/MagnetStudio` |
| קבצי הדפסה / PDF | `Documents\MagnetStudio\output` | `~/Documents/MagnetStudio/output` |
| מפתח Gemini | Credential Manager | Keychain |

משאבים מצורפים (`magnetstudio/assets/`) – לקריאה בלבד. `MAGNETSTUDIO_HOME` מעביר את כל נתוני המשתמש
לתיקייה אחת.

---

## סקירת ארכיטקטורה (24.11.2026)
שאלה: "האם המבנה טוב? סטנדרטי? מקובל?" – התשובה: הבסיס טוב (הפרדת core/ui, QThread לכל עבודה ארוכה,
Fallback אופליין, בדיקות), אבל 6 דברים היו מסכנים באירוע אמיתי או חוסמים התקנה:

| # | בעיה | למה זה חשוב | פתרון | סטטוס |
|---|------|-------------|-------|-------|
| 1 | המונה וההגדרות נשמרו רק ביציאה | קריסה / כיבוי חשמל = מונה אבוד | שמירה אחרי כל הדפסה, כתיבה אטומית | ✅ |
| 2 | אין לוג; חריגה ב-slot מפילה את האפליקציה | באירוע אין מסוף לראות שגיאות | לוג מתחלף + excepthook + Qt messages | ✅ |
| 3 | מצב התור מפוזר ב-MainWindow (747 שורות) | קשה לבדוק, באגים בין מצבים | `PrintQueueController` + `Stage` | ✅ |
| 4 | הגדרות/תבניות בתוך תיקיית הקוד, מפתח API בטקסט גלוי, Qt בתוך core | התקנה ב-Program Files / .app לא כתיבה; עדכון מוחק נתונים | תיקיות משתמש, keychain, services/, PyInstaller | ✅ |
| 5 | `frame_generator.py` – 1,170 שורות | קשה לשנות סגנון בלי לשבור | חבילה `generator/` (8 מודולים) | ✅ |
| 6 | סקריפטים בלי חבילה; בדיקות `python tests/x.py` | לא סטנדרטי, אין CI | `pyproject.toml`, pytest, `conftest` מבודד | ✅ |

## סקירה שנייה (1.12.2026) – באגים ומבנה
שחר: "בדוק ארכיטקטורה של הקוד, אם יש משהו שניתן לשפר, לתקן באגים". נבדק: ruff (כללי באגים), גבולות שכבות,
גדלי קבצים, קריאת הנתיבים החמים (הדפסה, תור, Hot Folder, מקלדת, סגירה) + ניסויים שמשחזרים כל באג לפני התיקון.

| # | באג / בעיה | חומרה באירוע | תיקון |
|---|-----------|-------------|-------|
| 1 | Hot Folder "לחכות לדף מלא": כל תמונה חדשה אחרי דף מלא **הדפיסה שוב** את הדף הקודם (הכמויות נשארות בכרטיסים) | גבוהה – נייר וכסף | רק תמונות שלא הודפסו |
| 2 | לחיצה כפולה על "הדפס" הדפיסה הכול פעמיים (חלון ההתקדמות מופיע רק אחרי 300ms) | גבוהה | נעילה + בדיקה |
| 3 | רווח עם תור חי מוסתר (ברירת המחדל) הדפיס תמונה – דף שלם | גבוהה | מקלדת רק בתור חי |
| 4 | Hot Folder לא ראה קבצים שנכתבים בשם זמני ומשנים שם (Lightroom, העברות רשת) | גבוהה – תמונות "נעלמות" | גם אירוע move, כל קובץ פעם אחת |
| 5 | Hot Folder קרא קובץ שנעצר באמצע העתקה (גודל יציב 0.3ש') | בינונית – פסים אפורים | מחכה עד שהתמונה נפתחת במלואה |
| 6 | טרמי: מגנט לרוחב אחרי מגנט לאורך הודפס מוקטן | בינונית | סיבוב לכיוון המדיה |
| 7 | סגירה באמצע הדפסה – חיתוך העבודה / קריסת Qt | בינונית | שאלה + ניתוק Worker |
| 8 | "הדפס הכול" החזיק את כל המגנטים בזיכרון (100 תמונות ≈ 800MB; 300 ≈ 2.4GB) | בינונית – אירוע גדול | בנייה בזרם, הדפסה דף-דף |
| 9 | Hot Folder ספר "דף מלא" לפי הפריסה של מסך ההגדלות כשהוא פתוח | נמוכה | פריסת המגנטים תמיד |
| 10 | שמירת הגדרות נכשלה כשאנטי-וירוס / OneDrive תופס את הקובץ (Windows) | נמוכה | ניסיונות חוזרים |
| 11 | קובצי PDF של בדיקה באותה שנייה דרסו זה את זה · כרטיסי התור החי רחבים מהפאנל | נמוכה | שם ייחודי · כפתורים בשורה שנייה |

**מבנה:** פאנל ההדפסה יצא ל-`ui/components/print_panel.py` (ווידג'טים + אותות; הלוגיקה נשארה בחלון) –
`main_window.py` ירד מ-1,507 שורות. ייבואים מתים נוקו. 11 בדיקות חדשות (64).
**המלצות להמשך (לא בוצע):** להוציא מ-`main_window.py` גם את לוגיקת ההגדלות (~150 שורות) ואת זרימת ההדפסה
(`_print_all`/`_after_pages`/`_submit_pages`) לבקר נפרד; `designer.py` (1,095 שורות) – לפצל לסצנה / פאנל
מאפיינים / פעולות; לאחד את `printer._pil_to_qimage` עם `thumbnails.to_qimage`.

## סקירה שלישית (1.12.2026, ערב) – ארכיטקטורה, באגים, קוד מת
שחר: "בדוק את הארכיטקטורה של התוכנה, ובדוק באגים. וקוד מת". כלים: vulture (קוד מת) + חיפוש הפניות בכל הריפו
(קוד, בדיקות, אריזה, CI) לפני כל מחיקה; ruff; קריאה של מה שנוסף היום ושל נתיבי כתיבת קבצים.

**קוד מת שהוסר (~170 שורות):** `services/enhancement_worker.py` (רק הבדיקה שלו השתמשה בו) · `prepare_jobs` ·
`PrintJob.render_with_owners` (`iter_pages` הוא הנתיב היחיד) · `printer.dry_run` + ייצואים חוזרים · `layout.save_sheet` ·
`fonts.is_custom_family` · `templates.profiles` · `MainWindow._print_current/submit_job` · אסימוני ערכה וכינויים שלא בשימוש.
נשארו בכוונה: מתודות ש-Qt קורא להן (`dropEvent`, `on_created`…), `app._font_worker` (מחזיק Thread חי), `app` בבדיקה
(מחזיק את QApplication – הסרתו הפילה את הבדיקה).

| # | באג | תיקון |
|---|-----|-------|
| 1 | Ctrl+S על תבנית מובנית (`sample_*`) שמר **לתוך תיקיית התוכנה** – נכשל בהתקנה, ונמחק בכל עדכון במפעיל | "שמור בשם" לתיקיית התבניות של המשתמש |
| 2 | הדפסה מהתור החי (רווח / הדפס / +1) עקפה את בדיקת תאריך האירוע | אותה בדיקה בכל ארבע הכניסות |
| 3 | הגדלה שהודפסה, הוסרה וסומנה שוב – "×2" במקום "×1" (ההיסטוריה כבר כוללת את הסשן) | חישוב "בעבר" בלי הסשן |
| 4 | `generator/layout` ייבא פונקציות גופנים דרך `templates` (ייצוא חוזר שביר – נשבר כשהוסר) | ייבוא מ-`core/fonts` |
| 5 | "הורדת JPEG" שמרה עם דגימת צבע 4:2:0 (קווים צבעוניים דקים מטושטשים בקובץ הדפסה) | `save_print_file` – 4:4:4, 300 DPI |

**מבנה:** `MainWindow` חזר ל-1,535 שורות אחרי התכונות של היום. פוצל ל-mixins לפי נושא (אותה מחלקה, אותו מצב –
פיצול קבצים, לא שכבה חדשה): `ui/enlargements.py` (מסך ההגדלות), `ui/print_guards.py` (תאריך אירוע, סימוני הודפס,
הדפסה חוזרת). `main_window.py` – 1,344 שורות. 5 עותקים של unpolish/polish → `theme.repolish`.
**הערכה כוללת:** השכבות נשמרות (core/generator בלי Qt, services בלי widgets, אף שכבה לא מייבאת מ-ui), כל עבודה
כבדה ב-QThread, כל כתיבת קבצים לתיקיות המשתמש, הגדרות והיסטוריה נכתבות אטומית. **נשאר לשיפור:** זרימת ההדפסה
כ-mixin נפרד; `designer.py` (1,095 שורות); כלל סידור ייבוא אחיד (ruff I) – כרגע לא אחיד בכל הפרויקט.
