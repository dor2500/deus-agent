import { connected, preview } from "./bridge.js";
import { EyeHud } from "./eye.js";
import { Speech } from "./audio.js";
import { setupSettings } from "./settings.js";
import { setupUpdates } from "./updates.js";
import { setupPrivacy, showPrivacy } from "./privacy.js";
import { setupVoiceprint } from "./voiceprint.js";
import { askTerms, setupTerms } from "./terms.js";
import { takePicture } from "./camera.js";
import { Ears } from "./ears.js";
import { setupPhone } from "./phone.js";

const $ = (id) => document.getElementById(id);
const HINT = "הקש [רווח] או לחץ על העין כדי לדבר...";
const WAKE_HINT = "אמור \"דאוס\" או \"היי דאוס\", או לחץ על העין";
const HOLD_MS = 350;
const STATUS = {
  idle: "פעיל", listening: "מאזין", thinking: "מעבד נתונים", speaking: "מדבר", alert: "התראה",
};
const CAPTION = { listening: "מאזין...", thinking: "מעבד נתונים..." };

let api;
let settings;
let state = "idle";
let turn = 0;
let noticeTimer;
let waking = false;

const speech = new Speech(
  (text) => caption(text),
  (finishedTurn) => api.speech_finished(finishedTurn),
);
const ears = new Ears((spokenTurn, data) => api.hear(spokenTurn, data));
const hud = new EyeHud($("rings"), (count) => speech.bands(count), document.querySelector(".eye"));

function caption(text, hint = false) {
  $("caption").textContent = text;
  $("caption").classList.toggle("hint", hint);
}

const MUTED_HINT = "המיקרופון מושתק. אפשר לכתוב לי בלשונית \"שיחה\"";
const idleHint = () => (settings?.muted ? MUTED_HINT : waking ? WAKE_HINT : HINT);

function setState(next) {
  state = next;
  document.body.dataset.state = next;
  $("status").textContent = STATUS[next];
  hud.setState(next);
  clearTimeout(noticeTimer);
  if (next !== "speaking") { speech.stop(); ears.close(); }
  // Not yet on a Mac, where this was never tried.
  else if (settings?.interrupt && !settings.muted && settings.local_speech && !settings.mac && !preview) {
    speech.open();
    ears.open(turn, settings.microphone, speech.output);
  }
  if (next === "idle") caption(idleHint(), true);
  else if (CAPTION[next]) caption(CAPTION[next], true);
}

function addMessage(role, text) {
  const item = document.createElement("li");
  item.className = role;
  item.textContent = text;
  $("messages").append(item);
  $("messages").scrollTop = $("messages").scrollHeight;
}

const handlers = {
  state: (event) => { turn = event.turn; setState(event.state); },
  mic_level: (event) => hud.setLevel(event.level),
  message: (event) => addMessage(event.role, event.text),
  duck: ({ level }) => { if (state === "speaking") speech.duck(level); },
  speech: (event) => { if (event.turn === turn) speech.enqueue(event); },
  network: (event) => { $("traffic").textContent = event.online === null ? "רק במחשב" : event.online ? "מקוונת" : "מנותקת"; },
  visible: ({ visible }) => hud.setVisible(visible),
  wake: () => { speech.chime(); hud.eye?.splash(); },
  wake_status: (event) => {
    waking = event.active;
    if (state === "idle" && $("caption").classList.contains("hint")) caption(idleHint(), true);
  },
  speech_model: (event) => showSpeechModel(event),
  looking: () => { if (state === "thinking") caption("מסתכל על המסך...", true); },
  camera: async ({ id }) => {
    if (state === "thinking") caption("מסתכל במצלמה...", true);
    const { data = "", problem = "" } = await takePicture($("camera"));
    api.camera_picture(id, data, problem);
  },
  voiceprint: (event) => showVoiceprint(event),
  update: (event) => showUpdate(event),
  phone_paired: () => phonePaired(),
  notice: (event) => {
    caption(event.text);
    noticeTimer = setTimeout(() => {
      if (state === "alert") api.cancel();
      else if (state === "idle") caption(idleHint(), true);
    }, 6000);
  },
};

window.deus = { receive: (events) => events.forEach((event) => handlers[event.name]?.(event)) };

function applySettings(next) {
  settings = next;
  $("voice").value = next.speaker;
  $("volume").value = next.volume;
  speech.setVolume(next.volume);
  speech.setMetallic(next.metallic);
  $("pin").setAttribute("aria-pressed", next.always_on_top);
  showFullscreen(next.fullscreen);
  showPrivacy(next);
  if (next.muted) ears.close();
  if (state === "idle" && $("caption").classList.contains("hint")) caption(idleHint(), true);
  $("model").title = next.models[next.provider] || next.provider;
  const systemVoice = $("voice").querySelector("[value=windows]");
  systemVoice.hidden = !next.system_voice;
  if (next.mac) systemVoice.textContent = "קול: Mac";
  $("access").textContent = `${next.ready ? "גישה מאושרת" : "לא נמצאה בינה"} • מפתחות מוצפנים`;
}

const FULLSCREEN_ICON = { true: "M6 2.5V6H2.5m11 0H10V2.5m0 11V10h3.5m-11 0H6v3.5", false: "M2.5 6V2.5H6m4 0h3.5V6m0 4v3.5H10m-4 0H2.5V10" };

