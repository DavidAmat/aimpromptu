"use strict";
const $ = (id) => document.getElementById(id);
const SOURCES = { auto: "automático", haiku: "IA", user: "tú" };
const STATUSES = { auto: "automático", "to-review": "por revisar", accepted: "aceptado", rejected: "rechazado" };
const SPLITS = { train: "train", val: "val", test: "test" };
const BATCH = 48;
const FILTERS = ["categoria", "subgrupo", "rasgo", "source", "status", "split"];

let D = null;          // the set as the server sent it
let marks = {};        // id -> {mark, comment}
let shown = [];        // samples passing the filters
let rendered = 0;
let setName = new URLSearchParams(location.search).get("set") || "main";
const catName = {}, subName = {}, rasgoName = {};

function toast(msg) {
  let t = $("toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; document.body.appendChild(t); }
  t.textContent = msg;
  clearTimeout(t._h);
  t._h = setTimeout(() => t.remove(), 4000);
}

async function load() {
  const r = await fetch("/api/set?set=" + encodeURIComponent(setName));
  if (!r.ok) { toast("No se puede cargar el conjunto " + setName); return; }
  D = await r.json();
  marks = D.marks;
  for (const c of D.categorias) {
    catName[c.slug] = c.name;
    for (const s of c.subgrupos) subName[c.slug + "/" + s.slug] = s.name;
    for (const x of c.rasgos) rasgoName[c.slug + "/" + x.slug] = x.name;
  }
  const sets = $("f-set");
  sets.innerHTML = "";
  for (const n of D.sets) sets.add(new Option(n === "main" ? "principal" : n, n));
  sets.value = setName;
  fillOptions();
  readUrl();
  buildLegend();
  apply();
}

function opts(sel, items, allLabel) {
  const cur = sel.value;
  sel.innerHTML = "";
  sel.add(new Option(allLabel, ""));
  for (const [v, t] of items) sel.add(new Option(t, v));
  sel.value = [...sel.options].some((o) => o.value === cur) ? cur : "";
}

function fillOptions() {
  const S = D.samples;
  const uniq = (f) => [...new Set(S.map(f))];
  opts($("f-categoria"), D.categorias.filter((c) => S.some((s) => s.categoria === c.slug)).map((c) => [c.slug, c.name]), "todas");
  opts($("f-source"), uniq((s) => s.source).map((v) => [v, SOURCES[v] || v]), "todos");
  opts($("f-status"), uniq((s) => s.status).map((v) => [v, STATUSES[v] || v]), "todos");
  opts($("f-split"), uniq((s) => s.split).filter(Boolean).map((v) => [v, SPLITS[v] || v]), "todas");
  fillDependent();
}

// subgrupo and rasgo depend on the categoría
function fillDependent() {
  const cat = $("f-categoria").value;
  const S = D.samples.filter((s) => !cat || s.categoria === cat);
  const subs = [], seen = new Set();
  for (const s of S) {
    const k = s.categoria + "/" + s.subgrupo;
    if (!seen.has(k)) { seen.add(k); subs.push([k, (cat ? "" : (catName[s.categoria] || s.categoria) + ": ") + (subName[k] || s.subgrupo)]); }
  }
  opts($("f-subgrupo"), subs, "todos");
  const ras = [], seenR = new Set();
  for (const s of S) for (const r of s.rasgos || []) {
    const k = s.categoria + "/" + r;
    if (!seenR.has(k)) { seenR.add(k); ras.push([k, (cat ? "" : (catName[s.categoria] || s.categoria) + ": ") + (rasgoName[k] || r)]); }
  }
  opts($("f-rasgo"), ras, "todos");
}

function readUrl() {
  const p = new URLSearchParams(location.search);
  for (const f of FILTERS) { const v = p.get(f); if (v) $("f-" + f).value = v; }
  if ($("f-categoria").value) { const sub = p.get("subgrupo"), ras = p.get("rasgo"); fillDependent(); $("f-subgrupo").value = sub || ""; $("f-rasgo").value = ras || ""; }
  $("f-marked").checked = p.get("marked") === "1";
  $("f-boxes").checked = p.get("boxes") !== "0";
  $("f-texto").checked = p.get("texto") !== "0";
  $("f-tags").checked = p.get("etiquetas") !== "0";
}

function writeUrl() {
  const p = new URLSearchParams();
  if (setName !== "main") p.set("set", setName);
  for (const f of FILTERS) if ($("f-" + f).value) p.set(f, $("f-" + f).value);
  if ($("f-marked").checked) p.set("marked", "1");
  if (!$("f-boxes").checked) p.set("boxes", "0");
  if (!$("f-texto").checked) p.set("texto", "0");
  if (!$("f-tags").checked) p.set("etiquetas", "0");
  const q = p.toString();
  history.replaceState(null, "", location.pathname + (q ? "?" + q : ""));
}

function passes(s, skip) {
  const v = (f) => (f === skip ? "" : $("f-" + f).value);
  if (v("categoria") && s.categoria !== v("categoria")) return false;
  if (v("subgrupo") && s.categoria + "/" + s.subgrupo !== v("subgrupo")) return false;
  if (v("rasgo") && !(s.rasgos || []).some((r) => s.categoria + "/" + r === v("rasgo"))) return false;
  if (v("source") && s.source !== v("source")) return false;
  if (v("status") && s.status !== v("status")) return false;
  if (v("split") && s.split !== v("split")) return false;
  if ($("f-marked").checked && !marks[s.id]) return false;
  return true;
}

function apply() {
  writeUrl();
  document.body.classList.toggle("nobox", !$("f-boxes").checked);
  document.body.classList.toggle("notexto", !$("f-texto").checked);
  document.body.classList.toggle("notags", !$("f-tags").checked);
  shown = D.samples.filter((s) => passes(s, ""));
  chips();
  $("grid").innerHTML = "";
  rendered = 0;
  more();
  $("empty").hidden = shown.length > 0;
  const nm = Object.keys(marks).length;
  $("count").textContent = `${shown.length} de ${D.samples.length} · ${nm} marcadas`;
}

function chips() {
  const counts = new Map();
  for (const s of D.samples) if (passes(s, "subgrupo")) {
    const k = s.categoria + "/" + s.subgrupo;
    counts.set(k, (counts.get(k) || 0) + 1);
  }
  const cur = $("f-subgrupo").value;
  const box = $("chips");
  box.innerHTML = "";
  const all = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  for (const [k, n] of all) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (k === cur ? " on" : "");
    const [c] = k.split("/");
    b.innerHTML = "";
    const name = (subName[k] || k) + ($("f-categoria").value ? "" : " (" + (catName[c] || c) + ")");
    b.append(name + " ");
    const bb = document.createElement("b"); bb.textContent = n; b.append(bb);
    b.onclick = () => { if (!$("f-categoria").value) { $("f-categoria").value = c; fillDependent(); } $("f-subgrupo").value = k === cur ? "" : k; apply(); };
    box.appendChild(b);
  }
}

