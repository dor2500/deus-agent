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
    // Claude's models are chosen from a list. A name that was typed in an older version stays available.
    const listed = provider === "claude";
    const choice = field.model_choice;
    choice.hidden = !listed;
    field.model.hidden = listed;
    if (listed) {
      choice.querySelector("[data-saved]")?.remove();
      if (![...choice.options].some((option) => option.value === field.model.value)) {
        const saved = new Option(field.model.value, field.model.value);
        saved.dataset.saved = "";
        choice.append(saved);
      }
      choice.value = field.model.value;
    }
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

  field.model_choice.addEventListener("change", () => { field.model.value = field.model_choice.value; });
  field.provider.addEventListener("change", () => {
    keepDraft();
    shown = field.provider.value;
    showProvider();
  });

  async function open() {
    // DEUS may have learned a name or a fact since the last time.
    const settings = await api.get_settings();
    apply(settings);
    drafts = { models: { ...settings.models }, base_urls: { ...settings.base_urls }, api_keys: {} };
    field.provider.value = shown = settings.provider;
    field.stt_provider.value = settings.stt_provider;
    field.rate.value = settings.speech_rate;
    field.metallic.checked = settings.metallic;
    field.wake_word.checked = settings.wake_word;
    field.interrupt.checked = settings.interrupt;
    $("interrupt-label").hidden = settings.mac;
    field.camera.checked = settings.camera;
    field.user_name.value = settings.user_name;
    showLists(settings);
    connections.forEach((show) => show(settings));
    showProvider();
    showSpeechModel({});
    const names = await api.get_microphones();
    if (settings.microphone && !names.includes(settings.microphone)) names.push(settings.microphone);
    field.microphone.replaceChildren(
      new Option(`ברירת המחדל של ${settings.mac ? "Mac" : "Windows"}`, ""), ...names.map((name) => new Option(name, name)));
    field.microphone.value = settings.microphone;
    dialog.showModal();
  }
  $("open-settings").addEventListener("click", open);
  $("open-phone").addEventListener("click", async () => {
    await open();
    $("phone").open = true;
    $("phone").scrollIntoView({ block: "start" });
  });

  // A list the user can delete from. title gets the number of items.
  function showList(id, items, title, words, forget) {
    const box = $(id);
    box.open = false;
    box.hidden = !items.length && id !== "facts";
    box.querySelector("summary").textContent = title(items.length);
    box.querySelector("ul").replaceChildren(...items.map((entry) => {
      const item = document.createElement("li");
      const text = document.createElement("span");
      const remove = document.createElement("button");
      text.textContent = words(entry);
      remove.type = "button";
      remove.textContent = "מחיקה";
      remove.setAttribute("aria-label", `מחיקת "${text.textContent}"`);
      remove.addEventListener("click", async () => {
        await forget(entry.id);
        const left = items.filter((other) => other.id !== entry.id);
        showList(id, left, title, words, forget);
        box.open = left.length > 0;
      });
      item.append(text, remove);
      return item;
    }));
  }

  const REPEATS = { daily: "כל יום", workdays: "ימים א׳ עד ה׳", weekly: "כל שבוע" };
  const when = ({ at, repeat }) => {
    const time = new Date(at * 1000);
    const options = repeat && repeat !== "weekly" ? {} : { weekday: "long", day: "numeric", month: "numeric" };
    return [REPEATS[repeat], time.toLocaleString("he-IL", { ...options, hour: "2-digit", minute: "2-digit" })]
      .filter(Boolean).join(", ");
  };

  function showLists({ facts, reminders, routines }) {
    showList("facts", facts, (n) => (n ? `מה דאוס זוכר עליך (${n})` : "דאוס עוד לא זוכר עליך דבר."),
      (fact) => fact.content, (id) => api.forget_fact(id));
    showList("reminders", reminders, (n) => `תזכורות (${n})`,
      (reminder) => `${reminder.text} · ${when(reminder)}`, (id) => api.delete_reminder(id));
    showList("routines", routines, (n) => `שגרות (${n})`, (routine) => routine.phrase, (id) => api.delete_routine(id));
  }

  // Each connection is saved and tried on its own, without closing the settings.
  const PLAIN = { calendar: [], mail: ["mail_address", "mail_server"], home: ["home_id"] };
  const connections = [...form.querySelectorAll("[data-connection]")].map((box) => {
    const name = box.dataset.connection;
    const row = document.createElement("div");
    const said = document.createElement("p");
    const connect = document.createElement("button");
    const disconnect = document.createElement("button");
    said.setAttribute("aria-live", "polite");
    connect.type = disconnect.type = "button";
    connect.textContent = "חיבור ובדיקה";
    disconnect.textContent = "ניתוק";
    row.append(said, connect, disconnect);
    box.append(row);

    const show = (settings) => {
      for (const plain of PLAIN[name]) field[plain].value = settings[plain];
      field[name].value = "";
      field[name].placeholder = settings.has_key[name] ? "שמור" : "";
      disconnect.hidden = !settings.has_key[name];
    };
    const save = async (secret, clear) => {
      const changes = Object.fromEntries(PLAIN[name].map((plain) => [plain, clear ? "" : field[plain].value.trim()]));
      if (secret !== undefined) changes.api_keys = { [name]: secret };
      const settings = await api.save_settings(changes);
      apply(settings);
      show(settings);
    };
    connect.addEventListener("click", async () => {
      connect.disabled = true;
      said.textContent = "בודק...";
      await save(field[name].value.trim() || undefined, false);
      const { text, error } = await api.check_connection(name);
      said.textContent = text ?? error;
      connect.disabled = false;
    });
    disconnect.addEventListener("click", async () => {
      await save("", true);
      said.textContent = "נותק.";
    });
    return (settings) => { show(settings); said.textContent = ""; };
  });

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
      interrupt: field.interrupt.checked,
      camera: field.camera.checked,
      user_name: field.user_name.value.trim(),
      ...drafts,
    }));
    dialog.close();
  });

  return showSpeechModel;
}