function showFullscreen(enabled) {
  const button = $("fullscreen");
  button.setAttribute("aria-pressed", enabled);
  button.title = enabled ? "יציאה ממסך מלא (F11)" : "מסך מלא (F11)";
  button.setAttribute("aria-label", enabled ? "יציאה ממסך מלא" : "מסך מלא");
  button.querySelector("path").setAttribute("d", FULLSCREEN_ICON[Boolean(enabled)]);
  // A full screen is not dragged.
  document.body.classList.toggle("fullscreen", Boolean(enabled));
}

function toggleFullscreen() {
  if (!settings) return;
  const enabled = !settings.fullscreen;
  settings.fullscreen = enabled;
  showFullscreen(enabled);
  api.set_fullscreen(enabled);
}

// Talking: a tap listens until silence, a hold listens until release.
let press = null;

function pressTalk() {
  speech.open();
  if (state === "listening") return api.finish_listening();
  if (state === "thinking") return api.cancel();
  press = { at: performance.now(), started: api.listen(false) };
}

async function releaseTalk() {
  if (!press) return;
  const { at, started } = press;
  press = null;
  const held = performance.now() - at >= HOLD_MS;
  await started;
  if (held) api.finish_listening();
  else api.enable_auto_stop();
}

function isTyping(target) {
  return target.closest("input, select, textarea, dialog") ||
    (target.closest("button") && target.id !== "eye");
}

function bindControls() {
  addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state !== "idle" && !$("settings").open) api.cancel();
    if (event.key === "F11") {
      event.preventDefault();
      if (!event.repeat) toggleFullscreen();
      return;
    }
    if (event.code !== "Space" || isTyping(event.target)) return;
    event.preventDefault();
    if (!event.repeat) pressTalk();
  });
  addEventListener("keyup", (event) => {
    if (event.code !== "Space" || isTyping(event.target)) return;
    event.preventDefault();
    releaseTalk();
  });
  $("eye").addEventListener("pointerdown", (event) => { if (event.button === 0) pressTalk(); });
  addEventListener("pointerup", releaseTalk);
  addEventListener("blur", releaseTalk);

  $("minimize").addEventListener("click", () => api.minimize());
  $("fullscreen").addEventListener("click", toggleFullscreen);
  $("close").addEventListener("click", () => {
    // The metal draws in and the eye shuts before the window goes.
    speech.stop();
    hud.eye?.sleep();
    setTimeout(() => api.close(), hud.eye ? 520 : 0);
  }, { once: true });
  $("pin").addEventListener("click", () => {
    const enabled = $("pin").getAttribute("aria-pressed") !== "true";
    settings.always_on_top = enabled;
    $("pin").setAttribute("aria-pressed", enabled);
    api.set_on_top(enabled);
  });

  $("voice").addEventListener("change", async (event) => {
    applySettings(await api.save_settings({ speaker: event.target.value }));
    event.target.blur();
  });
  $("volume").addEventListener("input", (event) => speech.setVolume(Number(event.target.value)));
  $("volume").addEventListener("change", async (event) => {
    applySettings(await api.save_settings({ volume: Number(event.target.value) }));
    event.target.blur();
  });

  $("toggle-history").addEventListener("click", () => {
    const open = $("history").classList.toggle("open");
    $("history").inert = !open;
    $("toggle-history").setAttribute("aria-expanded", open);
    if (open) $("text").focus();
    $("messages").scrollTop = $("messages").scrollHeight;
  });
  $("composer").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = $("text").value.trim();
    if (!text) return;
    speech.open();
    api.ask(text);
    $("text").value = "";
  });
  $("text").addEventListener("input", (event) => {
    if (event.target.value.length === 1) api.get_ready();
  });
  let armed;
  $("clear-history").addEventListener("click", async (event) => {
    const button = event.target;
    if (!armed) {
      button.textContent = "ללחוץ שוב למחיקה";
      armed = setTimeout(() => { armed = null; button.textContent = "מחיקת היסטוריה"; }, 3000);
      return;
    }
    clearTimeout(armed);
    armed = null;
    button.textContent = "מחיקת היסטוריה";
    await api.clear_history();
    $("messages").replaceChildren();
  });
}

// Dropping a file or a link would replace this page.
for (const name of ["dragover", "drop"]) addEventListener(name, (event) => event.preventDefault());

caption(HINT, true);
api = await connected;
const showSpeechModel = setupSettings(api, () => settings, applySettings);
const showVoiceprint = setupVoiceprint(api, () => settings, applySettings);
const showUpdate = setupUpdates(api);
const phonePaired = setupPhone(api, applySettings);
setupTerms();
setupPrivacy(api, () => settings, applySettings);
const start = await api.ready();
applySettings(start.settings);
if (!start.settings.terms_accepted) await askTerms(api);
bindControls();
start.history.forEach((message) => addMessage(message.role, message.content));

if (preview) {
  setState(preview);
  if (preview === "listening") setInterval(() => hud.setLevel(Math.random()), 90);
  if (preview === "speaking") {
    hud.getBands = (n) => Float32Array.from({ length: n }, (_, i) =>
      Math.abs(Math.sin(performance.now() / 170 + i * 0.7)) * (1 - i / n));
    caption("אני רואה את הדפוסים שאתה מפספס.");
  }
  if (preview === "alert") caption("אין חיבור לשירות. בדוק את הרשת.");
}
