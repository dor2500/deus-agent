// Terms of use: asked once before DEUS starts, and readable from the settings.

const $ = (id) => document.getElementById(id);

async function fill() {
  if ($("terms-text").childElementCount) return;
  const response = await fetch("/assets/terms.txt");
  if (!response.ok) throw new Error(`terms.txt: ${response.status}`);
  const blocks = (await response.text()).split(/\n+/).map((line) => line.trim()).filter(Boolean);
  $("terms-text").replaceChildren(...blocks.map((line) => {
    const heading = /^\d+\. /.test(line) || !/^(- |עודכן)|[.:]$/.test(line);
    const block = document.createElement(heading ? "h3" : "p");
    block.textContent = line;
    return block;
  }));
}

async function open(asking) {
  await fill();
  $("terms-lead").hidden = $("accept-terms").hidden = $("refuse-terms").hidden = !asking;
  $("close-terms").hidden = asking;
  $("terms").showModal();
  $("terms-text").scrollTop = 0;
  $("terms-text").focus();
}

export function setupTerms() {
  for (const id of ["open-terms", "privacy-terms"]) $(id).addEventListener("click", () => open(false));
  $("close-terms").addEventListener("click", () => $("terms").close());
}

/** Resolves once the user agrees. The only other way on is to close DEUS. */
export async function askTerms(api) {
  const dialog = $("terms");
  await open(true);
  await new Promise((resolve) => {
    let agreed = false;
    $("accept-terms").addEventListener("click", async () => {
      await api.accept_terms();
      agreed = true;
      dialog.close();
      resolve();
    });
    $("refuse-terms").addEventListener("click", () => api.close());
    // Escape does not count as an answer.
    dialog.addEventListener("cancel", (event) => { if (!agreed) event.preventDefault(); });
    dialog.addEventListener("close", () => { if (!agreed) dialog.showModal(); });
  });
}
