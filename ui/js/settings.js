// Settings dialog.

const $ = (id) => document.getElementById(id);

export function setupSettings(api, getSettings, apply) {
  const dialog = $("settings");
  const form = $("settings-form");
  const field = form.elements;
  let drafts = null;

  const showProvider = () => {
    const provider = field.provider.value;
    const settings = getSettings();
    for (const label of form.querySelectorAll("[data-for]")) {
      label.hidden = !label.dataset.for.split(" ").includes(provider);
    }
    field.model.value = drafts.models[provider];
    field.base_url.value = drafts.base_urls[provider] ?? "";
    field.key.value = drafts.api_keys[provider] ?? "";
    field.key.placeholder = settings.has_key[provider] ? "מפתח שמור" : "";
    $("settings-note").textContent =
      provider === "anthropic" || provider === "ollama"
        ? "זיהוי דיבור דורש גם מפתח של Gemini או OpenAI."
        : "המפתח נשמר מוצפן במחשב הזה בלבד.";
  };

  // Keep edits when switching between providers before saving.
  let shown = "";
  const keepDraft = () => {
    drafts.models[shown] = field.model.value;
    if (shown in drafts.base_urls) drafts.base_urls[shown] = field.base_url.value;
    if (field.key.value) drafts.api_keys[shown] = field.key.value;
  };

  field.provider.addEventListener("change", () => {
    keepDraft();
    shown = field.provider.value;
    showProvider();
  });

  $("open-settings").addEventListener("click", async () => {
    const settings = getSettings();
    drafts = { models: { ...settings.models }, base_urls: { ...settings.base_urls }, api_keys: {} };
    field.provider.value = shown = settings.provider;
    field.stt_provider.value = settings.stt_provider;
    field.pitch.value = settings.voice_pitch_hz;
    field.robotic.checked = settings.robotic;
    showProvider();
    const names = await api.get_microphones();
    if (settings.microphone && !names.includes(settings.microphone)) names.push(settings.microphone);
    field.microphone.replaceChildren(
      new Option("ברירת המחדל של Windows", ""), ...names.map((name) => new Option(name, name)));
    field.microphone.value = settings.microphone;
    dialog.showModal();
  });

  $("cancel-settings").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => { field.key.value = ""; });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    keepDraft();
    apply(await api.save_settings({
      provider: field.provider.value,
      stt_provider: field.stt_provider.value,
      microphone: field.microphone.value,
      voice_pitch_hz: Number(field.pitch.value),
      robotic: field.robotic.checked,
      ...drafts,
    }));
    dialog.close();
  });
}
