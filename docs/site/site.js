// Landing page: the app's own HUD (eye.js) and voice player (audio.js).
import { EyeHud } from "./eye.js";
import { Speech } from "./audio.js";

const $ = (id) => document.getElementById(id);
const EXPLAIN = {
  idle: "בהמתנה המתכת הנוזלית זורמת סביב העין, ומדי פעם היא ממצמצת.",
  listening: "בזמן האזנה האישון מתרחב ויוצאים מהעין גלים. ככל שמדברים חזק יותר, הם חזקים וצפופים יותר.",
  thinking: "בזמן חשיבה קשתות נעות בכיוונים מנוגדים, וסורק מקיף את העין.",
  speaking: "כשדאוס מדבר, המתכת מתפרצת והפסים זזים לפי הקול שלו.",
  alert: "כשמשהו משתבש הכול נצבע באדום, והסיבה מוצגת מתחת לעין.",
};

let state = "idle";
let voice;
const speech = new Speech((text) => { $("caption").textContent = text; }, () => setState("idle"));

// Without audio, the "speaking" preview uses a synthetic spectrum.
const hud = new EyeHud($("rings"), (count) => speech.playing
  ? speech.bands(count)
  : Float32Array.from({ length: count }, (_, i) =>
      Math.abs(Math.sin(performance.now() / 170 + i * 0.7)) * (1 - i / count)),
  document.querySelector(".eye"));

function setState(next) {
  state = next;
  speech.stop();
  document.body.dataset.state = next;
  hud.setState(next);
  $("caption").textContent = "";
  $("explain").textContent = EXPLAIN[next];
  $("hear").textContent = "לשמוע אותו";
  for (const tab of document.querySelectorAll("[data-set]")) {
    tab.setAttribute("aria-pressed", tab.dataset.set === next);
  }
}

async function hear() {
  if (speech.playing) return setState("idle");
  speech.open();
  try {
    voice ??= fetch("site/voice.mp3").then(async (response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const bytes = new Uint8Array(await response.arrayBuffer());
      return btoa(Array.from(bytes, (byte) => String.fromCharCode(byte)).join(""));
    });
    const audio = await voice;
    setState("speaking");
    $("hear").textContent = "עצירה";
    speech.enqueue({ audio, text: "אני דאוס. דבר אליי, ואענה.", last: true });
  } catch (error) {
    voice = undefined;
    console.error(error);
    $("caption").textContent = "הקול לא נטען. נסה שוב.";
  }
}

$("hear").addEventListener("click", hear);
$("eye").addEventListener("click", hear);
for (const tab of document.querySelectorAll("[data-set]")) {
  tab.addEventListener("click", () => setState(tab.dataset.set));
}
setInterval(() => { if (state === "listening") hud.setLevel(0.25 + Math.random() * 0.75); }, 110);
setState("idle");