function buildLegend() {
  const used = new Set();
  for (const s of D.samples) for (const b of s.boxes || []) used.add(b.label);
  const lg = $("legend");
  lg.innerHTML = "";
  const labels = Object.keys(D.labels).filter((l) => used.has(l));
  for (const l of labels) {
    const sp = document.createElement("span");
    const sw = document.createElement("i"); sw.className = "sw"; sw.style.borderColor = D.labels[l];
    sp.append(sw, l);
    lg.appendChild(sp);
  }
  const d = document.createElement("span");
  const sw = document.createElement("i"); sw.className = "sw dash"; sw.style.borderColor = "#888";
  d.append(sw, "no principal (discontinua)");
  lg.appendChild(d);
}

const NS = "http://www.w3.org/2000/svg";
function svgEl(name, attrs) {
  const e = document.createElementNS(NS, name);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  return e;
}

// The boxes of one tile, drawn in screen pixels (so that a line is 3 px and a tag is readable at any size of the tile). The line of a box lies
// outside it, to leave the ink inside visible. Each box carries a tag on its upper corner: its label on the colour of the box.
const TAG = { "linea-gruesa": "línea gruesa", alteracion: "alteración", "signo-armadura": "signo", "octava-numero": "octava", "octava-linea": "línea de octava" };
const SMALL = new Set(["cabeza", "palo", "puntillo", "gancho", "signo-armadura", "texto", "picado"]);

