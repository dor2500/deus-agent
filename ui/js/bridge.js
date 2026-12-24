// Python bridge. In a plain browser, a mock lets the interface run on its own:
// add ?state=thinking (or any state) to preview it.

const mockSettings = {
  provider: "auto", stt_provider: "auto", speaker: "deus", volume: 0.85,
  speech_rate: 0, metallic: false, wake_word: true, interrupt: true, camera: false, user_name: "נועם", facts: [{ id: 1, content: "עובד בתמיכה טכנית" }, { id: 2, content: "אוהב קפה שחור בלי סוכר" }], reminders: [{ id: 1, text: "להתקשר לאמא", at: 1798650000, repeat: "" }], routines: [{ id: 1, phrase: "בוקר טוב" }], microphone: "", always_on_top: false, phone_link: false, phones: [], private: false, muted: false, local_only: false, only_me: false, keep_days: 0, fullscreen: false, ready: true,
  installed: { claude: true, antigravity: true, codex: false, ollama: true },
  terms_accepted: !new URLSearchParams(location.search).has("terms"), local_speech: true, missing_mb: 0, system_voice: true, mac: false,
  models: { claude: "sonnet", antigravity: "", codex: "", gemini: "gemini-flash-latest", openai: "gpt-6.2-sol", anthropic: "claude-opus-5-6", ollama: "" },
  base_urls: { openai: "https://api.openai.com/v1", ollama: "http://localhost:11434/v1" },
  mail_address: "", mail_server: "", home_id: "",
  has_key: { gemini: true, openai: false, anthropic: false, calendar: true, mail: false, home: false, voice: false },
};

const mock = {
  ready: async () => ({ settings: mockSettings, history: [] }),
  get_microphones: async () => [],
  save_settings: async (changes) => Object.assign(mockSettings, changes),
  get_privacy: async () => ({
    flows: [
      { what: "השיחה, וצילומים כשביקשת", where: "Anthropic, דרך Claude. אם לא זמין: Google, דרך Antigravity", outside: true },
      { what: "השם שלך ומה שדאוס זוכר", where: mockSettings.private ? "לא נשלח, כי מצב פרטי פועל" : "יחד עם השיחה", outside: !mockSettings.private },
      { what: "הקול שלך", where: "נשאר במחשב הזה", outside: false },
      { what: "טקסט התשובות, להקראה", where: "נשאר במחשב הזה", outside: false },
      { what: "מידע מהחיבורים", where: "יחד עם השיחה, כשביקשת: יומן", outside: true },
      { what: "בדיקת עדכונים", where: "GitHub, בלי מידע עליך מלבד כתובת הרשת", outside: true },
    ],
    kept: [{ what: "הודעות בשיחה", count: 128 }, { what: "דברים שדאוס זוכר עליך", count: 2 }, { what: "תזכורות ושגרות", count: 2 }, { what: "מפתחות וסיסמאות, מוצפנים", count: 2 }],
    folder: "C:\\Users\\user\\AppData\\Local\\DEUS",
  }),
  get_settings: async () => mockSettings,
  switch_phone: async (on) => ({ error: "", settings: Object.assign(mockSettings, { phone_link: on }) }),
  pair_phone: async () => ({ code: "deus1|10.0.0.5|47815|abc|def", rows: Array.from({ length: 33 }, (_, y) => Array.from({ length: 33 }, (_, x) => ((x * y + x) % 3 ? "0" : "1")).join("")) }),
  check_connection: async () => ({ text: "היומן מחובר. אירועים בשבוע הקרוב: 4." }),
  check_update: async () => ({ version: "9.9" }),
};

export const connected = new Promise((resolve) => {
  const finish = () => resolve(window.pywebview.api);
  if (window.pywebview?.api?.ready) return finish();
  window.addEventListener("pywebviewready", finish, { once: true });
  setTimeout(() => {
    if (!window.pywebview) resolve(new Proxy(mock, { get: (t, k) => (k === "then" ? undefined : t[k] ?? (async () => {})) }));
  }, 1200);
});

export const preview = new URLSearchParams(location.search).get("state");
