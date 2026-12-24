// The conversation, settings and privacy screens.

const $ = (id) => document.getElementById(id);
const CONFIRM_MS = 6000;
const REPEATS = { daily: "כל יום", workdays: "ימים א׳ עד ה׳", weekly: "כל שבוע" };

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

/** A button that acts only on a second press. */
function twice(button, question, act) {
  const label = button.textContent;
  let armed;
  const disarm = () => {
    clearTimeout(armed);
    armed = undefined;
    button.textContent = label;
    $("erase-note").textContent = "";
  };
  button.addEventListener("click", () => {
    if (armed) {
      disarm();
      return act();
    }
    button.textContent = "כן, למחוק";
    $("erase-note").textContent = question;
    armed = setTimeout(disarm, CONFIRM_MS);
  });
  button.closest("dialog").addEventListener("close", disarm);
}

export function setupPanels(api, getSettings, apply) {
  const save = async (changes) => apply(await api.save_settings(changes));
  const say = (text) => { $("computer-note").textContent = text; };

  for (const button of document.querySelectorAll("dialog .close")) {
    button.addEventListener("click", () => button.closest("dialog").close());
  }

  $("open-history").addEventListener("click", () => {
    $("history").showModal();
    $("messages").scrollTop = $("messages").scrollHeight;
  });

  // -- Settings --

  function showComputer(computer) {
    $("forget").hidden = !computer.paired;
    $("by-text").hidden = computer.paired && !computer.refused;
    $("scan").textContent = computer.paired ? "חיבור למחשב אחר" : "סריקת קוד";
    if (!computer.paired) say("במחשב, פתח את דאוס, ובהגדרות תחת \"דאוס בטלפון\" לחץ \"חיבור טלפון\". התשובות יגיעו מהחשבונות שכבר מחוברים שם, בלי מפתח API.");
    else if (computer.refused) say(`${computer.title} כבר לא מכיר את הטלפון הזה. סרוק קוד חדש.`);
    else if (!computer.online) say(`${computer.title} לא זמין. ודא שהוא דלוק, שדאוס פועל בו, ושאתם באותה רשת.`);
    else if (!computer.ready) say(`מחובר אל ${computer.title}, אבל דאוס לא מצא בו בינה מחוברת.`);
    else say(`מחובר אל ${computer.title}.`);
  }

  function showReminders(reminders) {
    $("reminders").hidden = !reminders.length;
    $("reminders").querySelector("ul").replaceChildren(...reminders.map(({ id, text, at, repeat }) => {
      const day = repeat && repeat !== "weekly" ? {} : { weekday: "long", day: "numeric", month: "numeric" };
      const when = [REPEATS[repeat], new Date(at).toLocaleString("he-IL", { ...day, hour: "2-digit", minute: "2-digit" })].filter(Boolean).join(", ");
      const item = row(text, when);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "מחיקה";
      remove.setAttribute("aria-label", `מחיקת "${text}"`);
      remove.addEventListener("click", async () => {
        await api.delete_reminder(id);
        showReminders((await api.get_settings()).reminders);
      });
      item.append(remove);
      return item;
    }));
  }

  async function openSettings() {
    const settings = await api.get_settings();
    apply(settings);
    $("handoff").replaceChildren(
      new Option(settings.assistants.length ? `אוטומטי (${settings.assistants[0].title})` : "לא נמצאה אפליקציית בינה", "auto"),
      ...settings.assistants.map(({ id, title }) => new Option(title, id)), new Option("לשום מקום", "none"));
    $("handoff").value = settings.handoff;
    if (!$("handoff").value) $("handoff").value = "none";
    $("speaker").value = settings.speaker;
    $("rate").value = settings.rate;
    $("metallic").checked = settings.metallic;
    $("continuous").checked = settings.continuous;
    $("version").textContent = `גרסה ${settings.version}`;
    showReminders(settings.reminders);
    if (!$("settings").open) $("settings").showModal();
  }

  $("open-settings").addEventListener("click", openSettings);
  $("computer").addEventListener("click", openSettings);
  for (const id of ["handoff", "speaker"]) $(id).addEventListener("change", (event) => save({ [id]: event.target.value }));
  for (const id of ["metallic", "continuous"]) $(id).addEventListener("change", (event) => save({ [id]: event.target.checked }));
  $("rate").addEventListener("change", (event) => save({ rate: Number(event.target.value) }));

  async function connect(way) {
    say("מתחבר...");
    const { title, error, cancelled } = await way;
    apply(await api.get_settings());
    if (error) say(error);
    else if (!cancelled) {
      say(`מחובר אל ${title}.`);
      $("code").value = "";
      $("by-text").open = false;
    }
  }
  $("scan").addEventListener("click", () => connect(api.scan_code()));
  $("pair").addEventListener("click", () => connect(api.pair($("code").value)));
  $("connect").addEventListener("click", openSettings);
  $("forget").addEventListener("click", async () => apply(await api.forget_computer()));

  // -- Privacy --

  $("open-privacy").addEventListener("click", async () => {
    const settings = await api.get_settings();
    apply(settings);
    const { computer, assistants, handoff } = settings;
    const app = handoff === "auto" ? assistants[0]?.title : assistants.find(({ id }) => id === handoff)?.title;
    $("flows").replaceChildren(
      row("השיחה, ותמונות כשביקשת", computer.paired ? "מוצפנת למחשב שלך, ומשם לבינה שבחרת בו" : "לא נשלחת למחשב", computer.paired),
      row("סוללה ושמות האפליקציות", computer.paired ? "יחד עם השיחה" : "נשאר בטלפון", computer.paired),
      row("אירועים מהיומן", computer.paired ? "יחד עם השיחה, רק כשביקשת" : "נשאר בטלפון", computer.paired),
      row("אנשי קשר", "החיפוש בטלפון. שמות נשלחים רק כשכמה מתאימים", computer.paired),
      row("הקול שלך", settings.muted ? "המיקרופון מושתק" : "לזיהוי הדיבור של הטלפון, בדרך כלל Google", !settings.muted),
      row("כשהמחשב לא זמין", app ? `השאלה נפתחת ב-${app}` : "השאלה לא נשלחת", Boolean(app)),
    );
    $("kept").replaceChildren(row("הודעות בשיחה", settings.messages), row("תזכורות", settings.reminders.length), row("מפתח המחשב, מוצפן", computer.paired ? 1 : 0));
    $("keep-days").value = settings.keep_days;
    $("privacy").showModal();
  });
  $("keep-days").addEventListener("change", (event) => save({ keep_days: Number(event.target.value) }));
  twice($("clear-history"), "השיחה תימחק מהטלפון. במחשב היא נשארת.", async () => {
    await api.clear_history();
    $("messages").replaceChildren();
    $("privacy").close();
  });
  twice($("erase"), "יימחקו השיחה, התזכורות, ההגדרות והחיבור למחשב, ודאוס ייסגר. אי אפשר לשחזר.", () => api.erase_everything());

  return { showComputer };
}