const tagText = (b) => TAG[b.label] || b.label;

function darkText(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex);
  if (!m) return false;
  const n = parseInt(m[1], 16);
  return 0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255) > 165;
}

const meter = document.createElement("canvas").getContext("2d");
const hits = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

function drawBoxes(svg, s, w, h, big) {
  const W = svg.clientWidth, H = svg.clientHeight;
  if (!W || !H) return;
  const kx = W / w, ky = H / h;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.replaceChildren();
  const tags = [];
  const boxes = (s.boxes || []).map((b) => ({ b, main: b.main !== false, x0: b.x0 * kx, y0: b.y0 * ky, x1: b.x1 * kx, y1: b.y1 * ky }));
  boxes.sort((p, q) => p.main - q.main);  // the main boxes on top
  for (const { b, main, x0, y0, x1, y1 } of boxes) {
    const color = D.labels[b.label] || "#888", lw = main ? 3 : 1.5;
    for (const q of b.polys || []) {  // the bars of a linea-gruesa as shapes: filled, half transparent
      svg.appendChild(svgEl("polygon", { fill: color, "fill-opacity": main ? 0.5 : 0.25, points: q.points.map((c) => c[0] * kx + "," + c[1] * ky).join(" ") }));
    }
    const at = { x: x0 - lw / 2, y: y0 - lw / 2, width: Math.max(1, x1 - x0 + lw), height: Math.max(1, y1 - y0 + lw), rx: 1, fill: "none", stroke: color,
      "stroke-width": lw, "stroke-opacity": main ? 1 : 0.55, "data-label": b.label };
    if (!main) at["stroke-dasharray"] = "6 4";
    svg.appendChild(svgEl("rect", at));
    tags.push({ b, main, color, x0: x0 - lw, y0: y0 - lw, x1: x1 + lw, y1: y1 + lw });
  }
  // the big elements choose the place of their tag first; a small one whose tag fits nowhere goes without it
  tags.sort((p, q) => (q.main - p.main) || (SMALL.has(p.b.label) - SMALL.has(q.b.label)) || p.y0 - q.y0 || p.x0 - q.x0);
  const placed = [], seen = new Set(), hasBig = tags.some((t) => t.main && !SMALL.has(t.b.label));
  for (const t of tags) {
    const small = SMALL.has(t.b.label), fs = small ? 11 : 12, th = fs + 4;
    if (!big && (!t.main || seen.has(t.b.label) || (small && hasBig))) continue;  // the grid stays clean: one tag per kind, the main ones; the large view has all
    meter.font = `600 ${fs}px system-ui, sans-serif`;
    const text = tagText(t.b), tw = Math.ceil(meter.measureText(text).width) + 8;
    const spots = [[t.x0, t.y0 - th], [t.x1 - tw, t.y0 - th], [t.x0, t.y1], [t.x1 - tw, t.y1], [t.x1, t.y0], [t.x0 - tw, t.y0], [t.x1, t.y1 - th], [t.x0 - tw, t.y1 - th]];
    let best = null;
    for (const [x, y] of spots) {
      const r = [x, y, x + tw, y + th];
      if (x < 0 || y < 0 || r[2] > W || r[3] > H || placed.some((q) => hits(r, q))) continue;
      best = r;
      break;
    }
    if (!best) {
      if (small || !t.main) continue;
      const x = Math.min(Math.max(0, t.x0), Math.max(0, W - tw)), y = Math.max(0, t.y0 - th);
      best = [x, y, x + tw, y + th];
    }
    placed.push(best);
    seen.add(t.b.label);
    const g = svgEl("g", { class: "tag", "data-label": t.b.label, opacity: t.main ? 1 : 0.7 });
    g.appendChild(svgEl("rect", { x: best[0], y: best[1], width: tw, height: th, fill: t.color }));
    const tx = svgEl("text", { x: best[0] + 4, y: best[1] + th - 4, "font-size": fs, "font-weight": 600, fill: darkText(t.color) ? "#000" : "#fff" });
    tx.textContent = text;
    g.appendChild(tx);
    svg.appendChild(g);
  }
}

