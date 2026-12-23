// Settings dialog.

const $ = (id) => document.getElementById(id);

const NAMES = { claude: "Claude", antigravity: "Antigravity", codex: "Codex", ollama: "Ollama" };

function note(provider, settings) {
  if (provider === "auto") {
    const found = Object.keys(NAMES).filter((name) => settings.installed[name]).map((name) => NAMES[name]);
    return found.length
      ? `נמצאו במחשב: ${found.join(", ")}. אם אחד לא זמין, דאוס עובר לבא אחריו.`
      : "לא נמצאה בינה במחשב. התקן אחת, או בחר ספק עם מפתח API.";
  }
  if (provider in NAMES) {
    return settings.installed[provider]
      ? `דאוס ישתמש ב-${NAMES[provider]} שבמחשב. אין צורך במפתח.`
      : `${NAMES[provider]} לא נמצא במחשב.`;
  }
  return "המפתח נשמר מוצפן במחשב הזה בלבד.";
}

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
    field.model.value = drafts.models[provider] ?? "";
    field.base_url.value = drafts.base_urls[provider] ?? "";
    field.key.value = drafts.api_keys[provider] ?? "";
    field.key.placeholder = settings.has_key[provider] ? "מפתח שמור" : "";
    $("settings-note").textContent = note(provider, settings);
  };

  // Keep edits when switching between providers before saving.
  let shown = "";
  const keepDraft = () => {
    if (shown in drafts.models) drafts.models[shown] = field.model.value;
    if (shown in drafts.base_urls) drafts.base_urls[shown] = field.base_url.value;
    if (field.key.value) drafts.api_keys[shown] = field.key.value;
  };

  field.provider.addEventListener("change", () => {
    keepDraft();
    shown = field.provider.value;
    showProvider();
  });

  $("open-settings").addEventListener("click", async () => {
    // DEUS may have learned a name or a fact since the last time.
    const settings = await api.get_settings();
    apply(settings);
    drafts = { models: { ...settings.models }, base_urls: { ...settings.base_urls }, api_keys: {} };
    field.provider.value = shown = settings.provider;
    field.stt_provider.value = settings.stt_provider;
    field.rate.value = settings.speech_rate;
    field.metallic.checked = settings.metallic;
    field.wake_word.checked = settings.wake_word;
    field.camera.checked = settings.camera;
    field.user_name.value = settings.user_name;
    showFacts(settings.facts);
    showProvider();
    showSpeechModel({});
    const names = await api.get_microphones();
    if (settings.microphone && !names.includes(settings.microphone)) names.push(settings.microphone);
    field.microphone.replaceChildren(
      new Option(`ברירת המחדל של ${settings.mac ? "Mac" : "Windows"}`, ""), ...names.map((name) => new Option(name, name)));
    field.microphone.value = settings.microphone;
    dialog.showModal();
  });

  function showFacts(facts) {
    const box = $("facts");
    box.open = false;
    box.querySelector("summary").textContent = facts.length
      ? `מה דאוס זוכר עליך (${facts.length})` : "דאוס עוד לא זוכר עליך דבר.";
    box.querySelector("ul").replaceChildren(...facts.map(({ id, content }) => {
      const item = document.createElement("li");
      const text = document.createElement("span");
      const remove = document.createElement("button");
      text.textContent = content;
      remove.type = "button";
      remove.textContent = "מחיקה";
      remove.setAttribute("aria-label", `מחיקת "${content}"`);
      remove.addEventListener("click", async () => {
        await api.forget_fact(id);
        const left = facts.filter((fact) => fact.id !== id);
        showFacts(left);
        box.open = left.length > 0;
      });
      item.append(text, remove);
      return item;
    }));
  }

  let downloading = false;
  function showSpeechModel({ percent, error }) {
    if (percent === 100) Object.assign(getSettings(), { local_speech: true, missing_mb: 0 });
    if (percent !== undefined) downloading = percent < 100;
    if (error) downloading = false;
    $("speech-model").hidden = !getSettings().missing_mb && percent !== 100;
    $("download-speech").hidden = downloading || percent === 100;
    $("download-speech").textContent = `הורדה (${(getSettings().missing_mb / 1000).toFixed(1)}GB)`;
    if (error) $("speech-model-text").textContent = error;
    else if (percent === 100) $("speech-model-text").textContent = "ההתקנה הושלמה.";
    else if (percent !== undefined) $("speech-model-text").textContent = `מוריד: ${percent}%`;
    else if (!downloading) $("speech-model-text").textContent = getSettings().local_speech
      ? "אפשר להוריד פעם אחת קול טבעי, שפועל גם בלי אינטרנט."
      : "כדי לדבר עם דאוס, מורידים פעם אחת את זיהוי הדיבור ואת הקול.";
  }
  $("download-speech").addEventListener("click", () => {
    showSpeechModel({ percent: 0 });
    api.download_speech();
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
      speech_rate: Number(field.rate.value),
      metallic: field.metallic.checked,
      wake_word: field.wake_word.checked,
      camera: field.camera.checked,
      user_name: field.user_name.value.trim(),
      ...drafts,
    }));
    dialog.close();
  });

  return showSpeechModel;
}
