"use strict";

async function send(card, verdict, note) {
  const msg = card.querySelector(".msg");
  const buttons = card.querySelectorAll("button");
  buttons.forEach((b) => (b.disabled = true));
  msg.textContent = "";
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
    return true;
  } catch (err) {
    msg.textContent = `No se guardó: ${err.message}. Vuelve a intentarlo.`;
    return false;
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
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
  const card = t.closest(".card");
  if (!card) return;
  if (t.matches("button.bien")) send(card, "bien");
  else if (t.matches("button.mal")) {
    const form = card.querySelector(".mal-form");
    form.hidden = false;
    form.querySelector("textarea").focus();
  } else if (t.matches("button.cancel")) card.querySelector(".mal-form").hidden = true;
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