const resized = new ResizeObserver((es) => { for (const e of es) e.target._draw?.(); });

// A tile with its boxes, centred in a frame: as large as the frame allows, but never more than `zoom` times its own pixels.
const GRID_ZOOM = 2.2, BIG_ZOOM = 3.5;
function picture(s, zoom, big) {
  const box = document.createElement("div");
  box.className = "imgbox";
  const pic = document.createElement("div");
  pic.className = "pic";
  const img = document.createElement("img");
  img.loading = big ? "eager" : "lazy";
  img.decoding = "async";
  img.alt = (subName[s.categoria + "/" + s.subgrupo] || s.subgrupo) + ", " + (catName[s.categoria] || s.categoria);
  const svg = svgEl("svg", {});
  img.onload = () => {
    box._draw = () => {
      const w = img.naturalWidth, h = img.naturalHeight;
      const k = Math.min(zoom, box.clientWidth / w, box.clientHeight / h);
      pic.style.width = Math.round(w * k) + "px";
      pic.style.height = Math.round(h * k) + "px";
      drawBoxes(svg, s, w, h, big);
    };
    box._draw();
    resized.observe(box);
  };
  img.onerror = () => { box.style.background = "#fdd"; };
  img.src = `/tile?set=${encodeURIComponent(setName)}&id=${encodeURIComponent(s.id)}`;
  pic.append(img, svg);
  box.appendChild(pic);
  return box;
}

// everything else known of a sample: in the tooltip of the footer and in the large view
function details(s) {
  const ras = (s.rasgos || []).map((r) => rasgoName[s.categoria + "/" + r] || r);
  return [catName[s.categoria] || s.categoria, ...ras, SOURCES[s.source] || s.source, STATUSES[s.status] || s.status, s.split, s.note].filter(Boolean).join(" · ");
}

function card(s) {
  const el = document.createElement("div");
  el.className = "card";
  el.tabIndex = 0;
  el.setAttribute("role", "button");
  el.dataset.id = s.id;
  const box = picture(s, GRID_ZOOM, false);
  el.appendChild(box);

  const foot = document.createElement("div");
  foot.className = "foot";
  foot.title = details(s);
  const name = document.createElement("span");
  name.className = "sub";
  name.textContent = subName[s.categoria + "/" + s.subgrupo] || s.subgrupo;
  foot.appendChild(name);
  if (s.status !== "auto" && s.status !== "accepted") {
    const st = document.createElement("span"); st.className = "st"; st.textContent = STATUSES[s.status] || s.status; foot.appendChild(st);
  }
  el.appendChild(foot);

  if (s.compare) {
    const c = document.createElement("div");
    c.className = "cmp" + (s.compare.agree === false ? " bad" : "");
    for (const [k, name] of [["truth", "verdad"], ["haiku", "IA"]]) {
      const row = document.createElement("div");
      const lab = document.createElement("span"); lab.textContent = name + ": ";
      row.append(lab, String(s.compare[k] ?? "—"));
      c.appendChild(row);
    }
    el.appendChild(c);
  }
  paint(el, s.id);
  el.addEventListener("click", (ev) => { if (!ev.target.closest("input,.x")) click(s.id, el); });
  el.addEventListener("keydown", (ev) => {
    if (ev.target === el && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); click(s.id, el); }
  });
  return el;
}

