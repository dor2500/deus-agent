// The phone part of the settings: the switch, the pairing code and the paired phones.

const $ = (id) => document.getElementById(id);
const QUIET = 4; // Empty squares that a scanner needs around the code.
const SCALE = 6;
const CODE_MS = 300000;
const FIREWALL = "אם Windows שואל, אשר לדאוס גישה לרשת.";

function draw(rows) {
  const canvas = $("phone-code");
  canvas.width = canvas.height = (rows.length + QUIET * 2) * SCALE;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#000";
  rows.forEach((row, y) => [...row].forEach((dot, x) => {
    if (dot === "1") ctx.fillRect((x + QUIET) * SCALE, (y + QUIET) * SCALE, SCALE, SCALE);
  }));
}

export function setupPhone(api, apply) {
  let code = "";
  let expiry;

  const say = (text) => { $("phone-note").textContent = text; };
  const hideCode = () => { clearTimeout(expiry); code = ""; $("pairing").hidden = true; };

  function show(settings) {
    $("phone-link").checked = settings.phone_link;
    $("phone").toggleAttribute("data-mac", settings.mac);
    $("phones").replaceChildren(...settings.phones.map(({ id, name }) => {
      const item = document.createElement("li");
      const text = document.createElement("span");
      const remove = document.createElement("button");
      text.textContent = name;
      remove.type = "button";
      remove.textContent = "ניתוק";
      remove.setAttribute("aria-label", `ניתוק ${name}`);
      remove.addEventListener("click", async () => {
        await api.remove_phone(id);
        refresh();
      });
      item.append(text, remove);
      return item;
    }));
  }

  async function refresh() {
    const settings = await api.get_settings();
    apply(settings);
    show(settings);
  }

  $("phone").addEventListener("toggle", () => {
    if ($("phone").open) refresh();
    else { hideCode(); say(""); }
  });
  $("settings").addEventListener("close", () => { $("phone").open = false; });

  /** Returns whether the connection is now as asked. */
  async function turn(on) {
    hideCode();
    say("");
    const { error, settings } = await api.switch_phone(on);
    apply(settings);
    show(settings);
    if (error) say(error);
    else if (on && !settings.mac) say(FIREWALL);
    return !error;
  }

  $("phone-link").addEventListener("change", (event) => turn(event.target.checked));

  $("pair-phone").addEventListener("click", async () => {
    if (!$("phone-link").checked && !await turn(true)) return;
    const offer = await api.pair_phone();
    if (offer.error) return say(offer.error);
    code = offer.code;
    draw(offer.rows);
    $("pairing").hidden = false;
    say("בטלפון, פתח את דאוס, הקש על \"חיבור למחשב\" וסרוק. הקוד טוב לטלפון אחד ולחמש דקות. אל תראה אותו לאחרים. " + ($("phone").hasAttribute("data-mac") ? "" : FIREWALL));
    $("pairing").scrollIntoView({ block: "center" });
    clearTimeout(expiry);
    expiry = setTimeout(() => { hideCode(); say("הקוד פג. אפשר ליצור חדש."); }, CODE_MS);
  });

  $("copy-code").addEventListener("click", async () => {
    await navigator.clipboard.writeText(code);
    say("הקוד הועתק. הדבק אותו באפליקציה.");
  });

  /** A phone was just connected. */
  return () => {
    hideCode();
    say("הטלפון חובר.");
    refresh();
  };
}
