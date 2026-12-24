// Teaching DEUS the user's voice: four sentences to read aloud, in the settings.

const $ = (id) => document.getElementById(id);

export function setupVoiceprint(api, getSettings, apply) {
  const box = $("voiceprint");
  const said = $("voiceprint-said");
  let busy = false;
  let began = false; // Some sentences were already heard.

  const say = (text, small) => {
    said.textContent = text;
    said.classList.toggle("sentence", Boolean(small));
    if (!small) return;
    const line = document.createElement("small");
    line.textContent = small;
    said.prepend(line);
  };

  function show() {
    const { has_key: { voice: learned }, only_me: onlyMe } = getSettings();
    box.querySelector("summary").textContent = !learned ? "ללמד את דאוס את הקול שלך"
      : onlyMe ? "דאוס עונה רק לקול שלך" : "דאוס מכיר את הקול שלך, ועונה לכולם";
    $("only-me").checked = onlyMe;
    $("only-me").parentElement.hidden = !learned || busy;
    $("forget-voice").hidden = !learned || busy;
    $("learn-voice").textContent = busy ? "ביטול" : began ? "לנסות שוב" : learned ? "ללמד מחדש" : "התחלה";
  }

  async function save(changes) {
    apply(await api.save_settings(changes));
    show();
  }

  function stop() {
    if (busy) api.stop_learning();
    busy = began = false;
    say("");
    show();
  }

  $("learn-voice").addEventListener("click", () => {
    if (busy) return stop();
    api.learn_voice(!began);
    busy = true;
    say("מתכונן...");
    show();
  });
  $("only-me").addEventListener("change", (event) => { say(""); save({ only_me: event.target.checked }); });
  $("forget-voice").addEventListener("click", async () => {
    await save({ api_keys: { voice: "" }, only_me: false });
    say("טביעת הקול נמחקה.");
  });
  $("open-settings").addEventListener("click", () => { box.open = false; stop(); });
  $("settings").addEventListener("close", stop);

  return async ({ step, of, sentence, percent, error, done }) => {
    if (!busy) return; // Cancelled in the meantime.
    if (percent !== undefined) say(`מוריד את זיהוי הקול, 27MB, פעם אחת: ${percent}%`);
    if (sentence) {
      began = true;
      say(sentence, `משפט ${step} מתוך ${of}. קרא בקול רגיל:`);
    }
    if (error) say(error);
    if (error || done) busy = false;
    if (done) {
      began = false;
      say("למדתי. מעכשיו אענה רק לקול שלך.");
      apply(await api.get_settings());
    }
    show();
  };
}
