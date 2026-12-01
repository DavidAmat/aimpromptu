"use strict";

// --- drafts of the "Mal" notes: kept in localStorage while typing, cleared once the server confirmed the save ---

function draftKey(card) {
  return `review-draft:${card.dataset.ds}:${card.dataset.crop ? "c" : "s"}:${card.dataset.crop || card.dataset.sample}`;
}
function store(op, key, value) {
  try {
    if (op === "get") return localStorage.getItem(key);
    if (op === "set") localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch (e) {
    /* no storage: the page still works */
  }
  return null;
}

function updateCounter() {
  const cards = [...document.querySelectorAll(".card")];
  const done = cards.filter((c) => ["bien", "mal", "cambiado"].includes(c.dataset.status)).length;
  const el = document.getElementById("pagecount");
  if (el) el.textContent = `En esta página: ${done} revisados de ${cards.length}`;
}

function openForms() {
  return [...document.querySelectorAll(".mal-form")].filter((f) => !f.hidden);
}

function updateSaveAll() {
  let btn = document.getElementById("save-all");
  const n = openForms().length;
  if (!btn && n === 0) return;
  if (!btn) {
    btn = document.createElement("button");
    btn.type = "button";
    btn.id = "save-all";
    document.body.appendChild(btn);
  }
  btn.hidden = n === 0;
  if (!btn.dataset.busy) btn.textContent = `Guardar todo (${n})`;
}

function openForm(card, text) {
  const form = card.querySelector(".mal-form");
  const area = form.querySelector("textarea");
  if (text !== undefined) area.value = text;
  form.hidden = false;
  updateSaveAll();
  return area;
}

function restoreDrafts() {
  document.querySelectorAll(".card").forEach((card) => {
    const d = store("get", draftKey(card));
    if (d !== null && d !== "") openForm(card, d);
  });
  updateSaveAll();
}

async function send(card, verdict, note) {
  const msg = card.querySelector(".msg");
  const buttons = card.querySelectorAll("button");
  buttons.forEach((b) => (b.disabled = true));
  msg.textContent = "";
  card.classList.remove("failed");
  try {
    const byCrop = !!card.dataset.crop;
    const res = await fetch(byCrop ? "/api/verdict-crop" : "/api/verdict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset: card.dataset.ds,
        ...(byCrop ? { crop: card.dataset.crop } : { sample: card.dataset.sample }),
        ann_sha1: card.dataset.sha,
        verdict,
        note: note || "",
      }),
    });
    if (!res.ok) throw new Error(`${res.status} ${(await res.text()).slice(0, 200)}`);
    const ans = await res.json();
    card.dataset.status = ans.status;
    card.querySelector(".verdict-state").outerHTML = ans.html;
    card.querySelector("button.bien").toggleAttribute("aria-pressed", ans.status === "bien");
    card.querySelector("button.mal").toggleAttribute("aria-pressed", ans.status === "mal");
    card.querySelector(".mal-form").hidden = true;
    store("remove", draftKey(card));
    updateCounter();
    updateSaveAll();
    return true;
  } catch (err) {
    card.classList.add("failed");
    msg.textContent = `No se guardó: ${err.message}. El texto sigue aquí. `;
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "retry";
    retry.textContent = "Reintentar";
    msg.appendChild(retry);
    return false;
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}

async function saveAll() {
  const btn = document.getElementById("save-all");
  btn.dataset.busy = "1";
  btn.disabled = true;
  let ok = 0;
  const errors = [];
  for (const form of openForms()) {
    const card = form.closest(".card");
    btn.textContent = `Guardando… ${ok + errors.length + 1}`;
    if (await send(card, "mal", form.querySelector("textarea").value)) ok++;
    else errors.push(card.querySelector(".sid").textContent);
  }
  delete btn.dataset.busy;
  btn.disabled = false;
  updateSaveAll();
  const out = document.getElementById("save-all-msg") || document.body.appendChild(Object.assign(
    document.createElement("div"), { id: "save-all-msg", role: "status" }));
  out.className = errors.length ? "err" : "ok";
  out.textContent = errors.length
    ? `${ok} guardados; ${errors.length} con error: ${errors.join(", ")}`
    : `${ok} guardados`;
  out.hidden = false;
  clearTimeout(out.timer);
  if (!errors.length) out.timer = setTimeout(() => (out.hidden = true), 6000);
}

async function markRest() {
  const cards = [...document.querySelectorAll(".card")].filter((c) => c.dataset.status === "sin-revisar");
  if (!cards.length) return alert("No hay compases sin revisar en esta página.");
  if (!confirm(`Marcar como bien ${cards.length} sin revisar de esta página?`)) return;
  let fail = 0;
  for (const card of cards) if (!(await send(card, "bien"))) fail++;
  alert(fail ? `${cards.length - fail} marcados, ${fail} con error` : `${cards.length} marcados como bien`);
}

document.addEventListener("click", (ev) => {
  const t = ev.target;
  const zoom = document.getElementById("zoom");
  if (zoom.contains(t)) {
    zoom.hidden = true;
    zoom.innerHTML = "";
    return;
  }
  if (t.matches("img.zoomable")) {
    const img = document.createElement("img");
    img.src = t.src;
    img.alt = t.alt;
    // as wide as the window, at most twice the size of the card's (the drawing keeps the crop's staff space)
    const base = Number(t.getAttribute("width")) || t.naturalWidth;
    img.width = Math.round(Math.min(window.innerWidth - 40, base * 2));
    zoom.appendChild(img);
    zoom.hidden = false;
    return;
  }
  if (t.matches("#save-all")) return void saveAll();
  if (t.matches("#bien-rest")) return void markRest();
  const card = t.closest(".card");
  if (!card) return;
  if (t.matches("button.bien")) send(card, "bien");
  else if (t.matches("button.mal")) openForm(card).focus();
  else if (t.matches("button.retry")) send(card, "mal", card.querySelector(".mal-form textarea").value);
  else if (t.matches("button.cancel")) {
    // cancel closes the form but keeps the typed text as a draft
    card.querySelector(".mal-form").hidden = true;
    updateSaveAll();
  }
});

document.addEventListener("submit", (ev) => {
  const form = ev.target.closest(".mal-form");
  if (!form) return;
  ev.preventDefault();
  send(form.closest(".card"), "mal", form.querySelector("textarea").value);
});

document.addEventListener("keydown", (ev) => {
  const zoom = document.getElementById("zoom");
  if (ev.key === "Escape" && !zoom.hidden) {
    zoom.hidden = true;
    zoom.innerHTML = "";
  }
  if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey) && ev.target.matches(".mal-form textarea")) {
    ev.preventDefault();
    ev.target.form.requestSubmit();
  }
});

document.addEventListener("input", (ev) => {
  if (!ev.target.matches(".mal-form textarea")) return;
  const card = ev.target.closest(".card");
  if (ev.target.value) store("set", draftKey(card), ev.target.value);
  else store("remove", draftKey(card));
});

window.addEventListener("beforeunload", (ev) => {
  if (openForms().some((f) => f.querySelector("textarea").value.trim())) ev.preventDefault();
});

restoreDrafts();
updateCounter();