// the mark of a card: red border, comment, the x to remove it
function paint(el, id) {
  const m = marks[id];
  el.classList.toggle("wrong", !!m);
  el.setAttribute("aria-pressed", m ? "true" : "false");
  el.querySelector(".comment")?.remove();
  if (!m) return;
  const row = document.createElement("div");
  row.className = "comment";
  const c = document.createElement("span"); c.textContent = m.comment || "Marcada como mal";
  const x = document.createElement("button");
  x.type = "button"; x.className = "x"; x.textContent = "×"; x.title = "Quitar marca"; x.setAttribute("aria-label", "Quitar marca");
  x.onclick = (ev) => { ev.stopPropagation(); closeEditor(el); save(id, "clear", "", el); };
  row.append(c, x);
  el.appendChild(row);
}

function closeEditor(el) { /* the dialog closes itself */ }

// one dialog for every card: a short sentence of what is wrong; Aceptar marks the card, Cancelar leaves it as it was
let dlg = null;
function dialog() {
  if (dlg) return dlg;
  dlg = document.createElement("dialog");
  dlg.className = "why";
  dlg.innerHTML = '<div class="large"></div><div class="info"></div><form method="dialog"><label>¿Qué está mal?<input type="text" maxlength="300" autocomplete="off"></label>' +
    '<div class="btns"><button value="cancel" type="submit">Cancelar</button><button value="ok" type="submit" class="ok">Aceptar</button></div></form>';
  document.body.appendChild(dlg);
  return dlg;
}

function click(id, el) {
  const d = dialog();
  const inp = d.querySelector("input");
  inp.value = marks[id]?.comment || "";
  d.returnValue = "";
  const s = D.samples.find((q) => q.id === id);
  d.querySelector(".large").replaceChildren(picture(s, BIG_ZOOM, true));
  d.querySelector(".info").textContent = (subName[s.categoria + "/" + s.subgrupo] || s.subgrupo) + " · " + details(s);
  d.onclose = () => {
    if (d.returnValue === "ok") save(id, "wrong", inp.value.trim(), el);
    el.focus();
  };
  inp.onkeydown = (ev) => { if (ev.key === "Enter") { ev.preventDefault(); d.close("ok"); } };
  d.showModal();
  inp.focus();
}

async function save(id, mark, comment, el) {
  const before = marks[id];
  if (mark === "wrong") marks[id] = { mark, comment }; else delete marks[id];
  paint(el, id);
  counts();
  try {
    const r = await fetch("/api/mark", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ set: setName, id, mark, comment }) });
    if (!r.ok) throw new Error(r.status);
  } catch (e) {
    if (before) marks[id] = before; else delete marks[id];
    paint(el, id); counts();
    toast("No se guardó la marca. Prueba otra vez.");
  }
}

function counts() {
  $("count").textContent = `${shown.length} de ${D.samples.length} · ${Object.keys(marks).length} marcadas`;
}

function more() {
  const g = $("grid");
  const end = Math.min(shown.length, rendered + BATCH);
  const frag = document.createDocumentFragment();
  for (; rendered < end; rendered++) frag.appendChild(card(shown[rendered]));
  g.appendChild(frag);
}

new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting) && D && rendered < shown.length) more(); },
  { rootMargin: "1200px" }).observe($("sentinel"));

for (const f of FILTERS) $("f-" + f).addEventListener("change", () => { if (f === "categoria") fillDependent(); apply(); });
$("f-marked").addEventListener("change", apply);
$("f-boxes").addEventListener("change", () => { writeUrl(); document.body.classList.toggle("nobox", !$("f-boxes").checked); });
$("f-texto").addEventListener("change", () => { writeUrl(); document.body.classList.toggle("notexto", !$("f-texto").checked); });
$("f-tags").addEventListener("change", () => { writeUrl(); document.body.classList.toggle("notags", !$("f-tags").checked); });
$("f-set").addEventListener("change", () => { setName = $("f-set").value; history.replaceState(null, "", setName === "main" ? location.pathname : "?set=" + encodeURIComponent(setName)); load(); });
$("f-clear").addEventListener("click", () => { for (const f of FILTERS) $("f-" + f).value = ""; $("f-marked").checked = false; fillDependent(); apply(); });
document.addEventListener("keydown", (ev) => { if (ev.key === "b" && !ev.target.closest("input,select")) { $("f-boxes").click(); } });

load();
