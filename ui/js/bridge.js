// Python bridge. In a plain browser, a mock lets the interface run on its own:
// add ?state=thinking (or any state) to preview it.

const mockSettings = {
  provider: "gemini", stt_provider: "auto", voice: "he-IL-AvriNeural", volume: 0.85,
  voice_pitch_hz: -12, robotic: true, microphone: "", always_on_top: false, ready: true,
  models: { gemini: "gemini-flash-latest", openai: "gpt-6.2-sol", anthropic: "claude-opus-5-6", ollama: "gemma3" },
  base_urls: { openai: "https://api.openai.com/v1", ollama: "http://localhost:11434/v1" },
  has_key: { gemini: true, openai: false, anthropic: false },
};

const mock = {
  ready: async () => ({ settings: mockSettings, history: [] }),
  get_microphones: async () => [],
  save_settings: async () => mockSettings,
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
