// Update button: next to the eye when a new version is out, and always in the settings.

const $ = (id) => document.getElementById(id);

export function setupUpdates(api) {
  const current = document.querySelector(".top-left bdi").textContent.slice(1);
  let available = "";
  let busy = false;

  const status = (text) => { $("version-text").textContent = text; };

  function show({ version, percent, error, opened }) {
    if (version !== undefined) available = version;
    busy = percent !== undefined;
    const progress = percent === 100 ? "מתקין ופותח מחדש..." : `מוריד עדכון: ${percent}%`;

    $("update").hidden = !available;
    $("update").disabled = $("check-update").disabled = busy;
    $("update").textContent = busy ? progress : error ? "העדכון נכשל. לנסות שוב" : `עדכון לגרסה ${available}`;
    $("update").title = error ?? "";
    $("check-update").textContent = available ? "עדכון" : "בדיקת עדכונים";
    $("check-update").classList.toggle("found", Boolean(available));

    if (busy) status(progress);
    else if (error) status(error);
    else if (opened) status("דף ההורדה נפתח בדפדפן.");
    else if (available) status(`גרסה ${available} זמינה. מותקנת ${current}.`);
    else if (version === "") status(`גרסה ${current} היא האחרונה.`);
    else status(`גרסה ${current}`);
  }

  function install() {
    if (busy) return;
    show({ percent: 0 });
    api.install_update();
  }

  $("update").addEventListener("click", install);
  $("check-update").addEventListener("click", async () => {
    if (available) return install();
    $("check-update").disabled = true;
    status("בודק...");
    show(await api.check_update());
  });
  show({});
  return show;
}
