// The privacy screen, the microphone switch and the badge that shows what is on.

const $ = (id) => document.getElementById(id);
const ERASE = "מחיקת הכול";
const CONFIRM_MS = 6000;

function row(what, value, outside) {
  const item = document.createElement("li");
  const name = document.createElement("span");
  const where = document.createElement("b");
  name.textContent = what;
  where.textContent = value;
  if (outside !== undefined) item.className = outside ? "outside" : "here";
  item.append(name, where);
  return item;
}

export function showPrivacy(settings) {
  const words = [settings.private && "מצב פרטי", settings.local_only && "הכול במחשב", settings.muted && "מיקרופון מושתק"].filter(Boolean);
  $("private-badge").textContent = words.join(" • ");
  $("private-badge").hidden = !words.length;
  const label = settings.muted ? "הפעלת המיקרופון" : "השתקת המיקרופון";
  $("mute").setAttribute("aria-pressed", settings.muted);
  $("mute").setAttribute("aria-label", label);
  $("mute").title = label;
}

export function setupPrivacy(api, getSettings, apply) {
  const dialog = $("privacy");

  async function refresh() {
    const settings = getSettings();
    $("private").checked = settings.private;
    $("local-only").checked = settings.local_only;
    $("keep-days").value = settings.keep_days;
    const { flows, kept, folder } = await api.get_privacy();
    $("flows").replaceChildren(...flows.map(({ what, where, outside }) => row(what, where, outside)));
    $("kept").replaceChildren(...kept.map(({ what, count }) => row(what, count)));
    $("data-folder").querySelector("bdi").textContent = folder;
  }

  async function save(changes) {
    apply(await api.save_settings(changes));
    if (dialog.open) await refresh();
  }

  $("open-privacy").addEventListener("click", async () => {
    await refresh();
    dialog.showModal();
  });
  $("close-privacy").addEventListener("click", () => dialog.close());
  $("private").addEventListener("change", (event) => save({ private: event.target.checked }));
  $("local-only").addEventListener("change", (event) => save({ local_only: event.target.checked }));
  $("keep-days").addEventListener("change", (event) => save({ keep_days: Number(event.target.value) }));
  $("mute").addEventListener("click", (event) => {
    save({ muted: !getSettings().muted });
    event.currentTarget.blur();
  });

  let armed;
  const disarm = () => {
    clearTimeout(armed);
    armed = undefined;
    $("erase").textContent = ERASE;
    $("erase-note").textContent = "";
  };
  $("erase").addEventListener("click", async () => {
    if (!armed) {
      $("erase").textContent = "כן, למחוק";
      $("erase-note").textContent = "יימחקו השיחות, הזיכרונות, התזכורות, השגרות, המפתחות, ההגדרות והיומן הטכני, ודאוס ייסגר. אי אפשר לשחזר.";
      $("erase").scrollIntoView({ block: "end" });
      armed = setTimeout(disarm, CONFIRM_MS);
      return;
    }
    clearTimeout(armed);
    $("erase").disabled = true;
    try {
      await api.erase_everything();
    } catch {
      $("erase").disabled = false;
      disarm();
      $("erase-note").textContent = "המחיקה לא הושלמה. נסה שוב.";
    }
  });
  dialog.addEventListener("close", disarm);
}
