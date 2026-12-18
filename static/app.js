"use strict";
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const POS = {
  TRIAGE: [70, 215], HUB: [230, 215], ICU: [410, 42], SURG: [410, 172], LIFT: [230, 360],
  PED: [70, 360], GEN1: [410, 360], GEN2: [590, 270], ISO: [715, 160],
};
const ESI_VAR = { 1: "var(--esi1)", 2: "var(--esi2)", 3: "var(--esi3)", 4: "var(--esi4)", 5: "var(--esi5)" };

let state = null;
let selected = null;
let autoTimer = null;
let busy = false;

/* ---------------------------------------------------------------- API */
async function api(path, method = "GET", body) {
  const res = await fetch(path, {
    method, headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
async function act(path, body, quiet = false) {
  if (busy) return false;
  busy = true;
  try {
    const res = await api(path, "POST", body || {});
    state = res.state;
    render();
    if (!quiet) toast(res.message);
    return true;
  } catch (err) {
    toast(err.message, true);
    return false;
  } finally { busy = false; }
}
async function load() {
  try {
    state = await api("/api/state");
    $("#live").classList.remove("off");
    render();
  } catch { $("#live").classList.add("off"); }
}

/* ------------------------------------------------------------ helpers */
function toast(msg, isError = false) {
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " error" : "");
  el.textContent = msg;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), 3500);
}
const fmtClock = (m) => {
  const t = Math.floor(m);
  return `T+${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
};
const badge = (esi) => `<span class="badge esi-${esi}">ESI ${esi}</span>`;
const status = (s) => `<span class="status st-${s}">${s.replace("_", " ")}</span>`;
function position(name) {
  if (POS[name]) return POS[name];
  const nodes = state.graph.nodes, i = nodes.indexOf(name);
  const a = (2 * Math.PI * i) / nodes.length;
  return [395 + 300 * Math.cos(a), 210 + 160 * Math.sin(a)];
}
const occupancyClass = (w) => {
  const r = w.patients.length / w.capacity;
  return r >= 1 ? "var(--full)" : r >= 0.5 ? "var(--mid)" : "var(--ok)";
};

/* ------------------------------------------------------------- render */
function render() {
  if (!state) return;
  $("#clock").textContent = fmtClock(state.now);
  renderKpis(); renderMap(); renderWards(); renderQueue(); renderPatients(); renderLog();
}

function renderKpis() {
  const s = state.stats, pct = Math.round((100 * s.occupied) / s.capacity);
  const items = [
    ["Registered", s.total], ["Waiting", s.waiting], ["Walking to ward", s.en_route],
    ["In treatment", s.treating], ["Discharged", s.discharged], ["Avg wait (min)", s.avg_wait],
  ];
  $("#kpis").innerHTML = items.map(([l, v]) => `<div class="kpi"><div class="v">${esc(v)}</div><div class="l">${l}</div></div>`).join("") +
    `<div class="kpi"><div class="v">${pct}%</div><div class="l">Bed occupancy (${s.occupied}/${s.capacity})</div><div class="bar"><b style="width:${pct}%"></b></div></div>`;
}

function renderMap() {
  const wards = Object.fromEntries(state.wards.map((w) => [w.name, w]));
  let svg = `<svg viewBox="0 0 790 420" role="img" aria-label="Hospital map">`;
  for (const e of state.graph.edges) {
    const [x1, y1] = position(e.u), [x2, y2] = position(e.v);
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2 - 6;
    svg += `<g class="edge-g" data-a="${esc(e.u)}" data-b="${esc(e.v)}" data-blocked="${e.blocked}">
      <title>${esc(e.u)} - ${esc(e.v)} (${e.minutes} min). Click to ${e.blocked ? "reopen" : "close"}.</title>
      <line class="edge-hit" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>
      <line class="edge${e.blocked ? " blocked" : ""}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>
      <text class="edge-label" x="${mx}" y="${my}">${e.blocked ? "CLOSED" : e.minutes + "m"}</text></g>`;
  }
  for (const p of Object.values(state.patients)) {
    const show = p.pid === selected || p.status === "EN_ROUTE";
    if (!show || p.route.length < 2) continue;
    const pts = p.route.map((n) => position(n).join(",")).join(" ");
    svg += `<polyline class="route${p.pid === selected ? " sel" : ""}" points="${pts}" style="stroke:${ESI_VAR[p.esi]}"><title>${esc(p.name)}: ${esc(p.route.join(" > "))}</title></polyline>`;
  }
  for (const n of state.graph.nodes) {
    const [x, y] = position(n), w = wards[n];
    if (w) {
      svg += `<g><title>${esc(w.name)} (${esc(w.type)}): ${w.patients.length}/${w.capacity} beds used</title>
        <circle cx="${x}" cy="${y}" r="29" fill="${occupancyClass(w)}"/>
        <text class="node-label" x="${x}" y="${y + 4}">${esc(w.name)}</text>
        <text class="node-sub" x="${x}" y="${y + 46}">${w.patients.length}/${w.capacity} beds</text></g>`;
    } else {
      svg += `<g><circle class="node-plain" cx="${x}" cy="${y}" r="24"/>
        <text class="node-plain-label" x="${x}" y="${y + 4}">${esc(n)}</text></g>`;
    }
  }
  $("#map").innerHTML = svg + "</svg>";
}

function patientChip(p) {
  let sub, pct = 0;
  if (p.status === "EN_ROUTE") {
    sub = `arrives in ${Math.max(0, Math.ceil(p.arrive_at - state.now))} min`;
  } else {
    const total = p.discharge_at - p.arrive_at;
    pct = Math.min(100, Math.max(0, ((state.now - p.arrive_at) / total) * 100));
    sub = `discharge in ${Math.max(0, Math.ceil(p.discharge_at - state.now))} min`;
  }
  return `<div class="pchip" data-pid="${esc(p.pid)}">${badge(p.esi)}
    <div style="flex:1;min-width:0"><div class="nm">${esc(p.name)}${p.transfers ? " (transferred)" : ""}</div>
    <div class="sub">${esc(p.pid)} - ${sub}</div><div class="prog"><b style="width:${pct}%"></b></div></div></div>`;
}

function renderWards() {
  $("#wards").innerHTML = state.wards.map((w) => {
    const pts = w.patients.map((id) => state.patients[id]).filter(Boolean);
    let beds = pts.map((p) => `<span class="bed used" style="background:${ESI_VAR[p.esi]}" title="${esc(p.name)}"></span>`).join("");
    beds += '<span class="bed"></span>'.repeat(Math.max(0, w.capacity - pts.length));
    return `<div class="ward"><div class="ward-head"><b>${esc(w.name)}</b><span class="tag">${esc(w.type)}</span></div>
      <div class="beds">${beds}</div>
      <div class="chips">${pts.length ? pts.map(patientChip).join("") : '<div class="empty">All beds free</div>'}</div></div>`;
  }).join("");
}

function renderQueue() {
  $("#queue-count").textContent = state.queue.length ? `${state.queue.length} waiting` : "";
  if (!state.queue.length) { $("#queue").innerHTML = '<div class="empty">Queue is empty - every patient has a bed.</div>'; return; }
  $("#queue").innerHTML = state.queue.map((q, i) => {
    const p = state.patients[q.pid];
    const opts = [1, 2, 3, 4, 5].map((n) => `<option value="${n}"${n === p.esi ? " selected" : ""}>ESI ${n}</option>`).join("");
    return `<div class="qrow"><span class="rank">${i + 1}</span>
      <div><div class="name">${esc(p.name)} ${badge(p.esi)}</div>
      <div class="meta">${esc(p.pid)} - needs ${esc(p.ward_type)} - score ${q.score} - waited ${Math.round(state.now - p.arrival)} min</div></div>
      <select data-esc="${esc(p.pid)}" title="Change urgency">${opts}</select></div>`;
  }).join("");
}

function renderPatients() {
  const list = Object.values(state.patients).sort((a, b) => a.pid.localeCompare(b.pid));
  if (!list.length) { $("#patients").innerHTML = '<div class="empty">No patients yet. Register one or load the demo.</div>'; return; }
  $("#patients").innerHTML = `<table><thead><tr><th>ID</th><th>Name</th><th>ESI</th><th>Status</th><th>Ward</th></tr></thead><tbody>` +
    list.map((p) => `<tr class="row${p.pid === selected ? " sel" : ""}" data-pid="${esc(p.pid)}"><td>${esc(p.pid)}</td><td>${esc(p.name)}</td>
      <td>${badge(p.esi)}</td><td>${status(p.status)}</td><td>${esc(p.ward || "-")}</td></tr>`).join("") + "</tbody></table>";
}

function renderLog() {
  $("#log").innerHTML = state.log.map((l) => `<li>${esc(l)}</li>`).join("") || '<li>No events yet.</li>';
}

/* ------------------------------------------------------------- events */
document.addEventListener("click", (ev) => {
  const edge = ev.target.closest(".edge-g");
  if (edge) {
    const blocked = edge.dataset.blocked === "true";
    return act("/api/corridor", { a: edge.dataset.a, b: edge.dataset.b, action: blocked ? "open" : "close" });
  }
  const pick = ev.target.closest("[data-pid]");
  if (pick) { selected = selected === pick.dataset.pid ? null : pick.dataset.pid; render(); return; }
  const tick = ev.target.closest("[data-tick]");
  if (tick) return act("/api/tick", { minutes: Number(tick.dataset.tick) });
  const sug = ev.target.closest("[data-phrase]");
  if (sug) return applySuggestion(sug.dataset.phrase);
});
document.addEventListener("change", (ev) => {
  const sel = ev.target.closest("[data-esc]");
  if (sel) act("/api/escalate", { pid: sel.dataset.esc, esi: Number(sel.value) });
});
$("#btn-undo").onclick = () => act("/api/undo");
$("#btn-demo").onclick = () => act("/api/demo");
$("#btn-reset").onclick = () => { if (confirm("Reset the whole simulation?")) { selected = null; act("/api/reset"); } };
$("#auto").onchange = (ev) => {
  clearInterval(autoTimer);
  if (ev.target.checked) autoTimer = setInterval(() => act("/api/tick", { minutes: 5 }, true), 2000);
};

$("#reg-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const ok = await act("/api/register", {
    name: $("#f-name").value, age: $("#f-age").value,
    complaint: $("#f-complaint").value, infectious: $("#f-inf").checked,
  });
  if (ok) {
    $("#f-name").value = ""; $("#f-complaint").value = ""; $("#f-inf").checked = false;
    $("#suggest").innerHTML = ""; updatePreview();
  }
});

/* ------------------------------------------ autocomplete + live preview */
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

function lastFragment(text) {
  const words = text.toLowerCase().replace(/[^a-z0-9 ]+/g, " ").split(/\s+/).filter(Boolean);
  if (!words.length || /\s$/.test(text)) return "";
  return words;
}
async function updateSuggestions() {
  const frag = lastFragment($("#f-complaint").value);
  if (!frag) { $("#suggest").innerHTML = ""; return; }
  let list = [];
  for (const n of [2, 1]) {                         // try "chest pa" then "pa"
    if (frag.length < n) continue;
    const q = frag.slice(-n).join(" ");
    list = await api("/api/suggest?q=" + encodeURIComponent(q)).catch(() => []);
    if (list.length) { $("#suggest").dataset.n = n; break; }
  }
  $("#suggest").innerHTML = list.map((s) => `<button type="button" data-phrase="${esc(s.phrase)}" title="severity ${s.severity}">${esc(s.phrase)}</button>`).join("");
}
function applySuggestion(phrase) {
  const area = $("#f-complaint");
  const words = area.value.trim().split(/\s+/);
  const n = Number($("#suggest").dataset.n || 1);
  area.value = (words.slice(0, Math.max(0, words.length - n)).join(" ") + " " + phrase).trim() + " ";
  area.focus(); $("#suggest").innerHTML = ""; updatePreview();
}
async function updatePreview() {
  const text = $("#f-complaint").value.trim();
  if (!text) { $("#preview").className = "preview muted"; $("#preview").textContent = "Type a complaint to see the triage preview."; return; }
  const qs = new URLSearchParams({ age: $("#f-age").value || 30, complaint: text, infectious: $("#f-inf").checked ? "1" : "0" });
  try {
    const r = await api("/api/assess?" + qs);
    $("#preview").className = "preview";
    $("#preview").innerHTML = `<div class="row">${badge(r.esi)} <span class="tag">${esc(r.ward_type)}</span>${r.infectious ? '<span class="tag">INFECTIOUS</span>' : ""}</div>
      <div class="sym">${r.symptoms.length ? "Detected: " + esc(r.symptoms.join(", ")) : "No known symptom detected (lowest urgency)."}</div>`;
  } catch { /* ignore */ }
}
const onType = debounce(() => { updateSuggestions(); updatePreview(); }, 200);
$("#f-complaint").addEventListener("input", onType);
$("#f-age").addEventListener("input", onType);
$("#f-inf").addEventListener("change", updatePreview);

load();
setInterval(() => { if (!busy) load(); }, 4000);
