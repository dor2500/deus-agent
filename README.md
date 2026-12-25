[![DEUS trailer](docs/site/trailer.jpg)](https://dor2500.github.io/deus-agent/#trailer)

<div dir="rtl">

# דאוס (DEUS): סוכן קולי בעברית ל-Windows ול-Mac

דאוס הוא סוכן בינה מלאכותית קולי ל-Windows ול-Mac, בעברית מלאה, עם אפליקציה לאנדרואיד. לוחצים על העין, מדברים, ודאוס עונה בקול. חינמי ובלי מפתח API.

**[האתר של דאוס](https://dor2500.github.io/deus-agent/)** · **[הורדה ל-Windows ול-Mac](https://github.com/dor2500/deus-agent/releases/latest)** · [מדריך](https://dor2500.github.io/deus-agent/guide.html)

פרויקט מעריצים לא רשמי בהשראת הסדרה הישראלית "דאוס". אין לו קשר ליוצרי הסדרה או לבעלי הזכויות בה.

[לצפייה בטריילר, דקה עם קול](https://dor2500.github.io/deus-agent/#trailer)

## מה יש בו

- **שיחה קולית בעברית:** זיהוי דיבור, תשובה קצרה באופי של דאוס, והקראה בקול מקורי, עמוק ומתכתי, שנוצר במחשב. אפשר לבחור גם בדויד, אדם, מיכאל או נועה.
- **עין חיה:** גלים לפי עוצמת המיקרופון, קשתות סריקה בזמן חשיבה, אקולייזר לפי הקול ואדום בזמן תקלה.
- **קוראים לו והוא מתעורר:** "דאוס", "היי דאוס", "שלום דאוס", "בוקר טוב דאוס", "דאוס, אתה שם?". אפשר לכבות בהגדרות.
- **מסך מלא:** הכפתור שליד המזעור, או F11, ממלא את כל המסך מעל שורת המשימות, ודאוס זוכר את זה לפעם הבאה. בחלון רגיל הוא מתאים את עצמו לגודל המסך ולהגדלת התצוגה ולא נכנס מתחת לשורת המשימות.
- **ליד השעון:** מזעור מוריד את דאוס לסמל ליד השעון (במק, לשורת התפריטים). הוא ממשיך להאזין משם וחוזר כשקוראים לו.
- **עוצרים אותו באמצע:** "דאוס, עצור" או "די", גם בזמן שהוא מדבר (Windows). אפשר גם לעבור ישר לבקשה חדשה.
- **תזכורות, טיימרים ושגרות:** "תזכיר לי בעוד עשר דקות", ומשפט אחד שלימדת אותו, כמו "בוקר טוב", שמפעיל כמה פעולות.
- **יומן, מייל והבית:** קורא את היומן והמייל ושולט במכשירי Tuya, רק אם חיברת אותם. מייל נשלח רק אחרי אישור בכתב. [איך מחברים](https://dor2500.github.io/deus-agent/guide.html#connections).
- **מזג אוויר ומשימות של כמה שלבים:** בודק, ממשיך לפי התוצאה, ועוצר לשאול כשצריך.
- **מצלמה:** מדליקים בהגדרות ושואלים "מה אתה רואה?" או "מה אני מחזיק ביד?". כבויה כברירת מחדל.
- **שליטה במחשב:** פותח וסוגר תוכנות, פותח אתרים, תיקיות וקבצים, ושולט בקול, במוזיקה ובנעילה.
- **עיניים:** "מה כתוב לי על המסך?", "מה הבעיה פה?". דאוס מצלם את המסך רק כשהבקשה נוגעת לו, ועונה לפי מה שהוא רואה.
- **הבנת הכוונה:** "תפעיל את השיר אני כחול" מגיע ל-Blue של Eiffel 65. דאוס אומר למה הבין שהתכוונת, כדי שאפשר יהיה לתקן.
- **עדכון בלחיצה:** כשיוצאת גרסה חדשה מופיע כפתור שמוריד אותה, מתקין ופותח את דאוס מחדש.
- **ניגון בתוכנה שביקשת:** "תנגן לי את יסטרדיי ב-VLC" מתנגן ב-VLC. אם אי אפשר, דאוס אומר מה חסר ולא עובר ל-YouTube בעצמו.
- **ניגון בתוכנה שכבר פתוחה:** אם VLC, Spotify, MixMind DJ או תוכנת מוזיקה מוכרת אחרת פתוחה, "תנגן לי..." מתנגן בה ולא ב-YouTube.
- **מנגן על פסנתר (Windows):** כש[קלידים](https://github.com/dor2500/klidim) (גרסה 2.1 ומעלה) פתוחה, דאוס מנגן בה: שיר מובנה, קובץ MIDI מהתיקיות שלך, או תווים שהוא כותב מהזיכרון ועלולים לא להיות מדויקים.
- **עכבר ומקלדת:** "תבחר לי שיר ותנגן", "תלחץ על הרשמה", "תגלול למטה", "תכתוב שלום". לפני מחיקה, תשלום, שליחה או הרצת פקודה הוא מחכה ל"כן" שלך.
- **בלי מפתח API:** דאוס משתמש בבינה שכבר מותקנת במחשב: Claude Code, Antigravity (Gemini), Codex או Ollama. אם אחת לא זמינה, הוא עובר לבאה.
- **זיהוי דיבור במחשב:** ההקלטה מתומללת אצלך עם מודל Whisper עברי ולא נשלחת לשום מקום.
- **מפתח API, רק אם רוצים:** אפשר לחבר גם Gemini, שירות תואם OpenAI או Anthropic.
- **מכיר אותך:** דאוס פונה אליך בשם וזוכר עליך דברים שסיפרת לו. בהגדרות רואים מה הוא זוכר ומוחקים כל פרט. גם היסטוריית השיחה נשמרת במחשב וניתנת למחיקה.
- **עונה רק לך:** קוראים ארבעה משפטים בהגדרות, ודאוס לומד להבדיל בין הקול שלך לקולות אחרים. טביעת הקול נשמרת מוצפנת במחשב. זו הגנה מטעויות, ולא מנעול.
- **גם בטלפון (אנדרואיד):** אפליקציה שמתחברת למחשב בסריקת קוד ועונה דרך הבינה, הזיכרון והקול שבו, בלי מפתח API. היא פותחת אפליקציות, מכינה שיחות והודעות, קוראת את היומן ומזכירה. [איך מחברים](https://dor2500.github.io/deus-agent/guide.html#phone).
- **מפתחות מוצפנים:** מפתחות ה-API נשמרים בהצפנת Windows או ב-Keychain של Mac, ונפתחים רק בחשבון שלך.

| מאזין | חושב |
|---|---|
| ![מאזין](docs/screenshots/listening.png) | ![חושב](docs/screenshots/thinking.png) |
| **מדבר** | **התראה** |
| ![מדבר](docs/screenshots/speaking.png) | ![התראה](docs/screenshots/alert.png) |

## איך משתמשים

1. מורידים מ[דף הגרסאות](https://github.com/dor2500/deus-agent/releases/latest) את `DEUS-setup.exe` ומתקינים, בלי הרשאות מנהל. מי שמעדיף בלי התקנה מפעיל ישירות את `DEUS.exe`. ב-Mac עם מעבד Apple ‏(macOS 14 ומעלה) מורידים את `DEUS-mac.dmg` וגוררים את DEUS לתיקיית היישומים. [איך מאשרים אותו בפעם הראשונה](https://dor2500.github.io/deus-agent/guide.html#mac).
2. בפעם הראשונה, פותחים את ההגדרות (הכפתור העגול עם המחוונים, בצד ימין למטה) ומורידים את זיהוי הדיבור ואת הקול, 2.1GB יחד. אם מודל הדיבור כבר נמצא במטמון של Hugging Face, דאוס משתמש בו בלי הורדה, ונשאר רק הקול, 0.5GB.
3. אומרים "היי דאוס, תפתח לי מחשבון", או מקישים על רווח ומדברים. ההקלטה נעצרת לבד כשמשתתקים.

| פעולה | מקש |
|---|---|
| דיבור עם עצירה אוטומטית | הקשה על רווח או על העין |
| דיבור כל עוד לוחצים | לחיצה ארוכה על רווח או על העין |
| עצירה או ביטול | Esc |
| כתיבה במקום דיבור | לשונית "שיחה" בצד שמאל |

אם דאוס לא שומע, בחר מיקרופון אחר בהגדרות.

## איך הוא נבנה

דאוס נבנה בשיחה עם Claude Code: יוצר הפרויקט החליט מה הוא יעשה, ניסה אותו ואישר את הפרסומים, ו-Claude כתב את הקוד, הבדיקות והאתר. בכל גרסה התהליך היה זהה:

1. בקשה אחת הופכת לשינוי קטן, עם בדיקה אוטומטית.
2. מה שתלוי בקול או במהירות נמדד לפני שמחליטים, ולא מנוחש.
3. בונים את הקובץ, מפעילים אותו ומדברים איתו בקול ממוחשב.
4. אחרי אישור, GitHub בונה ובודק ב-Windows וב-Mac, ורק אם שניהם עוברים הגרסה יוצאת.

[הסיפור המלא: הגרסאות, ההחלטות, מה השתבש ומה עוד לא נבדק](https://dor2500.github.io/deus-agent/build.html)

## פרטיות

כשההתעוררות פועלת, המיקרופון מאזין ברקע. ההאזנה מתבצעת כולה במחשב, ומה שאינו נשמע כמו פנייה לדאוס נמחק מהזיכרון מיד. כשנשמע רק השם, המשפט מתומלל כדי לוודא שפנו אליו, ונמחק אם לא. מי שבחר בזיהוי דיבור מקוון שולח גם אותו לשירות שבחר. שמות התוכנות המותקנות נשלחים לבינה, כדי שתדע מה אפשר לפתוח. כשמבקשים מדאוס להסתכל על המסך, או כשהבקשה דורשת זאת, צילום של אותו מסך נשלח לבינה שעונה. דאוס לא שומר אותו, וכיתוב "מסתכל על המסך" מופיע בזמן הצילום. כדאי לסגור קודם סיסמאות ומידע פרטי. גם תמונה מהמצלמה נשלחת לבינה שעונה ולא נשמרת. המצלמה נפתחת לכמה שניות בלבד, ומה שהיא רואה מופיע על המסך. לחיצה על כפתורים לפי שמם נעשית במחשב בלבד, ורק שם של כפתור שדורש אישור נכנס לשיחה. כשדאוס מדבר, המיקרופון פתוח כדי שאפשר יהיה לעצור אותו, וגם ההאזנה הזאת כולה במחשב. שם העיר ששאלת על מזג האוויר שלה נשלח ל-Open-Meteo. אירועים, מיילים ומצב מכשירי הבית נקראים רק אם חיברת אותם וביקשת, ונשלחים לבינה שעונה. כמה פעמים ביום דאוס בודק מול GitHub אם יש גרסה חדשה.

**מסך פרטיות (כפתור המגן):** רואים לאן הולך כל סוג מידע לפי ההגדרות שלך. משם מפעילים מצב פרטי או "הכול במחשב", קובעים מחיקה אוטומטית של שיחות ישנות, ומוחקים בלחיצה את כל מה שדאוס שמר. כפתור המיקרופון שלידו משתיק את ההאזנה.

אם לימדת את דאוס את הקול שלך, טביעת הקול נשמרת מוצפנת במחשב, לא נשלחת לשום מקום ונמחקת מההגדרות.

ההקלטה מתומללת במחשב, אלא אם בחרת בזיהוי דיבור עם מפתח. השיחה נשלחת לבינה שעונה, דרך החשבון שלך בה, יחד עם השם שלך, הדברים שדאוס זוכר עליך, השעה ומצב הזיכרון, הדיסק והסוללה. עם Ollama הכול נשאר במחשב. הקול נוצר במחשב. טקסט התשובות נשלח לשירות הדיבור של Microsoft רק אם בחרת בקול מקוון, או כשהקול המקומי עוד לא הורד או נכשל. ההגדרות, ההיסטוריה והיומן נשמרים ב-`%LOCALAPPDATA%\DEUS`, וב-Mac ב-`~/Library/Application Support/DEUS`.

</div>

---

# DEUS: Hebrew voice AI assistant for Windows and macOS

A free Hebrew voice agent for Windows and macOS, with an Android companion app. Website: [dor2500.github.io/deus-agent](https://dor2500.github.io/deus-agent/). Download: [latest release](https://github.com/dor2500/deus-agent/releases/latest).

Built with Python and [pywebview](https://pywebview.flowrl.com/) on the system web view (WebView2 or WebKit), packaged as one executable or one app. Unofficial fan project, not affiliated with the series or its rights holders.

## Run from source

Requires Python 3.12 and either Windows 10 or 11 with the WebView2 runtime (included in Windows 11), or macOS 14 on Apple silicon.

```powershell
py -3.12 -m venv venv
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python src\main.py
```

On a Mac: `python3.12 -m venv venv`, then `venv/bin/python -m pip install -r requirements-dev.txt` and `venv/bin/python src/main.py`.

## Build

```powershell
.\build.ps1
```

This installs dependencies, regenerates the icon, runs the tests and writes `dist\DEUS.exe` and the per-user installer `dist\DEUS-setup.exe`, which needs [Inno Setup](https://jrsoftware.org/isdl.php) 6.7 or newer. Both files are unsigned, so SmartScreen may warn on first launch.

On a Mac, `./build.sh` writes `dist/DEUS.app` and `dist/DEUS-mac.dmg`, signed ad hoc and not notarized. CI then runs `scripts/mac_check.py` against the real system.

GitHub Actions builds every push to `main` as an artifact. Pushing a `v*` tag also publishes a release.

## Configuration

Settings live in `%LOCALAPPDATA%\DEUS\config.json`, or `~/Library/Application Support/DEUS/config.json` on a Mac. A `config.json` placed next to the executable switches it to portable mode (Windows only). See [config.example.json](config.example.json) for every field. Plain-text keys are encrypted with DPAPI, or moved to the Keychain on a Mac, the first time the file is loaded, so the file works only for the same user. `GEMINI_API_KEY`, `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are used when no key is saved.

No API key is needed. With `"provider": "auto"`, DEUS tries the installed tools in this order: Claude Code, Antigravity (`agy`), Codex, Ollama, and then any provider with a saved key. A tool that fails, for example because its quota ran out, moves to the end of the list for ten minutes. The tools use their own sign-in and run in an empty folder: Claude with all tools disabled, Codex and Antigravity in their sandboxes.

Speech recognition runs locally on the CPU with [ivrit-ai/whisper-large-v3-turbo-ct2](https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ct2). None of the command-line tools produce speech, so DEUS speaks with [BlueTTS v3](https://huggingface.co/notmax123/BlueV3-onnx), also on the CPU. Microsoft's online voices and then the Hebrew voice built into the system are the fallbacks. Both models are downloaded once from the settings window, pinned to a fixed revision and checked against their SHA-256.

## Layout

| Path | Purpose |
|---|---|
| `src/agent.py` | Turn state machine: record, transcribe, think, speak |
| `src/bridge.py` | JavaScript API and the ordered event queue |
| `src/brain/` | One module per AI provider |
| `src/audio/` | Microphone, speech-to-text and text-to-speech |
| `tools/` | Functions the model may call, including `profile.py`, the user's name and remembered facts |
| `ui/` | Interface: HTML, CSS and canvas HUD |
| `src/phone.py` | Encrypted connection for the Android app, off by default |
| `android/` | The Android app: Kotlin around a web page that shares the eye with `ui/` |
| `native/` | What differs between Windows and macOS, as matching modules |
| `installer/` | Inno Setup script |

The wake phrase uses [Systran/faster-whisper-tiny.en](https://huggingface.co/Systran/faster-whisper-tiny.en), run only when a loudness check hears speech begin. Simple commands ("open Chrome") are matched in `src/shortcuts.py` and run without the AI. The actions in `tools/computer.py` are a fixed list: there is no command line, deletion, installation or shutdown, and uninstallers are filtered out of the program list.

`tools/pointer.py` drives the real mouse and keyboard. It finds controls by name through UI Automation, and before clicking it checks that the control really is under the pointer. It stops when the user moves the mouse or another window becomes active, and it never types into password fields. Clicks on risky labels, Enter outside search fields, unusual shortcuts and typing into a terminal go through `tools/consent.py`: the code, not the AI, asks, and only a plain spoken or typed yes in the next message runs the action. The label list is a safety net, not a guarantee.

`tools/screen.py` takes the picture, without the DEUS window, and keeps it only for the current request. Each provider in `src/brain` attaches it in its own format. Text on a screen can come from anyone, so after a look, opening a website, typing and remembering wait for a yes. `src/updates.py` reads the latest GitHub release, checks the SHA-256 of `DEUS-setup.exe` and runs it with `/UPDATE=1`.

`src/audio/interrupt.py` listens while DEUS speaks. The page sends the microphone together with what it plays, and `src/audio/echo.py` subtracts one from the other with an adaptive filter; a browser's own echo removal also removes the user when both talk. The small model looks for the name or a stop word, and the Hebrew model confirms it.

Three things keep the wait short. `src/audio/draft.py` transcribes at the first short silence, so the text is ready when the recording ends. `src/brain/claude_session.py` starts Claude Code while the user is still talking and keeps it open for the rounds of one request. `_Voice` in `src/agent.py` speaks the first sentences while the rest is being written; an answer that may be an action request is never spoken early.

`src/audio/speaker.py` recognises the user's voice with a WeSpeaker ResNet34 network. Four sentences make a voiceprint of 256 numbers, encrypted like the API keys. A recording that nobody started by hand is compared with it before it is transcribed; approvals need a closer match, and a missing model refuses them. Measured only with synthetic Hebrew voices so far. It prevents mistakes and is not a lock: a similar voice or a recording can pass.

`src/clock.py` speaks reminders. A routine (`tools/routines.py`) may contain only a short list of harmless actions, and is matched by its exact phrase, without the AI. `tools/agenda.py` reads an iCal address, `tools/mailbox.py` opens the inbox read-only, and `tools/home.py` uses the Tuya cloud. What they return was written by other people, so it counts as outside content, like text on the screen.

To add a tool that changes something, pass `action=True`, so it never runs on its own; add `reads=True` if its result is the answer, and `ready=` if it works only after the user connected something. To add a tool, create a module in `tools/`. It is discovered automatically:

```python
from tools.registry import tool

@tool("get_population", "The population of a city.", {"city": {"type": "string"}})
def get_population(city: str) -> dict:
    ...
```

To work on the interface in a browser, run `venv\Scripts\python scripts\preview_ui.py` and add `?state=thinking` (or any other state) to the URL.

The project website lives in `docs/` and is published at https://dor2500.github.io/deus-agent/ from branch `main`, folder `/docs`. It reuses `eye.js`, `liquid.js` and `audio.js`; after changing them in `ui/js/`, copy them to `docs/site/`.

## How it was built

DEUS was built in conversation with Claude Code: the project's owner chose the features, tried it and approved the releases, and Claude wrote the code, the tests and the site. The [build story](https://dor2500.github.io/deus-agent/build.html) (Hebrew) covers the versions, the decisions, what went wrong and what is still untested.

## Third-party licences

- The bundled Assistant font: [SIL Open Font License](assets/fonts/OFL.txt).
- [BlueTTS](https://pypi.org/project/blue-onnx/) and the BlueV3 models: MIT. The audio decoder derives from Supertonic 3 by Supertone Inc. and is under [BigScience OpenRAIL-M](https://huggingface.co/notmax123/BlueV3-onnx/blob/main/LICENSES.md), whose use restrictions also apply to the voice in DEUS.
- The voices are style tokens computed from [LibriTTS-R](https://www.openslr.org/141/) speakers 708 (david), 8088 (adam), 7228 (michael) and 1088 (noa): CC BY 4.0, Y. Koizumi et al., 2023. The DEUS voice is a changed version: a blend of david and michael with effects.
- [WeSpeaker ResNet34-LM](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM), trained on VoxCeleb: CC BY 4.0, used unchanged. Downloaded only when the user teaches DEUS their voice.
- [RenikudPlus](https://huggingface.co/notmax123/RenikudPlus) Hebrew pronunciation: Apache-2.0. polyg2p English pronunciation: Apache-2.0, with data from the CMU Pronouncing Dictionary. Its notices are downloaded with the models.

## תנאי שימוש ופרטיות | Terms and Privacy

[תנאי שימוש | Terms of Use](TERMS.md) · [מדיניות פרטיות | Privacy Policy](PRIVACY.md)
