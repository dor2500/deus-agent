import { api, listenTo } from "./bridge.js";
import { EyeHud } from "./eye.js";
import { Speech } from "./audio.js";
import { askTerms, setupTerms } from "./terms.js";
import { setupPanels } from "./panels.js";
import { takePicture } from "./camera.js";

const $ = (id) => document.getElementById(id);
const HOLD_MS = 350;
const STATUS = { idle: "פעיל", listening: "מאזין", thinking: "מעבד נתונים", speaking: "מדבר", alert: "התראה" };
const CAPTION = { listening: "מאזין...", thinking: "מעבד נתונים..." };
const NOTICE_MS = 6000;

let settings;
let state = "idle";
let turn = 0;
let noticeTimer;

const speech = new Speech((text) => caption(text), (finished) => api.speech_finished(finished));
const hud = new EyeHud($("rings"), (count) => speech.bands(count), document.querySelector(".eye"));

function caption(text, hint = false) {
  $("caption").textContent = text;
  $("caption").classList.toggle("hint", hint);
}

const idleHint = () => (settings?.muted ? "המיקרופון מושתק. אפשר לכתוב לי ב\"שיחה\"" : "גע בעין כדי לדבר");

function setState(next) {
  state = next;
  document.body.dataset.state = next;
  $("status").textContent = STATUS[next];
  hud.setState(next);
  clearTimeout(noticeTimer);
  if (next !== "speaking") speech.stop();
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

function showComputer(computer) {
  settings.computer = computer;
  const words = !computer.paired ? "לא חובר" : computer.refused ? "צריך לחבר מחדש" : !computer.online ? "לא זמין" : computer.ready ? "מחובר" : "מחובר, בלי בינה";
  $("computer").textContent = `מחשב: ${words}`;
  $("computer").classList.toggle("on", computer.online && computer.ready);
  $("connect").hidden = computer.paired && !computer.refused;
  panels.showComputer(computer);
}

const handlers = {
  state: (event) => { turn = event.turn; setState(event.state); },
  mic_level: (event) => hud.setLevel(event.level),
  partly: (event) => { if (state === "listening" && event.text) caption(event.text); },
  message: (event) => addMessage(event.role, event.text),
  speech: (event) => { if (event.turn === turn) speech.enqueue(event); },
  wake: () => { speech.chime(); hud.eye?.splash(); },
  computer: (event) => showComputer(event),
  camera: async ({ id, front }) => {
    if (state === "thinking") caption("מסתכל במצלמה...", true);
    api.camera_picture(id, await takePicture($("camera"), front));
  },
  notice: (event) => {
    caption(event.text);
    noticeTimer = setTimeout(() => {
      if (state === "alert") api.cancel();
      else if (state === "idle") caption(idleHint(), true);
    }, NOTICE_MS);
  },
};
listenTo((event) => handlers[event.name]?.(event));

function applySettings(next) {
  settings = next;
  speech.setMetallic(next.metallic);
  $("mute").setAttribute("aria-pressed", next.muted);
  $("mute").setAttribute("aria-label", next.muted ? "הפעלת המיקרופון" : "השתקת המיקרופון");
  if (state === "idle" && $("caption").classList.contains("hint")) caption(idleHint(), true);
  showComputer(next.computer);
}

// Talking: a tap listens until silence, a hold listens until release.
let press = null;

function pressTalk() {
  speech.open();
  if (state === "listening") return api.finish_listening();
  if (state === "thinking") return api.cancel();
  press = { at: performance.now() };
  api.listen();
}

function releaseTalk() {
  if (press && performance.now() - press.at >= HOLD_MS) api.finish_listening();
  press = null;
}

$("eye").addEventListener("pointerdown", pressTalk);
$("eye").addEventListener("contextmenu", (event) => event.preventDefault());
addEventListener("pointerup", releaseTalk);
addEventListener("pointercancel", releaseTalk);
$("mute").addEventListener("click", async () => applySettings(await api.save_settings({ muted: !settings.muted })));

$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text) return;
  speech.open();
  api.ask(text);
  $("text").value = "";
});
$("text").addEventListener("input", (event) => { if (event.target.value.length === 1) api.get_ready(); });

window.deus = {
  /** The phone's back button. True when it closed something here. */
  back() {
    const open = [...document.querySelectorAll("dialog[open]")].at(-1);
    if (!open || !$("accept-terms").hidden && open.id === "terms") return false;
    open.close();
    return true;
  },
};

const panels = setupPanels(api, () => settings, applySettings);
setupTerms();
speech.setVolume(1); // The phone's own buttons set the volume.
caption(idleHint(), true);
const start = await api.ready();
applySettings(start.settings);
start.history.forEach((message) => addMessage(message.role, message.content));
if (!start.settings.terms_accepted) {
  await askTerms(api);
  applySettings(await api.get_settings());
}
