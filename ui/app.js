"use strict";

// ==========================================================================
// Texte
// ==========================================================================
const STATUS = {
  clean: "Keine Unterschiede",
  acknowledged: "Nur bestätigte Unterschiede",
  differences: "Offene Hinweise",
  conflict: "Offene Konflikte",
};
const LEVEL = { error: "Fehler", warning: "Warnung", info: "Hinweis" };
const LEVEL_ORDER = { error: 0, warning: 1, info: 2 };
const LAYER = { managed: "Managed", global: "Global", project: "Projekt", local: "Lokal" };
const TYPE = {
  contradiction: "Widerspruch",
  shadowed: "Wirkungslose Regel",
  overlap: "Überlappung",
  difference: "Unterschied zu Global",
  syntax: "Syntax",
  setting: "Einstellung",
  mcp: "MCP-Server",
  risk: "Risiko",
  misplaced: "Falsche Ablage",
};
const RISK = { high: "hohes Risiko", medium: "erhöhtes Risiko" };

// Kleines Kennzeichen neben einer Regel; risk = {level, reason} oder "high"/"medium"
function riskBadge(risk) {
  if (!risk) return null;
  const level = typeof risk === "string" ? risk : risk.level;
  return el("span", { class: `risk-badge ${level}`,
                      title: typeof risk === "string" ? RISK[level] : `${RISK[level]}: ${risk.reason}` },
            level === "high" ? "▲ hohes Risiko" : "△ erhöhtes Risiko");
}
const MD_CATEGORY = {
  memory: "CLAUDE.md",
  memory_local: "CLAUDE.local.md",
  memory_subdir: "CLAUDE.md (Unterordner)",
  memory_auto: "Gedächtnis",
  rules: "Regel",
  agents: "Agent",
  commands: "Command",
  skills: "Skill",
  other: "Sonstige",
};
const AUTOSCAN_MS = 60_000;
// Muss zu API_VERSION in server.py passen
const REQUIRED_API_VERSION = 9;

function serverOutdated() {
  return Boolean(state.scan) && (state.scan.api_version || 1) < REQUIRED_API_VERSION;
}

function renderOutdatedBanner() {
  if (!serverOutdated()) return null;
  return el("div", { class: "error-box banner" },
    el("strong", {}, "Das Dashboard wurde aktualisiert, der Server läuft aber noch mit dem alten Stand. "),
    "Bitte im Terminal mit Strg+C beenden und mit „python dashboard.py“ neu starten. "
    + "Bis dahin sind „Einverstanden“ und „Ablehnen“ gesperrt.");
}

// ==========================================================================
// Zustand
// ==========================================================================
const state = {
  scan: null,
  changes: [],
  selected: "overview",
  tab: "findings",
  onlyDiff: true,
  showAcked: true,
  showRejected: true,
  compareGlobal: true,
  rightsMode: "files",      // Rechte-Übersicht: "files" (wie eingetragen) | "effective" (wirksam)
  rightsOnlyDiff: false,
  rightsGroup: true,        // Spalten mit identischem Inhalt zusammenfassen
  equipOnlyDiff: false,     // „Hooks, Plugins & Skills“: nur Unterschiede zu Global
  allShowDone: false,       // „Alle Befunde“: auch vollständig entschiedene Gruppen zeigen
  allOnlyMulti: false,      // „Alle Befunde“: nur Befunde, die in mehreren Projekten vorkommen
  rightsQuery: "",
  overviewView: "table",    // Übersicht: "table" | "cards"
  overviewSort: { key: "severity", dir: -1 },
  overviewQuery: "",
  overviewOnlyDiff: false,
  rightsHidden: new Set(),  // ausgeblendete Spalten
  setupDraft: null,         // Ablageorte: Entwurf { roots: [...], globalDir, checks: {Pfad: Ergebnis}, error }
  levels: { error: true, warning: true, info: true },
  expanded: new Set(),      // aufgeklappte bestätigte/abgelehnte Befunde
  mdPreview: null,          // Pfad der Vorschau im Reiter „Dateien"
  mdA: "", mdB: "", diff: null, mdRaw: false,
  autoScan: false,
  pages: {},                // Seiten der Hook-Tabellen (Schlüssel → Seite ab 0)
  pageSize: 10,             // Einträge pro Seite in Hook-Tabellen
  hookFilter: { query: "", event: "", entity: "", scope: "", risk: false },
};
let autoTimer = null;

function loadPrefs() {
  try {
    const saved = JSON.parse(localStorage.getItem("dashboard-prefs") || "{}");
    for (const k of ["selected", "tab", "onlyDiff", "showAcked", "showRejected", "compareGlobal", "autoScan",
                     "rightsMode", "overviewView", "rightsGroup", "pageSize"]) {
      if (saved[k] !== undefined) state[k] = saved[k];
    }
    if (Array.isArray(saved.rightsHidden)) state.rightsHidden = new Set(saved.rightsHidden);
  } catch (_) { /* Browser-Speicher nicht verfügbar */ }
}
function savePrefs() {
  try {
    const { selected, tab, onlyDiff, showAcked, showRejected, compareGlobal, autoScan, rightsMode,
            overviewView, rightsGroup, pageSize } = state;
    localStorage.setItem("dashboard-prefs",
      JSON.stringify({ selected, tab, onlyDiff, showAcked, showRejected, compareGlobal, autoScan, rightsMode,
                       overviewView, rightsGroup, pageSize,
                       rightsHidden: [...state.rightsHidden] }));
  } catch (_) { /* egal */ }
}

// ==========================================================================
// DOM-Helfer (alle Texte über textContent → kein HTML aus Dateien)
// ==========================================================================
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "value") node.value = v;
    else if (v === true) node.setAttribute(k, "");
    else node.setAttribute(k, v);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

const chip = (list) => el("span", { class: `chip ${list}` }, list);
const dot = (status) => el("span", { class: `dot ${status}`, title: STATUS[status] });
const statusBadge = (status) => el("span", { class: `status ${status}` }, dot(status), STATUS[status]);
const empty = (text) => el("div", { class: "empty" }, text);

// Klickbarer Pfad: öffnet Datei (Standardprogramm) bzw. Ordner (Explorer)
function pathLink(path, opts = {}) {
  if (!path) return null;
  if (opts.exists === false) return el("span", { class: "path" }, path);
  return el("button", {
    type: "button", class: `path-link${opts.block ? " block" : ""}`,
    title: opts.folder ? "Ordner im Explorer öffnen" : "Datei mit dem Standardprogramm öffnen",
    onclick: (ev) => { ev.stopPropagation(); openPath(path); },
  }, path);
}

async function openPath(path) {
  if (serverOutdated()) {
    toast("Der Dashboard-Server ist veraltet – bitte neu starten (siehe Hinweis oben).", true);
    return;
  }
  try {
    await api("/api/open", { path });
    toast("Wird geöffnet …");
  } catch (err) {
    toast(err.message, true);
  }
}

function formatTime(iso) {
  try { return new Date(iso).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" }); }
  catch (_) { return iso; }
}

function toast(text, isError) {
  const t = document.getElementById("toast");
  t.textContent = text;
  t.className = `toast${isError ? " toast-error" : ""}`;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, isError ? 7000 : 3500);
}

// ==========================================================================
// Server
// ==========================================================================
// Sitzungsschlüssel: kommt beim Start als „#t=…“ in der Adresse mit (dieser Teil
// wird nie an einen Server gesendet), wird für diese Sitzung gemerkt und sofort
// aus der Adresszeile entfernt.
const SESSION = { token: null };

// Liest einen Schlüssel aus „#t=…“, merkt ihn und entfernt ihn aus der Adresszeile.
function takeTokenFromHash() {
  const m = location.hash.match(/(?:^#|&)t=([A-Za-z0-9_-]+)/);
  if (!m) return false;
  SESSION.token = m[1];
  try { localStorage.setItem("dashboard-token", SESSION.token); } catch (_) { /* egal */ }
  history.replaceState(null, "", location.pathname + location.search);
  return true;
}

if (!takeTokenFromHash()) {
  try { SESSION.token = localStorage.getItem("dashboard-token"); } catch (_) { /* egal */ }
}

// Wird der Link mit Schlüssel in einem bereits offenen Tab aufgerufen, lädt der
// Browser nicht neu – dann hier übernehmen und neu laden.
window.addEventListener("hashchange", () => { if (takeTokenFromHash()) { heartbeat(); load(true); } });

class TokenError extends Error {}

// --- Lebenszeichen: Server beendet sich, wenn kein Dashboard-Tab mehr offen ist ---
// Jeder Tab meldet sich alle 30 s beim lokalen Server und beim Schließen ab. Nach dem
// letzten Tab gibt der Server nach kurzer Wartezeit den Port frei (ein Neuladen mit F5
// ist schneller wieder da). Alles läuft nur über 127.0.0.1 – keine Abrufe nach außen.
const TAB_ID = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now());
const HEARTBEAT_MS = 30_000;

function heartbeat() {
  if (!SESSION.token) return;
  api("/api/heartbeat", { tab: TAB_ID }).catch(() => { /* Server weg oder alt – egal */ });
}

window.addEventListener("pagehide", () => {
  if (!SESSION.token) return;
  // keepalive: die Anfrage wird auch noch gesendet, während der Tab schließt
  try {
    fetch("/api/heartbeat", {
      method: "POST", keepalive: true,
      headers: { "X-Dashboard-Token": SESSION.token, "Content-Type": "application/json", "X-Dashboard": "1" },
      body: JSON.stringify({ tab: TAB_ID, closing: true }),
    }).catch(() => {});
  } catch (_) { /* egal */ }
});
// Zurück aus dem Hintergrund oder aus dem Browser-Cache („Zurück“-Knopf): wieder melden
document.addEventListener("visibilitychange", () => { if (!document.hidden) heartbeat(); });
window.addEventListener("pageshow", (ev) => { if (ev.persisted) heartbeat(); });
setInterval(heartbeat, HEARTBEAT_MS);
heartbeat();

async function api(path, body) {
  const headers = { "X-Dashboard-Token": SESSION.token || "" };
  const res = await fetch(path, body === undefined ? { headers } : {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json", "X-Dashboard": "1" },
    body: JSON.stringify(body),
  });
  let data = null;
  try { data = await res.json(); } catch (_) { /* kein JSON */ }
  if (res.status === 401 && data && data.code === "token") throw new TokenError(data.error);
  if (!res.ok) throw new Error((data && data.error) || `Server antwortet mit ${res.status}`);
  return data;
}

// ==========================================================================
// Daten aufbereiten
// ==========================================================================
function entities() {
  const s = state.scan;
  const list = [{
    id: "global", kind: "global", name: "Global", path: s.global.path, location: s.global.location,
    analysis: s.analysis.global,
    settings: [...s.managed.settings, ...s.global.settings],
    markdown: s.global.markdown,
    mcp: s.global.mcp || [],
  }];
  for (const p of s.projects) {
    list.push({
      id: p.path, kind: "project", name: p.relative, path: p.path, markers: p.markers, location: p.location,
      analysis: s.analysis.projects[p.path],
      settings: p.settings, markdown: p.markdown, mcp: p.mcp || [],
    });
  }
  return list;
}
const findEntity = (id) => entities().find((e) => e.id === id);
const decisionOf = (f) => {
  const entry = state.scan.acks && state.scan.acks[f.fingerprint];
  return entry ? (entry.decision || "accepted") : null;
};
const isAcked = (f) => decisionOf(f) === "accepted";
const isRejected = (f) => decisionOf(f) === "rejected";

function statusOf(e) {
  const open = e.analysis.findings.filter((f) => !isAcked(f));
  if (open.some((f) => f.level === "error" || f.level === "warning")) return "conflict";
  if (open.length) return "differences";
  if (e.analysis.findings.length) return "acknowledged";
  return "clean";
}

// Abgelehnte Befunde bleiben offen (sie sollten noch behoben werden),
// werden aber zusätzlich gezählt.
function openCounts(e) {
  const c = { error: 0, warning: 0, info: 0, acked: 0, rejected: 0 };
  for (const f of e.analysis.findings) {
    if (isAcked(f)) { c.acked++; continue; }
    c[f.level]++;
    if (isRejected(f)) c.rejected++;
  }
  return c;
}

function countsText(c) {
  const parts = [];
  if (c.error) parts.push(el("span", { class: "stat-err" }, `${c.error} Fehler`));
  if (c.warning) parts.push(el("span", { class: "stat-warn" }, `${c.warning} Warnung${c.warning > 1 ? "en" : ""}`));
  if (c.info) parts.push(el("span", { class: "stat-info" }, `${c.info} Hinweis${c.info > 1 ? "e" : ""}`));
  if (c.rejected) parts.push(el("span", { class: "stat-rej" }, `✗ ${c.rejected} abgelehnt`));
  if (c.acked) parts.push(el("span", { class: "stat-ack" }, `✓ ${c.acked} bestätigt`));
  if (!parts.length) parts.push(el("span", { class: "muted" }, "keine Befunde"));
  return parts;
}

function allMarkdown() {
  return entities().flatMap((e) => e.markdown.map((m) => ({ ...m, entity: e.name })));
}

// ==========================================================================
// Seitenleiste
// ==========================================================================
function renderSidebar() {
  const nav = document.getElementById("sidebar");
  const items = entities();
  const navItem = (id, label, status, extra) => el("button", {
    class: "nav-item", type: "button",
    "aria-current": state.selected === id ? "true" : null,
    onclick: () => select(id),
  }, status ? dot(status) : el("span", { class: "dot", "aria-hidden": "true" }),
     el("span", { class: "name", title: label }, label), extra);

  const openTotal = (e) => { const c = openCounts(e); return c.error + c.warning + c.info || ""; };
  const activeChanges = state.changes.filter((c) => !c.undone).length;

  nav.replaceChildren(...[
    navItem("overview", "Übersicht", null),
    el("div", { class: "nav-group" }, "Global"),
    navItem("global", "Global", statusOf(items[0]), el("span", { class: "count" }, openTotal(items[0]))),
    el("div", { class: "nav-group" }, `Projekte (${items.length - 1})`),
    items.slice(1).map((e) => navItem(e.id, e.name, statusOf(e), el("span", { class: "count" }, openTotal(e)))),
    el("div", { class: "nav-group" }, "Werkzeuge"),
    navItem("tool:findings", "Alle Befunde", null),
    navItem("tool:rights", "Rechte-Übersicht", null),
    navItem("tool:hooks", "Hooks", null, el("span", { class: "count" }, allHookRows().length || "")),
    navItem("tool:equip", "Hooks, Plugins & Skills", null),
    navItem("tool:markdown", "Markdown-Vergleich", null),
    navItem("tool:changes", "Änderungen", null, el("span", { class: "count" }, activeChanges || "")),
    navItem("tool:setup", "Ablageorte", null),
  ].flat());
}

// ==========================================================================
// Übersicht
// ==========================================================================
function renderOverview() {
  const items = entities();
  const card = (e) => el("button", { class: "card", type: "button", onclick: () => select(e.id) },
    el("h3", {}, dot(statusOf(e)), e.name),
    el("div", { class: "path" }, e.path),
    locationBadge(e.location),
    el("div", { class: "stats" }, countsText(openCounts(e))),
  );
  const unreachable = [
    ...(state.scan.sources.roots || []).filter((r) => !r.ok),
    ...(state.scan.global.status && !state.scan.global.status.ok
      ? [{ path: state.scan.global.path, message: state.scan.global.status.message }] : []),
  ];
  return [
    el("div", { class: "page-head" }, el("h2", {}, "Übersicht")),
    el("p", { class: "muted" },
      `${items.length - 1} Projekte · durchsucht: ${state.scan.sources.project_roots.join(", ")} `,
      el("button", { type: "button", class: "link-btn", onclick: () => select("tool:setup") }, "ändern")),
    unreachable.length ? el("div", { class: "error-box banner" },
      el("strong", {}, "Nicht alle Ablageorte waren erreichbar: "),
      el("ul", { class: "involved" }, unreachable.map((r) => el("li", {}, el("code", {}, r.path), ` – ${r.message}`))),
      "Bitte Netzwerkverbindung bzw. VPN prüfen und dann „Neu scannen“.") : null,
    el("div", { class: "legend" },
      ["clean", "acknowledged", "differences", "conflict"].map((s) => el("span", {}, dot(s), STATUS[s]))),
    renderOverviewControls(items),
    state.overviewView === "cards" ? el("div", { class: "cards" }, items.map(card))
                                   : renderOverviewTable(items),
  ];
}

// --- Abweichungs-Tabelle: alle Projekte auf einen Blick, sortierbar -------------
const OVERVIEW_COLS = [
  { key: "name", label: "Projekt", text: true },
  { key: "mode", label: "Modus", text: true, title: "Wirksamer Berechtigungsmodus (defaultMode)" },
  { key: "conflicts", label: "Konflikte", cls: "stat-err",
    title: "Widersprüche, wirkungslose Regeln und Syntaxfehler" },
  { key: "risk", label: "Risiko", cls: "stat-err",
    title: "Weit gefasste Erlaubnisse im Projekt, z. B. jeder Befehl oder jede Datei" },
  { key: "more", label: "Mehr erlaubt", cls: "stat-warn", title: "Regeln, die mehr erlauben als Global" },
  { key: "less", label: "Eingeschränkt", cls: "stat-info", title: "Regeln, die mehr einschränken als Global" },
  { key: "settings", label: "Einstellungen", cls: "stat-warn",
    title: "Abweichende Einstellungen (z. B. Modus, Hooks, Modell) und Settings-Dateien an falscher Stelle" },
  { key: "other", label: "Weitere", cls: "stat-info", title: "MCP-Server und Überlappungen" },
  { key: "open", label: "Offen", title: "Alle offenen Befunde" },
  { key: "acked", label: "Bestätigt", cls: "stat-ack", title: "Als einverstanden bestätigt" },
];

function effectiveMode(e) {
  // Lokal überschreibt Projekt, Projekt überschreibt Global
  const order = { global: 0, project: 1, local: 2, managed: 3 };
  const files = [...(e.kind === "project" ? state.scan.global.settings : []), ...e.settings]
    .filter((s) => s.exists).sort((a, b) => order[a.scope] - order[b.scope]);
  let mode = null;
  for (const s of files) {
    const hit = otherSettings(s).find(([k]) => k === "permissions.defaultMode");
    if (hit) mode = String(hit[1]);
  }
  return mode;
}

function overviewRow(e) {
  const open = e.analysis.findings.filter((f) => !isAcked(f));
  const n = (test) => open.filter(test).length;
  const errors = n((f) => f.level === "error");
  const warnings = n((f) => f.level === "warning");
  return {
    e, name: e.name, mode: effectiveMode(e),
    conflicts: n((f) => ["contradiction", "shadowed", "syntax"].includes(f.type)),
    risk: n((f) => f.type === "risk"),
    more: n((f) => f.type === "difference" && f.title === "Erweiterung"),
    less: n((f) => f.type === "difference" && f.title === "Einschränkung"),
    settings: n((f) => f.type === "setting" || f.type === "misplaced"),
    other: n((f) => f.type === "mcp" || f.type === "overlap"),
    open: open.length,
    acked: e.analysis.findings.length - open.length,
    severity: errors * 10000 + warnings * 100 + open.length,
  };
}

function renderOverviewControls(items) {
  const seg = (view, label) => el("button", {
    type: "button", class: `seg-btn${state.overviewView === view ? " active" : ""}`,
    "aria-pressed": state.overviewView === view ? "true" : "false",
    onclick: () => { state.overviewView = view; savePrefs(); render(); } }, label);
  return el("div", { class: "filters" },
    el("div", { class: "seg", role: "group", "aria-label": "Ansicht" }, seg("table", "Tabelle"), seg("cards", "Kacheln")),
    state.overviewView === "table" ? [
      el("label", {},
        el("input", { type: "checkbox", checked: state.overviewOnlyDiff,
                      onchange: (ev) => { state.overviewOnlyDiff = ev.target.checked; render(); } }),
        " Nur Projekte mit offenen Abweichungen"),
      items.length > 8 ? el("input", { type: "search", class: "search", placeholder: "Projekt suchen",
        value: state.overviewQuery, "aria-label": "Projekt suchen",
        oninput: (ev) => {
          state.overviewQuery = ev.target.value;
          const pos = ev.target.selectionStart;
          render();
          const box = document.querySelector(".search");
          if (box) { box.focus(); box.setSelectionRange(pos, pos); }
        } }) : null,
    ] : null);
}

function renderOverviewTable(items) {
  const [globalEntity, ...projects] = items;
  const q = state.overviewQuery.trim().toLowerCase();
  const { key, dir } = state.overviewSort;
  const all = projects.map(overviewRow);
  const rows = all
    .filter((r) => (!q || r.name.toLowerCase().includes(q)) && (!state.overviewOnlyDiff || r.open > 0))
    .sort((a, b) => {
      const va = a[key] ?? "", vb = b[key] ?? "";
      const cmp = typeof va === "string" ? va.localeCompare(String(vb)) : va - vb;
      return cmp ? cmp * dir : a.name.localeCompare(b.name);
    });

  const sortBy = (k, text) => {
    state.overviewSort = state.overviewSort.key === k
      ? { key: k, dir: -state.overviewSort.dir } : { key: k, dir: text ? 1 : -1 };
    render();
  };
  const arrow = (k) => (key === k ? (dir < 0 ? " ▼" : " ▲") : "");
  const aria = (k) => (key === k ? (dir < 0 ? "descending" : "ascending") : null);
  const head = el("thead", {}, el("tr", {},
    el("th", { "aria-sort": aria("severity") },
      el("button", { type: "button", class: "sort-btn", title: "Nach Dringlichkeit sortieren",
                     onclick: () => sortBy("severity") }, "Status", arrow("severity"))),
    OVERVIEW_COLS.map((c) => el("th", { class: c.text ? null : "num", "aria-sort": aria(c.key) },
      el("button", { type: "button", class: "sort-btn", title: c.title || `Nach „${c.label}“ sortieren`,
                     onclick: () => sortBy(c.key, c.text) }, c.label, arrow(c.key))))));

  const num = (v, cls) => el("td", { class: "num" },
    v ? el("span", { class: cls || null }, v) : el("span", { class: "empty-cell" }, "–"));
  const open = (r) => { state.tab = "findings"; select(r.e.id); };
  const line = (r, pinned) => el("tr", { class: `overview-row${pinned ? " pinned" : ""}`, onclick: () => open(r) },
    el("td", {}, dot(statusOf(r.e))),
    el("td", {},
      el("button", { type: "button", class: "link-btn row-title", title: r.e.path,
                     onclick: (ev) => { ev.stopPropagation(); open(r); } }, r.name),
      pinned ? el("span", { class: "muted small" }, " Bezug für alle Projekte") : null,
      r.e.location && r.e.location.kind !== "local" ? [" ", locationBadge(r.e.location)] : null),
    el("td", {}, r.mode
      ? el("code", { class: ["bypassPermissions", "acceptEdits"].includes(r.mode) ? "mode-risky" : null }, r.mode)
      : el("span", { class: "empty-cell" }, "–")),
    OVERVIEW_COLS.slice(2).map((c) => num(r[c.key], c.cls)));

  const hidden = all.length - rows.length;
  return el("div", {},
    el("div", { class: "table-wrap" }, el("table", { class: "overview-table" }, head,
      el("tbody", {}, line(overviewRow(globalEntity), true), rows.map((r) => line(r, false))))),
    !rows.length ? el("p", { class: "muted small" },
      all.length ? "Kein Projekt passt zu dieser Auswahl." : "Keine Projekte gefunden.") : null,
    hidden > 0 ? el("p", { class: "muted small" }, `${hidden} Projekt${hidden === 1 ? "" : "e"} ausgeblendet.`) : null,
    el("p", { class: "muted small" },
      "Gezählt werden offene Befunde im Vergleich zu Global. Spaltenkopf anklicken zum Sortieren, Zeile anklicken für Details."));
}

// ==========================================================================
// Detailansicht
// ==========================================================================
function renderDetail(e) {
  const hooksCount = e.settings.reduce((n, s) => n + (s.hooks || []).length, 0);
  const ownEntries = e.settings.filter((s) => s.exists)
    .reduce((n, s) => n + settingsEntryCount(s), 0);
  const tabs = [
    ["findings", `Befunde (${e.analysis.findings.length})`],
    ["settings", `Einstellungen (${ownEntries})`],
    ["rules", `Rechte-Vergleich (${e.analysis.rows.length})`],
    ["files", `Dateien (${e.settings.filter((s) => s.exists).length + e.markdown.length})`],
    ["extras", `Hooks & MCP (${hooksCount + e.mcp.length})`],
  ];
  const body = { findings: renderFindings, settings: renderSettings, rules: renderRules,
                 files: renderFiles, extras: renderExtras }[state.tab] || renderFindings;

  return [
    el("div", { class: "page-head" }, el("h2", {}, e.name), statusBadge(statusOf(e)), locationBadge(e.location)),
    pathLink(e.path, { folder: true, block: true }),
    el("div", { class: "tabs", role: "tablist" }, tabs.map(([id, label]) => el("button", {
      class: "tab", type: "button", role: "tab",
      "aria-selected": state.tab === id ? "true" : "false",
      onclick: () => { state.tab = id; savePrefs(); render(); },
    }, label))),
    body(e),
  ];
}

// --- Befunde (Phase 4: Bestätigen & Minimieren) -----------------------------
function renderFindings(e) {
  const all = e.analysis.findings;
  if (!all.length) {
    return empty(e.kind === "global"
      ? "Keine Befunde in der globalen Konfiguration."
      : "Keine Befunde – dieses Projekt weicht nicht von den globalen Rechten ab.");
  }
  const acked = all.filter(isAcked);
  const rejected = all.filter(isRejected);
  const open = all.filter((f) => !decisionOf(f));
  const byLevel = (a, b) => LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level];
  // ODER-Verknüpfung: Ein Befund erscheint, wenn seine Stufe ODER sein
  // Status (abgelehnt/bestätigt) angehakt ist. Eine abgelehnte Warnung
  // erscheint also bei „Warnung“ und bei „Abgelehnte“.
  // Reihenfolge: offen → abgelehnt → bestätigt
  const visible = (f) => state.levels[f.level]
    || (state.showRejected && isRejected(f))
    || (state.showAcked && isAcked(f));
  const shown = [open, rejected, acked].flatMap((list) => list.filter(visible).sort(byLevel));

  const levelToggle = (lvl) => el("label", {},
    el("input", { type: "checkbox", checked: state.levels[lvl],
                  onchange: (ev) => { state.levels[lvl] = ev.target.checked; render(); } }),
    ` ${LEVEL[lvl]} (${all.filter((f) => f.level === lvl).length})`);

  const openInfos = open.filter((f) => f.level === "info");
  const toggle = (key, label, count) => el("label", {},
    el("input", { type: "checkbox", checked: state[key],
                  onchange: (ev) => { state[key] = ev.target.checked; savePrefs(); render(); } }),
    ` ${label} (${count})`);

  return el("div", {},
    el("div", { class: "filters" },
      el("span", { class: "muted" }, "Stufe:"),
      ["error", "warning", "info"].map(levelToggle),
      el("span", { class: "filter-sep", "aria-hidden": "true" }),
      el("span", { class: "muted" }, "oder Status:"),
      toggle("showRejected", "Abgelehnte", rejected.length),
      toggle("showAcked", "Bestätigte", acked.length),
      openInfos.length > 1 ? el("button", { type: "button", class: "small-btn",
        onclick: () => setDecision(openInfos.map((f) => f.fingerprint), "accepted") },
        `Alle ${openInfos.length} offenen Hinweise bestätigen`) : null,
    ),
    shown.length ? el("div", { class: "findings" }, shown.map(renderFinding))
                 : empty("Keine Befunde für diese Auswahl."),
  );
}

function toggleExpanded(f) {
  if (state.expanded.has(f.fingerprint)) state.expanded.delete(f.fingerprint);
  else state.expanded.add(f.fingerprint);
  render();
}

function renderFinding(f) {
  const decision = decisionOf(f);
  const acked = decision === "accepted";
  const rejected = decision === "rejected";
  const decided = acked || rejected;
  const expanded = state.expanded.has(f.fingerprint);
  const collapsed = decided && !expanded;
  const entry = state.scan.acks[f.fingerprint];
  const decidedAt = entry ? formatTime(entry.decided_at || entry.acknowledged_at) : "";
  const stateClass = acked ? " acked" : rejected ? " rejected" : "";

  // Falsch abgelegte Datei: kein „Einverstanden/Ablehnen“, sondern „Ist Absicht“ oder „Richtig ablegen“
  const misplaced = f.type === "misplaced";
  // „Einverstanden“ oben rechts – „Ablehnen“ bewusst weit entfernt am Fuß der Kachel
  const checkbox = el("label", { class: "ack", title: misplaced
      ? "Die Datei soll so bleiben (z. B. eine Sicherungskopie) – an der Datei ändert sich nichts"
      : "Mit diesem Unterschied einverstanden" },
    el("input", { type: "checkbox", checked: acked,
                  onchange: (ev) => setDecision([f.fingerprint], ev.target.checked ? "accepted" : null) }),
    misplaced ? " Ist Absicht (z. B. Sicherungskopie)" : " Einverstanden");

  const headParts = [
    decided ? el("span", { class: "chevron", "aria-hidden": "true" }, collapsed ? "▸" : "▾") : null,
    el("span", { class: `level ${f.level}` }, LEVEL[f.level]),
    el(decided ? "span" : "h3", { class: "finding-title" }, f.title),
    (TYPE[f.type] || f.type) !== f.title ? el("span", { class: "muted small" }, TYPE[f.type] || f.type) : null,
    rejected ? el("span", { class: "rejected-label" }, "✗ Abgelehnt") : null,
    collapsed ? el("span", { class: "muted small grow ellipsis" }, f.message) : el("span", { class: "grow" }),
  ];

  // Bei bestätigten/abgelehnten Kacheln klappt ein Klick auf die Kopfzeile auf und zu
  const head = el("div", { class: `finding-head${decided ? " toggle" : ""}` },
    decided ? el("button", {
      type: "button", class: "head-toggle",
      "aria-expanded": collapsed ? "false" : "true",
      title: collapsed ? "Aufklappen, um die Hinweise zu lesen" : "Einklappen",
      onclick: () => toggleExpanded(f),
    }, headParts) : headParts,
    checkbox,
  );

  if (collapsed) return el("article", { class: `finding ${f.level}${stateClass} collapsed` }, head);

  return el("article", { class: `finding ${f.level}${stateClass}` },
    head,
    el("div", {}, f.message),
    f.suggestion ? el("div", { class: "suggestion" }, "→ ", f.suggestion) : null,
    el("ul", { class: "involved" }, f.involved.map((i) => el("li", {},
      el("strong", {}, LAYER[i.layer] || i.layer), " · ", i.list, " · ",
      el("code", {}, String(i.raw)), " — ", pathLink(i.path)))),
    el("div", { class: "finding-actions" },
      f.fix ? el("button", { type: "button", class: "primary",
                             onclick: () => openFixPreview(f) }, "Korrektur ansehen …") : null,
      misplaced && !acked ? el("button", { type: "button", class: "primary",
                                           title: "Datei in den Ordner verschieben, aus dem Claude Code liest",
                                           onclick: () => openRelocate(f) }, "Richtig ablegen …") : null,
      decided ? el("span", { class: "muted small" },
                   `${acked ? (misplaced ? "Als Absicht markiert" : "Bestätigt")
                            : "Abgelehnt"} am ${decidedAt}`) : null,
      bulkButton(f, decided),
    ),
    misplaced && !rejected ? null : el("div", { class: "finding-foot" },
      rejected
        ? el("button", { type: "button", class: "small-btn",
                         onclick: () => setDecision([f.fingerprint], null) }, "Ablehnung zurücknehmen")
        : el("button", { type: "button", class: "reject-btn",
                         title: "Mit diesem Unterschied nicht einverstanden",
                         onclick: () => { state.expanded.delete(f.fingerprint);
                                          setDecision([f.fingerprint], "rejected"); } }, "Ablehnen"),
    ),
  );
}

async function setDecision(fingerprints, decision) {
  if (serverOutdated()) {
    toast("Der Dashboard-Server ist veraltet – bitte neu starten (siehe Hinweis oben).", true);
    render();
    return;
  }
  try {
    // "acknowledged" zusätzlich, damit selbst ein alter Server „Ablehnen“
    // niemals als „Einverstanden“ speichert.
    const data = await api("/api/ack", { fingerprints, decision, acknowledged: decision === "accepted" });
    state.scan.acks = data.acks;
    // nach einer neuen Entscheidung eingeklappt anzeigen
    for (const fp of fingerprints) state.expanded.delete(fp);
    render();
    if (fingerprints.length > 1) {
      toast(`${fingerprints.length} Befunde ${decision === "accepted" ? "bestätigt"
        : decision === "rejected" ? "abgelehnt" : "wieder offen"}`);
    }
  } catch (err) {
    toast(`Speichern fehlgeschlagen: ${err.message}`, true);
    render();
  }
}

// --- Einstellungen: alle Rechte und Werte je Settings-Datei ----------------------
function otherSettings(s) {
  const out = [];
  const perms = s.permissions || {};
  for (const [k, v] of Object.entries(perms.other || {})) out.push([`permissions.${k}`, v]);
  for (const [k, v] of Object.entries(s.settings || {})) out.push([k, v]);
  return out;
}

function settingsEntryCount(s) {
  const p = s.permissions || {};
  return (p.allow || []).length + (p.ask || []).length + (p.deny || []).length + otherSettings(s).length;
}

function renderValue(v) {
  if (v === null || ["string", "number", "boolean"].includes(typeof v)) {
    return el("code", {}, typeof v === "string" ? v : JSON.stringify(v));
  }
  return el("pre", { class: "kv" }, JSON.stringify(v, null, 2));
}

function settingsCard(s) {
  const p = s.permissions || { allow: [], ask: [], deny: [] };
  let status;
  if (!s.exists) status = el("span", { class: "muted small" }, "nicht vorhanden");
  else if (s.parse && !s.parse.ok) status = el("span", { class: "file-status error small" }, "fehlerhaft");
  else status = el("span", { class: "file-status ok small" }, "ok");

  const head = el("div", { class: "settings-card-head" },
    el("h3", {}, LAYER[s.scope] || s.scope), status,
    el("div", { class: "grow" }),
  );

  if (!s.exists) {
    return el("article", { class: `settings-card layer-${s.scope} missing` }, head,
      el("span", { class: "path" }, s.path),
      el("p", { class: "muted small" }, "Datei nicht vorhanden – auf dieser Ebene ist nichts eingestellt."));
  }

  const lists = ["allow", "ask", "deny"].map((list) => {
    const rules = p[list] || [];
    return el("div", { class: "rule-group" },
      el("div", { class: "rule-group-head" }, chip(list), el("span", { class: "muted small" }, `${rules.length}`)),
      rules.length
        ? el("ul", { class: "rule-list" }, rules.map((r) => el("li", { class: r.valid ? null : "invalid" },
            el("code", {}, String(r.raw)),
            list === "allow" ? [" ", riskBadge(r.risk)] : null,
            r.valid ? null : el("span", { class: "rule-warn" },
              " ⚠ ungültig", r.suggestion ? ` – richtig: ${r.suggestion}` : ""))))
        : el("span", { class: "empty-cell" }, "–"));
  });

  const others = otherSettings(s);
  return el("article", { class: `settings-card layer-${s.scope}` },
    head,
    pathLink(s.path, { block: true }),
    s.parse && !s.parse.ok ? el("div", { class: "error-box small" }, s.parse.error) : null,
    el("h4", {}, "Rechte"),
    el("div", { class: "rule-groups" }, lists),
    el("h4", {}, "Weitere Einstellungen"),
    others.length
      ? el("dl", { class: "kv-list" }, others.map(([k, v]) => [
          el("dt", {}, k), el("dd", {}, renderValue(v))]))
      : el("span", { class: "empty-cell" }, "–"),
  );
}

function renderSettings(e) {
  const withGlobal = e.kind === "project" && state.compareGlobal;
  const files = [
    ...(withGlobal ? [...state.scan.managed.settings, ...state.scan.global.settings] : []),
    ...e.settings,
  ];
  const toOverview = el("button", { type: "button", class: "small-btn",
    onclick: () => select("tool:rights") }, "Alle Projekte in der Rechte-Übersicht vergleichen →");
  return el("div", {},
    e.kind === "project" ? el("div", { class: "filters" },
      el("label", {},
        el("input", { type: "checkbox", checked: state.compareGlobal,
                      onchange: (ev) => { state.compareGlobal = ev.target.checked; savePrefs(); render(); } }),
        " Global zum Vergleich einblenden"),
      el("span", { class: "muted small" }, "Werte so, wie sie in den Dateien stehen – geheime Werte maskiert"),
      toOverview,
    ) : el("div", { class: "filters" },
      el("span", { class: "muted small" }, "Werte so, wie sie in den Dateien stehen – geheime Werte maskiert"),
      toOverview),
    files.length ? el("div", { class: "settings-grid" }, files.map(settingsCard))
                 : empty("Keine Settings-Dateien."),
  );
}

// --- Rechte-Vergleich ---------------------------------------------------------
function renderRules(e) {
  const rows = e.analysis.rows;
  if (!rows.length) {
    return el("div", {}, empty("Keine Rechte-Regeln vorhanden – weder global noch in diesem Projekt."),
              el("div", { class: "section-gap" }), hooksSection(e, `rules:${e.id}`));
  }

  const hasManaged = state.scan.managed.settings.length > 0;
  const layers = e.kind === "global"
    ? (hasManaged ? ["managed", "global"] : ["global"])
    : [...(hasManaged ? ["managed"] : []), "global", "project", "local"];

  const findingsByKey = {};
  for (const f of e.analysis.findings) {
    if (f.rule_key) (findingsByKey[f.rule_key] ||= []).push(f);
  }
  const isDifferent = (r) => findingsByKey[r.key]
    || Object.keys(r.cells).some((l) => l === "project" || l === "local")
    || r.restricted_by.length > 0;
  const visible = (e.kind === "project" && state.onlyDiff) ? rows.filter(isDifferent) : rows;

  const filter = e.kind === "project" ? el("div", { class: "filters" },
    el("label", {},
      el("input", { type: "checkbox", checked: state.onlyDiff,
                    onchange: (ev) => { state.onlyDiff = ev.target.checked; savePrefs(); render(); } }),
      " Nur Abweichungen zeigen"),
    el("span", { class: "muted small" }, `${visible.length} von ${rows.length} Regeln · wirksam: deny vor ask vor allow`),
  ) : null;

  const findingCell = (r) => {
    const list = (findingsByKey[r.key] || []).sort((a, b) => LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level]);
    if (!list.length) return el("span", { class: "empty-cell" }, "–");
    return list.map((f) => el("div", {},
      isAcked(f) ? el("span", { class: "acked-label" }, "✓ ", f.title)
      : isRejected(f) ? el("span", { class: "rejected-label" }, "✗ ", f.title)
      : el("span", { class: `level ${f.level}` }, f.title)));
  };

  const table = el("table", {},
    el("thead", {}, el("tr", {},
      el("th", {}, "Regel"), layers.map((l) => el("th", {}, LAYER[l])),
      el("th", {}, "Wirksam"), el("th", {}, "Befund"))),
    el("tbody", {}, visible.map((r) => el("tr", {},
      el("td", { class: "rule" }, r.key),
      layers.map((l) => el("td", {}, r.cells[l] ? r.cells[l].map(chip) : el("span", { class: "empty-cell" }, "–"))),
      el("td", {}, chip(r.effective),
        r.restricted_by.length ? el("span", { class: "via" }, "durch ", r.restricted_by.map((x) => x.key).join(", ")) : null),
      el("td", {}, findingCell(r)),
    ))),
  );

  return el("div", {}, filter,
    visible.length ? el("div", { class: "table-wrap" }, table)
                   : empty("Keine Abweichungen – alle Regeln kommen aus Global."),
    el("div", { class: "section-gap" }), hooksSection(e, `rules:${e.id}`));
}

// --- Dateien (Phase 5: Vorschau) ------------------------------------------------
function renderFiles(e) {
  const settingsRows = e.settings.map((s) => {
    const p = s.permissions || {};
    let status;
    if (!s.exists) status = el("span", { class: "muted" }, "nicht vorhanden");
    else if (s.parse && !s.parse.ok) status = el("span", { class: "file-status error" }, "fehlerhaft");
    else status = el("span", { class: "file-status ok" }, "ok");
    const other = { ...(s.settings || {}) };
    delete other.hooks;
    if (p.other && Object.keys(p.other).length) other.permissions = p.other;
    return el("tr", {},
      el("td", {}, LAYER[s.scope] || s.scope),
      el("td", {}, pathLink(s.path, { exists: s.exists })),
      el("td", {}, status),
      el("td", {}, s.exists && s.permissions ? `${p.allow.length} / ${p.ask.length} / ${p.deny.length}`
                                             : el("span", { class: "empty-cell" }, "–")),
      el("td", {}, Object.keys(other).length ? el("div", { class: "kv" }, JSON.stringify(other, null, 2))
                                             : el("span", { class: "empty-cell" }, "–")),
    );
  });

  const md = [...e.markdown].sort((a, b) => a.relative.localeCompare(b.relative));
  const preview = md.find((m) => m.path === state.mdPreview);
  const mdRows = md.map((m) => el("tr", { class: m.path === state.mdPreview ? "selected" : null },
    el("td", {}, MD_CATEGORY[m.category] || m.category),
    el("td", {}, el("button", { type: "button", class: "path-link mono-link", title: "Datei öffnen",
                                onclick: () => openPath(m.path) }, m.relative)),
    el("td", {}, m.title || el("span", { class: "empty-cell" }, "–")),
    el("td", {}, m.error ? el("span", { class: "file-status error" }, m.error)
      : m.skipped ? el("span", { class: "muted small", title: "Aus Sicherheits- bzw. Leistungsgründen nicht gelesen" },
                       `übersprungen: ${m.skipped}`)
      : `${m.lines ?? 0}`),
    el("td", { class: "nowrap" },
      el("button", { type: "button", class: "small-btn",
                     onclick: () => { state.mdPreview = state.mdPreview === m.path ? null : m.path; render(); } },
         m.path === state.mdPreview ? "Schließen" : "Vorschau"),
      " ",
      el("button", { type: "button", class: "small-btn",
                     onclick: () => { state.mdA = m.path; state.diff = null; select("tool:markdown"); } },
         "Vergleichen …")),
  ));

  return el("div", {},
    el("section", { class: "section" },
      el("h3", {}, "Settings-Dateien"),
      el("div", { class: "table-wrap" }, el("table", {},
        el("thead", {}, el("tr", {},
          el("th", {}, "Ebene"), el("th", {}, "Pfad"), el("th", {}, "Status"),
          el("th", {}, "allow / ask / deny"), el("th", {}, "Weitere Einstellungen"))),
        el("tbody", {}, settingsRows)))),
    el("section", { class: "section" },
      el("h3", {}, `Markdown-Dateien (${md.length})`),
      md.length ? el("div", { class: "table-wrap" }, el("table", {},
          el("thead", {}, el("tr", {},
            el("th", {}, "Art"), el("th", {}, "Datei"), el("th", {}, "Titel"), el("th", {}, "Zeilen"), el("th", {}, ""))),
          el("tbody", {}, mdRows)))
        : empty("Keine Markdown-Dateien gefunden.")),
    preview ? renderMdPreview(preview) : null,
  );
}

function renderMdPreview(m) {
  return el("section", { class: "section" },
    el("div", { class: "section-head" },
      el("h3", {}, "Vorschau: ", el("code", {}, m.relative)),
      el("label", { class: "small" },
        el("input", { type: "checkbox", checked: state.mdRaw,
                      onchange: (ev) => { state.mdRaw = ev.target.checked; render(); } }),
        " Quelltext")),
    pathLink(m.path, { block: true }),
    m.truncated ? el("p", { class: "muted small" }, "Datei ist sehr groß – nur der Anfang wird gezeigt.") : null,
    el("div", { class: "preview" },
      state.mdRaw ? el("pre", { class: "md-code" }, m.content || "") : window.renderMarkdown(m.content || "")),
  );
}

// --- Hooks & MCP (Phase 7) --------------------------------------------------------
function renderExtras(e) {
  const mcpRows = e.mcp.map((m) => el("tr", {},
    el("td", {}, LAYER[m.layer] || m.layer),
    el("td", { class: "rule" }, m.name),
    el("td", {}, m.type),
    el("td", { class: "rule" }, m.target),
    el("td", {}, pathLink(m.source)),
  ));

  const inherited = e.kind === "project" ? (state.scan.global.mcp || []) : [];

  return el("div", {},
    hooksSection(e, `extras:${e.id}`),
    el("p", { class: "muted small" }, "Abweichende Hooks gegenüber Global erscheinen als Warnung unter „Befunde“. "
      + "Alle Hooks aller Projekte: Werkzeug „Hooks“ in der Seitenleiste."),
    el("section", { class: "section" },
      el("h3", {}, "MCP-Server"),
      mcpRows.length ? el("div", { class: "table-wrap" }, el("table", {},
          el("thead", {}, el("tr", {}, el("th", {}, "Ebene"), el("th", {}, "Name"), el("th", {}, "Typ"),
                                       el("th", {}, "Ziel"), el("th", {}, "Quelle"))),
          el("tbody", {}, mcpRows)))
        : empty(e.kind === "global" ? "Keine globalen MCP-Server." : "Keine eigenen MCP-Server in diesem Projekt."),
      inherited.length ? el("p", { class: "muted small" },
        `Zusätzlich global verfügbar: ${inherited.map((m) => m.name).join(", ")}`) : null),
  );
}

// ==========================================================================
// Hooks: Übersicht, Kurzbeschreibung, Seiten, Kopieren/Verschieben
// ==========================================================================
// Ein Hook ist ein Befehl, den Claude Code bei einem Ereignis automatisch
// ausführt (z. B. „Stop“ = Antwort fertig). Der Scanner liefert je Settings-
// Datei die Liste „hooks“ mit Kurzbeschreibung und Prüfsumme (sha).
const HOOK_EVENT_ORDER = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest", "PostToolUse",
  "PostToolUseFailure", "Notification", "SubagentStart", "SubagentStop", "Stop", "PreCompact", "PostCompact",
  "SessionEnd"];
const PAGE_SIZES = [10, 25, 50, 100];

// Alle Hooks aus einer Liste von Settings-Dateien (je Datei ihre Einträge)
function hooksOfFiles(e, files, inherited) {
  const rows = [];
  for (const s of files) {
    if (!s.exists) continue;
    for (const h of s.hooks || []) {
      rows.push({ ...h, entity: e, scope: s.scope, path: s.path, inherited,
                  key: `${s.path}#${h.event}#${h.group}#${h.index}` });
    }
  }
  return rows;
}

// Alle Hooks, jede Datei genau einmal (für die Übersicht)
function allHookRows() {
  const items = entities();
  const rows = items.flatMap((e) => hooksOfFiles(e, e.settings, false));
  const bySha = new Map();
  for (const r of rows) bySha.set(r.sha, (bySha.get(r.sha) || 0) + 1);
  for (const r of rows) r.copies = bySha.get(r.sha) - 1;
  return rows;
}

// Was in einem Projekt wirksam ist: globale Hooks (geerbt) + eigene
function effectiveHookRows(e) {
  const all = allHookRows();
  const own = all.filter((r) => r.entity.id === e.id);
  if (e.kind !== "project") return own;
  const inherited = all.filter((r) => r.entity.id === "global").map((r) => ({ ...r, inherited: true }));
  return [...inherited, ...own];
}

function sortHooks(rows) {
  const order = (ev) => { const i = HOOK_EVENT_ORDER.indexOf(ev); return i < 0 ? 99 : i; };
  const layer = { managed: 0, global: 1, project: 2, local: 3 };
  return [...rows].sort((a, b) =>
    (a.entity.kind === "global" ? -1 : 0) - (b.entity.kind === "global" ? -1 : 0)
    || a.entity.name.localeCompare(b.entity.name, "de")
    || layer[a.scope] - layer[b.scope]
    || order(a.event) - order(b.event) || a.group - b.group || a.index - b.index);
}

// --- Seiten ------------------------------------------------------------------------
// state.pages[key] = aktuelle Seite (ab 0); state.pageSize gilt für alle Hook-Tabellen.
// controls ist eine Funktion, damit die Leiste über und unter der Tabelle stehen kann.
function paginate(list, key) {
  const size = state.pageSize;
  const pages = Math.max(1, Math.ceil(list.length / size));
  const page = Math.min(state.pages[key] || 0, pages - 1);
  const from = page * size;
  const items = list.slice(from, from + size);
  const go = (p) => { state.pages[key] = Math.max(0, Math.min(pages - 1, p)); render(); };
  const controls = list.length > PAGE_SIZES[0] ? () => el("div", { class: "pager" },
    el("button", { type: "button", class: "small-btn", disabled: page === 0 ? true : null,
                   onclick: () => go(0), title: "Erste Seite" }, "«"),
    el("button", { type: "button", class: "small-btn", disabled: page === 0 ? true : null,
                   onclick: () => go(page - 1) }, "‹ Zurück"),
    el("span", { class: "small" }, `Seite ${page + 1} von ${pages}`),
    el("button", { type: "button", class: "small-btn", disabled: page >= pages - 1 ? true : null,
                   onclick: () => go(page + 1) }, "Weiter ›"),
    el("button", { type: "button", class: "small-btn", disabled: page >= pages - 1 ? true : null,
                   onclick: () => go(pages - 1), title: "Letzte Seite" }, "»"),
    el("span", { class: "muted small" }, `${from + 1}–${from + items.length} von ${list.length}`),
    el("label", { class: "small" }, "Pro Seite ",
      el("select", { onchange: (ev) => { state.pageSize = Number(ev.target.value); state.pages = {};
                                         savePrefs(); render(); } },
        PAGE_SIZES.map((n) => el("option", { value: String(n), selected: n === size ? true : null }, String(n))))),
  ) : null;
  return { items, controls };
}

// --- Darstellung -----------------------------------------------------------------
const HOOK_RISK = { high: "hohes Risiko", medium: "erhöhtes Risiko" };

function hookCommandCell(r) {
  const text = r.command || JSON.stringify(r.hook);
  const short = text.length > 90 ? text.slice(0, 90) + " …" : text;
  return text.length > 90
    ? el("details", { class: "hook-cmd" }, el("summary", {}, el("code", {}, short)), el("code", { class: "full" }, text))
    : el("code", { class: "hook-cmd" }, text);
}

function hookTable(rows, opts = {}) {
  const { key, showEntity = false, emptyText = "Keine Hooks." } = opts;
  if (!rows.length) return empty(emptyText);
  const { items, controls } = paginate(rows, key);
  const table = el("table", { class: "hooks-table" },
    el("thead", {}, el("tr", {},
      showEntity ? el("th", {}, "Projekt") : null,
      el("th", {}, "Ebene"), el("th", {}, "Wann"), el("th", {}, "Was passiert"),
      el("th", {}, "Befehl"), el("th", {}, ""))),
    el("tbody", {}, items.map((r) => el("tr", { class: r.inherited ? "inherited" : null },
      showEntity ? el("td", {}, el("button", { type: "button", class: "link-btn",
        onclick: () => { state.tab = "extras"; select(r.entity.id); } }, r.entity.name)) : null,
      el("td", { class: "nowrap" }, LAYER[r.scope] || r.scope,
        r.inherited ? el("span", { class: "via" }, "von Global geerbt") : null),
      el("td", {}, el("strong", {}, r.event),
        el("span", { class: "via" }, r.description.when),
        r.description.where !== "immer" ? el("span", { class: "via" }, r.description.where) : null),
      el("td", {}, r.description.what,
        r.description.notes.length ? el("span", { class: "via" }, r.description.notes.join(" · ")) : null,
        r.description.risk ? el("span", { class: `hook-risk ${r.description.risk}` }, HOOK_RISK[r.description.risk]) : null,
        r.copies ? el("span", { class: "via" }, `gleich in ${r.copies} weiteren Datei${r.copies > 1 ? "en" : ""}`) : null),
      el("td", {}, hookCommandCell(r),
        el("span", { class: "via" }, [r.type !== "command" ? `Typ: ${r.type}` : null,
          r.timeout ? `Zeitlimit: ${r.timeout} s` : null].filter(Boolean).join(" · ") || null)),
      el("td", { class: "nowrap" }, r.scope === "managed" ? el("span", { class: "muted small" }, "verwaltet")
        : el("button", { type: "button", class: "small-btn", onclick: () => openHookTransfer(r) },
             "Kopieren / Verschieben …")),
    ))));
  return el("div", {}, controls && controls(), el("div", { class: "table-wrap" }, table),
            controls && items.length >= 10 ? controls() : null);
}

// --- Werkzeug „Hooks“ -------------------------------------------------------------
function renderHooksTool() {
  const all = sortHooks(allHookRows());
  const f = state.hookFilter;
  const events = [...new Set(all.map((r) => r.event))]
    .sort((a, b) => (HOOK_EVENT_ORDER.indexOf(a) + 100) % 200 - (HOOK_EVENT_ORDER.indexOf(b) + 100) % 200);
  const owners = [...new Map(all.map((r) => [r.entity.id, r.entity.name])).entries()];
  const q = f.query.trim().toLowerCase();
  const rows = all.filter((r) =>
    (!f.event || r.event === f.event)
    && (!f.entity || r.entity.id === f.entity)
    && (!f.scope || r.scope === f.scope)
    && (!f.risk || r.description.risk)
    && (!q || [r.entity.name, r.event, r.command, r.description.summary, r.matcher].join(" ").toLowerCase().includes(q)));
  const setF = (k, v) => { state.hookFilter = { ...state.hookFilter, [k]: v }; state.pages.hooks = 0; render(); };
  const byEvent = new Map();
  for (const r of all) byEvent.set(r.event, (byEvent.get(r.event) || 0) + 1);
  const projectsWithHooks = new Set(all.filter((r) => r.entity.kind === "project").map((r) => r.entity.id)).size;

  return [
    el("div", { class: "page-head" }, el("h2", {}, "Hooks")),
    el("p", { class: "muted" }, "Alle Hooks aus Global und allen Projekten – mit Kurzbeschreibung, was sie tun. "
      + "Über „Kopieren / Verschieben …“ lässt sich ein Hook in andere Projekte übernehmen."),
    el("details", { class: "help-box" },
      el("summary", {}, "Was sind Hooks?"),
      el("p", {}, "Ein Hook ist ein Befehl, den Claude Code bei einem bestimmten Ereignis ",
        el("strong", {}, "automatisch"), " ausführt – ohne Rückfrage. Beispiele: einen Ton abspielen, wenn Claude fertig ist ",
        "(", el("code", {}, "Stop"), "), Code formatieren, nachdem eine Datei bearbeitet wurde (", el("code", {}, "PostToolUse"),
        "), oder einen Befehl prüfen, bevor er läuft (", el("code", {}, "PreToolUse"), ")."),
      el("p", {}, "Hooks aus ", el("strong", {}, "Global"), " gelten in jedem Projekt. Hooks eines Projekts stehen in ",
        el("code", {}, ".claude/settings.json"), " (geteilt, meist im Git) oder ", el("code", {}, ".claude/settings.local.json"),
        " (nur auf diesem Rechner). Alle zutreffenden Hooks laufen – ein Projekt-Hook ersetzt keinen globalen."),
      el("p", { class: "muted small" }, "Die Kurzbeschreibung wird anhand typischer Befehle erkannt und ist eine Hilfe, "
        + "keine Garantie. Maßgeblich ist der Befehl daneben (Geheimnisse darin sind maskiert).")),
    unreadHooksNotice(),
    el("div", { class: "hook-stats" },
      el("span", {}, el("strong", {}, String(all.length)), " Hooks"),
      el("span", {}, el("strong", {}, String(projectsWithHooks)), ` von ${entities().length - 1} Projekten mit eigenen Hooks`),
      [...byEvent.entries()].map(([ev, n]) => el("button", {
        type: "button", class: `small-btn${f.event === ev ? " primary" : ""}`,
        onclick: () => setF("event", f.event === ev ? "" : ev), title: "Nach Ereignis filtern",
      }, `${ev} (${n})`))),
    all.length ? el("div", { class: "filters" },
      el("input", { class: "search", type: "search", placeholder: "Suchen (Befehl, Beschreibung, Projekt) …",
                    value: f.query, oninput: (ev) => { state.hookFilter.query = ev.target.value; state.pages.hooks = 0;
                      clearTimeout(renderHooksTool.t); renderHooksTool.t = setTimeout(() => {
                        render(); const s = document.querySelector(".filters .search");
                        if (s) { s.focus(); s.setSelectionRange(s.value.length, s.value.length); } }, 250); } }),
      el("select", { onchange: (ev) => setF("entity", ev.target.value) },
        el("option", { value: "" }, "Alle Projekte"),
        owners.map(([id, name]) => el("option", { value: id, selected: f.entity === id ? true : null }, name))),
      el("select", { onchange: (ev) => setF("event", ev.target.value) },
        el("option", { value: "" }, "Alle Ereignisse"),
        events.map((ev) => el("option", { value: ev, selected: f.event === ev ? true : null }, ev))),
      el("select", { onchange: (ev) => setF("scope", ev.target.value) },
        el("option", { value: "" }, "Alle Ebenen"),
        ["global", "project", "local", "managed"].map((s) => el("option", { value: s, selected: f.scope === s ? true : null }, LAYER[s]))),
      el("label", {}, el("input", { type: "checkbox", checked: f.risk, onchange: (ev) => setF("risk", ev.target.checked) }),
        " Nur mit Risiko"),
      (f.query || f.event || f.entity || f.scope || f.risk) ? el("button", { type: "button", class: "link-btn",
        onclick: () => { state.hookFilter = { query: "", event: "", entity: "", scope: "", risk: false }; render(); } },
        "Filter zurücksetzen") : null,
      el("span", { class: "muted small" }, `${rows.length} von ${all.length}`)) : null,
    hookTable(rows, { key: "hooks", showEntity: true,
      emptyText: all.length ? "Kein Hook passt zu den Filtern." : "Noch keine Hooks – weder global noch in einem Projekt." }),
  ];
}

// Settings-Dateien mit Hooks, die Claude Code nicht liest (falscher Ort/Name).
// Ihre Hooks stehen bewusst nicht in der Liste – sie werden nie ausgeführt.
function unreadHookFiles() {
  const out = [];
  for (const p of state.scan.projects) {
    const findings = (state.scan.analysis.projects[p.path] || {}).findings || [];
    for (const m of p.misplaced || []) {
      if (!m.hooks) continue;
      const finding = findings.find((f) => f.type === "misplaced" && f.rule_key === `datei:${m.relative}`);
      if (finding && isAcked(finding)) continue;   // als Sicherungskopie bestätigt
      out.push({ project: p, file: m });
    }
  }
  return out;
}

function unreadHooksNotice() {
  const list = unreadHookFiles();
  if (!list.length) return null;
  const n = list.length;
  return el("div", { class: "notice-box" },
    el("strong", {}, n === 1 ? "1 Settings-Datei mit Hooks wird nicht gelesen. "
                             : `${n} Settings-Dateien mit Hooks werden nicht gelesen. `),
    (n === 1 ? "Sie liegt" : "Sie liegen") + " an einer Stelle oder unter einem Namen, die Claude Code nicht kennt. "
    + "Diese Hooks werden nie ausgeführt und stehen deshalb nicht in der Liste unten. "
    + "Ein Klick auf das Projekt zeigt, wohin die Datei gehört.",
    el("ul", {}, list.map(({ project, file }) => el("li", {},
      el("button", { type: "button", class: "link-btn", onclick: () => select(project.path),
                     title: "Projekt öffnen – dort steht, wohin die Datei gehört" }, project.relative),
      ": ", el("code", {}, file.relative),
      ` (${file.hooks === 1 ? "1 Hook" : `${file.hooks} Hooks`}) – gehört nach `,
      el("code", {}, file.expected_relative)))));
}

// Abschnitt für Projektansichten (Rechte-Vergleich und Hooks & MCP)
function hooksSection(e, key) {
  const rows = sortHooks(effectiveHookRows(e));
  const own = rows.filter((r) => !r.inherited).length;
  return el("section", { class: "section" },
    el("h3", {}, `Hooks (${rows.length})`),
    el("p", { class: "muted small" }, e.kind === "project"
      ? `Befehle, die in diesem Projekt automatisch laufen: ${own} eigene, ${rows.length - own} von Global geerbt.`
      : "Befehle, die in jedem Projekt automatisch laufen."),
    hookTable(rows, { key, emptyText: e.kind === "project"
      ? "In diesem Projekt laufen keine Hooks – weder eigene noch globale." : "Keine globalen Hooks." }));
}

// --- Kopieren / Verschieben ---------------------------------------------------------
function openHookTransfer(r) {
  const modal = document.getElementById("modal");
  const items = entities();
  const t = { mode: "copy", scope: "project", selected: new Set(), query: "" };

  // Ziel-Datei eines Projekts/Global für die gewählte Ebene
  const targetFile = (e) => e.kind === "global"
    ? e.settings.find((s) => s.scope === "global")
    : e.settings.find((s) => s.scope === t.scope);
  const status = (e) => {
    const file = targetFile(e);
    if (!file) return { disabled: true, note: "nicht verfügbar" };
    if (file.path === r.path) return { disabled: true, note: "Quelle" };
    if ((file.hooks || []).some((h) => h.sha === r.sha)) return { disabled: true, note: "bereits vorhanden" };
    return { disabled: false, note: file.exists ? null : "Datei wird angelegt" };
  };

  const hookBox = () => el("div", { class: "hook-box" },
    el("div", {}, el("strong", {}, r.event), " · ", r.description.summary),
    el("code", { class: "hook-cmd full" }, r.command),
    el("div", { class: "muted small" }, "Quelle: ", r.entity.name, ` (${LAYER[r.scope]}) – `, el("span", { class: "path" }, r.path)));

  const form = () => {
    const q = t.query.trim().toLowerCase();
    const list = items.filter((e) => !q || e.name.toLowerCase().includes(q));
    for (const id of [...t.selected]) { const e = findEntity(id); if (!e || status(e).disabled) t.selected.delete(id); }
    const next = el("button", { type: "button", class: "primary", disabled: t.selected.size ? null : true,
                                onclick: () => showPreview() }, "Weiter zur Vorschau");
    const modeCard = (mode, title, text) => el("label", { class: `choice${t.mode === mode ? " active" : ""}` },
      el("input", { type: "radio", name: "hook-mode", checked: t.mode === mode ? true : null,
                    onchange: () => { t.mode = mode; form(); } }),
      el("span", {}, el("strong", {}, title), el("span", { class: "muted small block" }, text)));
    modal.replaceChildren(...[
      el("h2", { id: "modal-title" }, "Hook kopieren oder verschieben"),
      hookBox(),
      el("h3", { class: "modal-sub" }, "1. Was soll passieren?"),
      el("div", { class: "choices" },
        modeCard("copy", "Kopieren", `Der Hook bleibt in ${r.entity.name} und kommt zusätzlich in die Ziele.`),
        modeCard("move", "Verschieben", `Der Hook wird aus ${r.entity.name} entfernt und in die Ziele eingefügt.`)),
      el("h3", { class: "modal-sub" }, "2. In welche Datei der Projekte?"),
      el("div", { class: "choices" },
        el("label", { class: `choice${t.scope === "project" ? " active" : ""}` },
          el("input", { type: "radio", name: "hook-scope", checked: t.scope === "project" ? true : null,
                        onchange: () => { t.scope = "project"; form(); } }),
          el("span", {}, el("strong", {}, "Projekt"), el("span", { class: "muted small block" },
            ".claude/settings.json – geteilt, landet meist im Git"))),
        el("label", { class: `choice${t.scope === "local" ? " active" : ""}` },
          el("input", { type: "radio", name: "hook-scope", checked: t.scope === "local" ? true : null,
                        onchange: () => { t.scope = "local"; form(); } }),
          el("span", {}, el("strong", {}, "Lokal"), el("span", { class: "muted small block" },
            ".claude/settings.local.json – nur auf diesem Rechner")))),
      el("p", { class: "muted small" }, "Global hat nur eine Datei (settings.json) – ein Hook dort gilt in allen Projekten."),
      el("h3", { class: "modal-sub" }, `3. Ziele wählen (${t.selected.size} gewählt)`),
      items.length > 8 ? el("input", { class: "search", type: "search", placeholder: "Projekt suchen …", value: t.query,
        oninput: (ev) => { t.query = ev.target.value; form(); const s = modal.querySelector(".search");
                           s.focus(); s.setSelectionRange(s.value.length, s.value.length); } }) : null,
      el("div", { class: "filters" },
        el("button", { type: "button", class: "link-btn", onclick: () => {
          list.forEach((e) => { if (!status(e).disabled && e.kind === "project") t.selected.add(e.id); }); form(); } },
          "Alle Projekte"),
        el("button", { type: "button", class: "link-btn", onclick: () => { t.selected.clear(); form(); } }, "Keine")),
      el("div", { class: "target-list" }, list.map((e) => {
        const st = status(e);
        return el("label", { class: `target${st.disabled ? " disabled" : ""}` },
          el("input", { type: "checkbox", disabled: st.disabled ? true : null, checked: t.selected.has(e.id) ? true : null,
                        onchange: (ev) => { ev.target.checked ? t.selected.add(e.id) : t.selected.delete(e.id); form(); } }),
          el("span", { class: "grow" }, e.name, e.kind === "global" ? el("span", { class: "muted small" }, " (alle Projekte)") : null),
          st.note ? el("span", { class: "muted small" }, st.note) : null);
      })),
      el("div", { class: "modal-actions" },
        el("button", { type: "button", onclick: () => modal.close() }, "Abbrechen"),
        next),
    ].filter(Boolean));
  };

  const request = () => ({
    source: r.path, sha: r.sha, mode: t.mode,
    targets: [...t.selected].map((id) => ({ id, scope: id === "global" ? "global" : t.scope })),
  });

  const showPreview = async () => {
    modal.replaceChildren(el("p", { class: "muted" }, "Vorschau wird erstellt …"));
    let p;
    try {
      p = await api("/api/hooks/preview", request());
    } catch (err) {
      modal.replaceChildren(
        el("h2", { id: "modal-title" }, "Nicht möglich"),
        el("div", { class: "error-box" }, err.message),
        el("div", { class: "modal-actions" },
          el("button", { type: "button", onclick: () => form() }, "‹ Zurück"),
          el("button", { type: "button", onclick: () => modal.close() }, "Schließen")));
      return;
    }
    const isMove = p.mode === "move";
    const targets = p.files.filter((x) => x.role === "target");
    const targetNames = targets.map((x) => `${x.name} (${LAYER[x.scope]})`).join(", ");
    let sharedOk = false;
    const go = el("button", { type: "button", class: `primary${isMove ? " danger" : ""}`,
                              disabled: p.shared ? true : null, onclick: (ev) => apply(ev, p, sharedOk) },
                  isMove ? "Jetzt verschieben" : "Jetzt kopieren");
    modal.replaceChildren(...[
      el("h2", { id: "modal-title" }, isMove ? "Hook verschieben?" : "Hook kopieren?"),
      el("div", { class: `mode-banner ${p.mode}` },
        el("strong", {}, isMove ? "Verschieben" : "Kopieren"),
        el("p", {}, isMove
          ? [`Der Hook wird aus ${p.source.name} (${LAYER[p.source.scope]}) `, el("strong", {}, "entfernt"),
             targets.length ? ` und in ${targetNames} eingefügt.` : " – in den Zielen ist er bereits vorhanden."]
          : [`Der Hook bleibt in ${p.source.name} (${LAYER[p.source.scope]}) und wird zusätzlich in ${targetNames} eingefügt.`]),
        el("button", { type: "button", class: "link-btn", onclick: () => { t.mode = isMove ? "copy" : "move"; showPreview(); } },
           isMove ? "Doch nur kopieren (Hook bleibt in der Quelle)" : "Stattdessen verschieben")),
      hookBox(),
      p.skipped.length ? el("p", { class: "muted small" }, "Übersprungen: ",
        p.skipped.map((x) => `${x.name} (${LAYER[x.scope]}) – ${x.reason}`).join("; ")) : null,
      el("h3", { class: "modal-sub" }, "Änderungen an den Dateien"),
      p.files.map((x, i) => el("details", { class: "section", open: i === 0 ? true : null },
        el("summary", {}, el("strong", {}, x.role === "source" ? "Quelle – Hook wird entfernt: " : "Ziel – Hook wird eingefügt: "),
          `${x.name} (${LAYER[x.scope]})`, x.created ? " · Datei wird neu angelegt" : "", " ", locationBadge(x.location),
          el("span", { class: "path block" }, x.path)),
        renderDiff(x.diff, { a: "Vorher", b: "Nachher", diff: "Änderung" }))),
      el("p", { class: "muted small" }, "Vor dem Schreiben wird von jeder vorhandenen Datei eine Sicherungskopie angelegt. "
        + "Die Dateien werden neu formatiert; Kommentare darin gehen verloren. Rückgängig jederzeit unter „Änderungen“."),
      p.shared ? el("div", { class: "trust-box" },
        el("strong", {}, "Geteilte Datei"),
        el("p", { class: "small" }, "Mindestens eine Datei liegt auf einem Netzlaufwerk oder in der Cloud. "
          + "Die Änderung gilt damit für alle, die dieses Projekt nutzen."),
        el("label", { class: "small" }, el("input", { type: "checkbox",
          onchange: (ev) => { sharedOk = ev.target.checked; go.disabled = !sharedOk; } }),
          " Ich habe verstanden, dass die Änderung auch andere betrifft")) : null,
      el("div", { class: "modal-error" }),
      el("div", { class: "modal-actions" },
        el("button", { type: "button", onclick: () => modal.close() }, "Abbrechen"),
        el("button", { type: "button", onclick: () => form() }, "‹ Zurück zur Auswahl"),
        go),
    ].flat(Infinity).filter(Boolean));
  };

  const apply = async (ev, p, sharedOk) => {
    ev.target.disabled = true;
    ev.target.textContent = "Wird geschrieben …";
    try {
      const data = await api("/api/hooks/apply", { ...request(), mode: p.mode,
        confirmed: Object.fromEntries(p.files.map((x) => [x.path, x.after_sha])),
        confirm_shared: p.shared ? sharedOk : false });
      state.scan = data.scan;
      await loadChanges();
      render();
      done(data.change, p);
    } catch (err) {
      modal.querySelector(".modal-error").replaceChildren(el("div", { class: "error-box" }, err.message));
      ev.target.disabled = false;
      ev.target.textContent = p.mode === "move" ? "Jetzt verschieben" : "Jetzt kopieren";
    }
  };

  // Ergebnis – mit „Rückgängig“ direkt hier, falls Kopieren und Verschieben verwechselt wurden
  const done = (change, p) => {
    const undoBtn = el("button", { type: "button", onclick: async (ev) => {
      ev.target.disabled = true;
      try {
        const data = await api("/api/undo", { id: change.id });
        state.scan = data.scan;
        await loadChanges();
        render();
        modal.close();
        toast("Rückgängig gemacht – alle Dateien sind wieder wie vorher.");
      } catch (err) {
        modal.querySelector(".modal-error").replaceChildren(el("div", { class: "error-box" }, err.message));
        ev.target.disabled = false;
      }
    } }, p.mode === "move" ? "Rückgängig (doch nicht verschieben)" : "Rückgängig (doch nicht kopieren)");
    modal.replaceChildren(
      el("h2", { id: "modal-title" }, p.mode === "move" ? "Hook verschoben ✓" : "Hook kopiert ✓"),
      el("p", {}, change.message),
      el("ul", { class: "involved" }, change.files.map((x) => el("li", {}, pathLink(x.path),
        x.created ? " – neu angelegt" : [" — Sicherung: ", pathLink(x.backup)]))),
      el("p", { class: "muted small" }, "Verwechselt? „Rückgängig“ stellt alle Dateien wieder her "
        + "(auch später noch unter „Änderungen“, solange die Dateien nicht erneut verändert wurden)."),
      el("div", { class: "modal-error" }),
      el("div", { class: "modal-actions" }, undoBtn,
        el("button", { type: "button", class: "primary", onclick: () => modal.close() }, "Fertig")),
    );
  };

  form();
  if (!modal.open) modal.showModal();
}

// ==========================================================================
// Falsch abgelegte Settings-Datei richtig ablegen (verschieben)
// ==========================================================================
async function openRelocate(f) {
  if (serverOutdated()) {
    toast("Der Dashboard-Server ist veraltet – bitte neu starten (siehe Hinweis oben).", true);
    return;
  }
  const ref = f.involved[0];
  const project = state.scan.projects.find((p) => (p.misplaced || []).some((m) => m.path === ref.path));
  if (!project) { toast("Datei nicht mehr im Scan – bitte neu scannen.", true); return; }
  const body = { project: project.path, relative: ref.raw };
  const modal = document.getElementById("modal");
  let plan;
  try {
    plan = await api("/api/relocate/preview", body);
  } catch (err) {
    toast(err.message, true);
    return;
  }

  const yes = el("button", { type: "button", class: "primary", onclick: async (ev) => {
    ev.target.disabled = true;
    try {
      const data = await api("/api/relocate/apply", { ...body, confirmed: {
        source_sha: plan.source_sha, existing: plan.existing, existing_sha: plan.existing_sha } });
      state.scan = data.scan;
      await loadChanges();
      render();
      done(data.change);
    } catch (err) {
      modal.querySelector(".modal-error").replaceChildren(el("div", { class: "error-box" }, err.message));
      ev.target.disabled = false;
    }
  } }, "Ja, verschieben");

  // replaceChildren würde null als Text „null“ einfügen → leere Teile herausfiltern
  modal.replaceChildren(...[
    el("h2", { id: "modal-title" }, "Datei richtig ablegen"),
    el("p", {}, el("strong", {}, "Soll die Datei in den korrekten Ordner verschoben werden?")),
    el("dl", { class: "move-plan" },
      el("dt", {}, "Datei"), el("dd", {}, el("code", {}, plan.relative)),
      el("dt", {}, "wird verschoben nach"), el("dd", {}, el("code", {}, plan.target_relative)),
      el("dt", {}, "im Projekt"), el("dd", {}, plan.project_name)),
    plan.existing ? el("div", { class: "notice-box" },
      el("strong", {}, `Dort gibt es schon eine Datei „${plan.target_relative}“. `),
      `Sie wird in „${plan.renamed_name}“ umbenannt, damit die Datei verschoben werden kann. `
      + "Danach wird die umbenannte Datei nicht mehr gelesen – ihre Einträge wirken nicht mehr, "
      + "bis du sie selbst übernimmst.") : null,
    plan.hooks ? el("p", { class: "muted small" }, `Danach führt Claude Code ${plan.hooks === 1
      ? "den Hook" : `die ${plan.hooks} Hooks`} aus dieser Datei in diesem Projekt aus (in neuen Sitzungen).`) : null,
    el("p", { class: "muted small" }, "Es wird nur verschoben und umbenannt, kein Inhalt verändert. "
      + "Rückgängig ist danach jederzeit unter „Änderungen“ möglich."),
    el("div", { class: "modal-error" }),
    el("div", { class: "modal-actions" },
      el("button", { type: "button", onclick: () => modal.close() }, "Nein"),
      yes),
  ].filter(Boolean));
  if (!modal.open) modal.showModal();

  function done(change) {
    const r = change.relocate;
    const undoBtn = el("button", { type: "button", onclick: async (ev) => {
      ev.target.disabled = true;
      try {
        const data = await api("/api/undo", { id: change.id });
        state.scan = data.scan;
        await loadChanges();
        render();
        modal.close();
        toast("Rückgängig gemacht – die Dateien liegen wieder wie vorher.");
      } catch (err) {
        modal.querySelector(".modal-error").replaceChildren(el("div", { class: "error-box" }, err.message));
        ev.target.disabled = false;
      }
    } }, "Rückgängig");
    modal.replaceChildren(...[
      el("h2", { id: "modal-title" }, "Datei verschoben ✓"),
      el("p", {}, `„${r.relative}“ liegt jetzt in „${r.target_relative}“ und wird von Claude Code gelesen.`),
      el("p", {}, "Zielpfad ansehen: ", pathLink(r.target)),
      r.existing ? el("div", { class: "notice-box" },
        el("strong", {}, `Es gab dort schon eine Datei „${r.target_relative}“. `),
        `Sie wurde in „${r.renamed_name}“ umbenannt und wird nicht mehr gelesen. `
        + "Prüfe, ob du Einträge daraus übernehmen möchtest.",
        el("ul", {},
          el("li", {}, "Neue Datei: ", pathLink(r.target)),
          el("li", {}, "Umbenannte Datei: ", pathLink(r.renamed_to)))) : null,
      el("div", { class: "modal-error" }),
      el("div", { class: "modal-actions" }, undoBtn,
        el("button", { type: "button", class: "primary", onclick: () => modal.close() }, "Fertig")),
    ].filter(Boolean));
  }
}

// ==========================================================================
// Ablageorte: Ersteinrichtung und spätere Änderung
// ==========================================================================
const needsSetup = () => Boolean(state.scan && state.scan.config && state.scan.config.needs_setup);

function ensureDraft() {
  if (state.setupDraft) return state.setupDraft;
  const cfg = state.scan.config || {};
  const roots = (cfg.project_roots && cfg.project_roots.length) ? [...cfg.project_roots] : [""];
  state.setupDraft = { roots, globalDir: cfg.global_dir || "", checks: {}, error: null, saving: false,
                       trusted: [...(cfg.trusted_servers || [])] };
  for (const p of [...roots, state.setupDraft.globalDir]) if (p) checkFolder(p);
  return state.setupDraft;
}

async function checkFolder(path) {
  if (!path || !path.trim()) return;
  try {
    const res = await api("/api/check-folder",
                          { path, trusted_servers: state.setupDraft ? state.setupDraft.trusted : [] });
    if (state.setupDraft) state.setupDraft.checks[path] = res;
  } catch (err) {
    if (state.setupDraft) state.setupDraft.checks[path] = { ok: false, message: err.message };
  }
  render();
}

async function pickFolder(initial, title, apply) {
  toast("Ordnerdialog geöffnet – falls er nicht erscheint, liegt er evtl. hinter dem Browserfenster.");
  try {
    const res = await api("/api/pick-folder", { initial, title });
    if (res.path) {
      apply(res.path);
      render();
      checkFolder(res.path);       // mit den bereits bestätigten Servern prüfen
    }
  } catch (err) {
    toast(err.message, true);
  }
}

function locationBadge(loc) {
  if (!loc || loc.kind === "local") return null;
  return el("span", { class: `loc-badge ${loc.kind}`, title: loc.label },
    loc.kind === "network" ? "🖧 " : "☁ ", loc.label);
}

// Server vertrauen: erst danach greift das Dashboard auf \\server zu
function trustBox(c) {
  const server = c.location && c.location.server;
  const d = state.setupDraft;
  return el("div", { class: "trust-box" },
    el("strong", {}, `Server „${server}“ bestätigen`),
    el("p", { class: "small" },
      "Beim Zugriff auf einen Server sendet Windows automatisch deine Anmeldeinformationen dorthin. "
      + "Bestätige nur Server deiner Firma oder deines Netzwerks, die du kennst. "
      + "Das Dashboard speichert keine Passwörter – es nutzt nur deine Windows-Anmeldung."),
    el("label", { class: "small" },
      el("input", { type: "checkbox", onchange: (ev) => {
        if (!ev.target.checked) return;
        if (!d.trusted.includes(server)) d.trusted.push(server);
        delete d.checks[c.path];
        render();
        checkFolder(c.path);
      } }),
      ` Ich kenne den Server „${server}“ und vertraue ihm`));
}

function folderCheckLine(path, kind) {
  if (!path || !path.trim()) return el("div", { class: "check muted small" }, "Noch kein Ordner gewählt.");
  const c = state.setupDraft.checks[path];
  if (!c) return el("div", { class: "check muted small" }, "Wird geprüft …");
  if (c.needs_trust) return [el("div", { class: "check small" }, locationBadge(c.location)), trustBox(c)];
  if (!c.ok) return el("div", { class: "check bad small" }, locationBadge(c.location), ` ✗ ${c.message}`);
  const extra = c.location && c.location.kind === "cloud"
    ? el("div", { class: "check muted small" },
         "Cloud-Ordner: Dateien, die nur online verfügbar sind, werden nicht heruntergeladen und übersprungen.")
    : null;
  if (c.location && c.location.kind !== "local") {
    return [el("div", { class: "check good small" }, locationBadge(c.location), " ",
               kind === "global" ? "✓ Ordner gefunden" : `✓ ${c.subfolders} Projekt${c.subfolders === 1 ? "" : "e"}`
               + (c.sample.length ? `: ${c.sample.join(", ")}${c.subfolders > c.sample.length ? " …" : ""}` : "")),
            extra];
  }
  if (kind === "global") {
    return el("div", { class: "check good small" }, c.has_settings
      ? "✓ Ordner gefunden, settings.json vorhanden"
      : "✓ Ordner gefunden (noch keine settings.json – das ist in Ordnung)");
  }
  return el("div", { class: "check good small" },
    `✓ ${c.subfolders} Projekt${c.subfolders === 1 ? "" : "e"}`
    + (c.sample.length ? `: ${c.sample.join(", ")}${c.subfolders > c.sample.length ? " …" : ""}` : ""));
}

async function saveSetup() {
  const d = state.setupDraft;
  d.error = null;
  d.saving = true;
  render();
  try {
    state.scan = await api("/api/config", {
      project_roots: d.roots.filter((r) => r.trim()), global_dir: d.globalDir,
      trusted_servers: d.trusted });
    state.setupDraft = null;
    await loadChanges();
    state.selected = "overview";
    savePrefs();
    render();
    toast(`Gespeichert – ${state.scan.projects.length} Projekte gefunden.`);
  } catch (err) {
    d.error = err.message;
    d.saving = false;
    render();
  }
}

function renderSetup() {
  const cfg = state.scan.config || {};
  const wizard = needsSetup();

  if (!cfg.editable) {
    return [
      el("div", { class: "page-head" }, el("h2", {}, "Ablageorte")),
      el("p", { class: "muted" }, "Im Demo-Modus sind die Ablageorte fest vorgegeben. "
        + "Starte das Dashboard ohne --demo, um deine eigenen Ordner zu wählen."),
      el("ul", { class: "involved" },
        cfg.project_roots.map((r) => el("li", {}, "Projekte: ", el("code", {}, r))),
        el("li", {}, "Global: ", el("code", {}, cfg.global_dir))),
    ];
  }

  const d = ensureDraft();
  const rootRow = (value, i) => el("div", { class: "folder-row" },
    el("div", { class: "folder-input" },
      el("input", { type: "text", class: "path-input", value, spellcheck: "false",
                    placeholder: "z. B. C:\\Users\\Name\\Projekte", "aria-label": `Projekt-Ordner ${i + 1}`,
                    oninput: (ev) => { d.roots[i] = ev.target.value; },
                    onchange: (ev) => checkFolder(ev.target.value) }),
      el("button", { type: "button", onclick: () => pickFolder(d.roots[i] || cfg.defaults?.project_roots?.[0] || "",
                                                               "Projekt-Ordner wählen",
                                                               (p) => { d.roots[i] = p; }) }, "Durchsuchen …"),
      d.roots.length > 1 ? el("button", { type: "button", class: "small-btn",
        title: "Diesen Ordner entfernen",
        onclick: () => { d.roots.splice(i, 1); render(); } }, "Entfernen") : null),
    folderCheckLine(value, "projects"));

  return [
    el("div", { class: "page-head" }, el("h2", {}, wizard ? "Willkommen – Ersteinrichtung" : "Ablageorte")),
    el("p", { class: "muted" }, wizard
      ? "Wähle, wo deine Projekte liegen. Jeder direkte Unterordner zählt als Projekt. "
        + "Du kannst das später jederzeit unter „Ablageorte“ ändern."
      : "Hier legst du fest, welche Ordner das Dashboard durchsucht. Nach dem Speichern wird neu gescannt."),

    el("section", { class: "section setup-card" },
      el("h3", {}, "Projekt-Ordner"),
      el("p", { class: "muted small" }, "Ein oder mehrere Ordner, in denen deine Projekte liegen."),
      d.roots.map(rootRow),
      el("button", { type: "button", class: "small-btn",
                     onclick: () => { d.roots.push(""); render(); } }, "+ Weiteren Projekt-Ordner hinzufügen")),

    el("section", { class: "section setup-card" },
      el("h3", {}, "Globaler Claude-Ordner"),
      el("p", { class: "muted small" }, "Hier liegen die globalen Settings und Anweisungen – normalerweise ",
         el("code", {}, cfg.defaults?.global_dir || "~/.claude"), "."),
      el("div", { class: "folder-row" },
        el("div", { class: "folder-input" },
          el("input", { type: "text", class: "path-input", value: d.globalDir, spellcheck: "false",
                        "aria-label": "Globaler Claude-Ordner",
                        oninput: (ev) => { d.globalDir = ev.target.value; },
                        onchange: (ev) => checkFolder(ev.target.value) }),
          el("button", { type: "button", onclick: () => pickFolder(d.globalDir, "Globalen Claude-Ordner wählen",
                                                                   (p) => { d.globalDir = p; }) }, "Durchsuchen …"),
          cfg.defaults && d.globalDir !== cfg.defaults.global_dir
            ? el("button", { type: "button", class: "small-btn",
                             onclick: () => { d.globalDir = cfg.defaults.global_dir; checkFolder(d.globalDir); } },
                 "Standard") : null),
        folderCheckLine(d.globalDir, "global"))),

    d.error ? el("div", { class: "error-box" }, d.error) : null,
    el("div", { class: "modal-actions setup-actions" },
      wizard ? null : el("button", { type: "button",
        onclick: () => { state.setupDraft = null; select("overview"); } }, "Abbrechen"),
      el("button", { type: "button", class: "primary", disabled: d.saving, onclick: saveSetup },
         d.saving ? "Wird gespeichert …" : wizard ? "Speichern und scannen" : "Speichern und neu scannen")),
    d.trusted.length ? el("p", { class: "muted small" },
      `Bestätigte Server: ${d.trusted.join(", ")} `,
      el("button", { type: "button", class: "link-btn",
                     onclick: () => { d.trusted = []; d.checks = {}; render();
                                      for (const p of [...d.roots, d.globalDir]) checkFolder(p); } },
         "Bestätigungen zurücksetzen")) : null,
    el("p", { class: "muted small" }, "Ordner auf Servern (\\\\server\\… oder Netzlaufwerke) und Cloud-Ordner "
      + "(OneDrive, SharePoint, Google Drive …) sind möglich. Das Dashboard liest sie nur mit deiner "
      + "Windows-Anmeldung und speichert keine Zugangsdaten."),
    el("p", { class: "muted small" }, "Gespeichert nur auf diesem Rechner: ", el("code", {}, cfg.config_path || "")),
  ];
}

// ==========================================================================
// Hooks, Plugins & Skills: was ist in welchem Projekt wirksam?
// ==========================================================================
// Je Projekt wird gezeigt, was dort gilt: Globales wird geerbt (blass), Eigenes
// des Projekts kommt hinzu oder überschreibt (Lokal > Projekt > Global).
function equipmentSections() {
  const items = entities();
  const g = items[0];
  const secs = {
    hooks: { title: "Hooks", hint: "Befehle, die bei bestimmten Ereignissen automatisch laufen (Ereignis · Auslöser · Befehl)" },
    plugins: { title: "Plugins", hint: "Eintrag enabledPlugins" },
    markets: { title: "Plugin-Quellen", hint: "Eintrag extraKnownMarketplaces" },
    skills: { title: "Skills" },
    agents: { title: "Agents" },
    commands: { title: "Commands" },
    mcp: { title: "MCP-Server" },
    env: { title: "Umgebungsvariablen", hint: "nur die Namen, Werte bleiben verborgen" },
  };
  for (const sec of Object.values(secs)) sec.rows = new Map();
  const put = (sec, key, id, cell) => {
    const rows = secs[sec].rows;
    if (!rows.has(key)) rows.set(key, {});
    rows.get(key)[id] = cell;
  };
  const obj = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
  const fromSettings = (st) => {
    const out = { hooks: [], plugins: [], markets: [], env: [] };
    for (const [event, groups] of Object.entries(obj(st.hooks))) {
      for (const grp of Array.isArray(groups) ? groups : []) {
        for (const h of Array.isArray(grp.hooks) ? grp.hooks : []) {
          out.hooks.push([`${event} · ${grp.matcher || "*"} · ${h.command || h.url || h.prompt || h.type || "?"}`, "✓"]);
        }
      }
    }
    for (const [name, on] of Object.entries(obj(st.enabledPlugins))) out.plugins.push([name, on ? "an" : "aus"]);
    for (const name of Object.keys(obj(st.extraKnownMarketplaces))) out.markets.push([name, "✓"]);
    for (const name of Object.keys(obj(st.env))) out.env.push([name, "gesetzt"]);
    return out;
  };
  const mdName = (m) => {
    const parts = m.relative.split("/");
    if (m.category === "skills") return parts[parts.length - 2] || m.relative;
    if (m.category === "commands") {
      return "/" + parts.slice(parts.lastIndexOf("commands") + 1).join("/").replace(/\.md$/i, "");
    }
    return parts[parts.length - 1].replace(/\.md$/i, "");
  };
  const order = { managed: 0, global: 1, project: 2, local: 3 };

  for (const e of items) {
    const isProject = e.kind === "project";
    const files = [...(isProject ? g.settings : []), ...e.settings]
      .filter((x) => x.exists).sort((a, b) => order[a.scope] - order[b.scope]);
    for (const f of files) {
      const inherited = isProject && (f.scope === "global" || f.scope === "managed");
      const data = fromSettings(f.settings || {});
      for (const sec of ["hooks", "plugins", "markets", "env"]) {
        for (const [k, v] of data[sec]) put(sec, k, e.id, { value: v, layer: LAYER[f.scope] || f.scope, inherited });
      }
    }
    const mds = [...(isProject ? g.markdown.map((m) => [m, true]) : []), ...e.markdown.map((m) => [m, false])];
    for (const [m, inherited] of mds) {
      if (!["skills", "agents", "commands"].includes(m.category)) continue;
      const k = mdName(m);
      const prev = (secs[m.category].rows.get(k) || {})[e.id];
      put(m.category, k, e.id, inherited ? { value: "✓", layer: "Global", inherited: true }
        : prev && prev.inherited ? { value: "eigene Version", layer: "Projekt", note: "überdeckt die globale Version" }
        : { value: "✓", layer: isProject ? "Projekt" : "Global" });
    }
    const mcps = [...(isProject ? g.mcp.map((m) => [m, true]) : []), ...e.mcp.map((m) => [m, false])];
    for (const [m, inherited] of mcps) {
      put("mcp", m.name, e.id, { value: m.target, layer: LAYER[m.layer] || m.layer, inherited });
    }
  }
  return Object.values(secs);
}

function renderEquipment() {
  const items = entities();
  const ref = items[0];
  const sections = equipmentSections();
  const sig = (cells, e) => (cells[e.id] ? cells[e.id].value : "–");
  const allRows = sections.flatMap((sec) => [...sec.rows].map(([k, cells]) => [k, cells, sec]));
  const differsRow = ([, cells]) => new Set(items.map((e) => sig(cells, e))).size > 1;
  const visibleRows = state.equipOnlyDiff ? allRows.filter(differsRow) : allRows;

  // Spalten: bei „Nur Unterschiede“ alles ausblenden, was genau wie Global ist;
  // danach Spalten mit identischem Inhalt (über alle Abschnitte) zusammenfassen.
  let same = [];
  let cols = items;
  if (state.equipOnlyDiff) {
    same = items.filter((e) => e !== ref && allRows.every(([, cells]) => sig(cells, e) === sig(cells, ref)));
    cols = items.filter((e) => !same.includes(e));
  }
  let groups = cols.map((e) => ({ e, members: [e] }));
  if (state.rightsGroup) {
    const map = new Map();
    groups = [];
    for (const e of cols) {
      if (e === ref) { groups.push({ e, members: [e] }); continue; }
      const id = allRows.map(([, cells]) => sig(cells, e)).join("\u0001");
      if (map.has(id)) map.get(id).members.push(e);
      else { const grp = { e, members: [e] }; map.set(id, grp); groups.push(grp); }
    }
  }

  const titleBtn = (e) => el("button", { type: "button", class: "link-btn col-title",
    title: `Detailansicht von ${e.name} öffnen`,
    onclick: () => { state.tab = "extras"; select(e.id); } }, e.name);
  const header = (sectionRows) => el("thead", {}, el("tr", {},
    el("th", { class: "sticky-col" }, ""),
    groups.map((grp) => {
      const n = state.equipOnlyDiff && grp.e !== ref
        ? sectionRows.filter(([, cells]) => sig(cells, grp.e) !== sig(cells, ref)).length : 0;
      return el("th", { class: `col-head layer-${grp.e.kind}${grp.members.length > 1 ? " grouped" : ""}` },
        grp.members.length > 1 ? [
          el("div", { class: "group-count" }, `${grp.members.length} identisch`),
          el("div", { class: "group-members" }, grp.members.map((m, i) => [i ? ", " : "", titleBtn(m)])),
        ] : titleBtn(grp.e),
        n ? el("div", { class: "diff-count" }, `${n} Abweichung${n === 1 ? "" : "en"} zu Global`) : null);
    })));

  const cell = (cells, grp) => {
    const v = cells[grp.e.id];
    const marked = state.equipOnlyDiff && grp.e !== ref && sig(cells, grp.e) !== sig(cells, ref);
    const isRef = state.equipOnlyDiff && grp.e === ref && cells[ref.id]
      && groups.some((o) => o.e !== ref && sig(cells, o.e) !== sig(cells, ref));
    return el("td", { class: marked ? "diff-cell" : isRef ? "ref-cell" : null,
                      title: marked ? `Abweichung zu Global: dort ${sig(cells, ref) === "–" ? "nicht vorhanden" : sig(cells, ref)}` : null },
      !v ? el("span", { class: "empty-cell" }, "–") : [
        el("span", { class: `equip-value${v.inherited ? " inherited" : ""}${v.value === "aus" ? " off" : ""}` }, v.value),
        el("span", { class: "via" }, v.inherited ? "von Global geerbt" : v.note || v.layer),
      ]);
  };

  const shownSections = sections
    .map((sec) => ({ sec, rows: visibleRows.filter((r) => r[2] === sec).sort((a, b) => a[0].localeCompare(b[0])) }));
  const withRows = shownSections.filter((x) => x.rows.length);
  const emptyOnes = shownSections.filter((x) => !x.rows.length).map((x) => x.sec.title);

  const toggle = (key, label, persist) => el("label", {},
    el("input", { type: "checkbox", checked: state[key],
                  onchange: (ev) => { state[key] = ev.target.checked; if (persist) savePrefs(); render(); } }),
    ` ${label}`);

  return [
    el("div", { class: "page-head" }, el("h2", {}, "Hooks, Plugins & Skills")),
    el("p", { class: "muted" }, "Was in welchem Projekt wirksam ist: Hooks, Plugins, Skills, Agents, Commands, "
      + "MCP-Server und Umgebungsvariablen. Globales gilt in jedem Projekt mit und ist blass dargestellt."),
    el("div", { class: "filters" },
      toggle("equipOnlyDiff", "Nur Unterschiede"),
      toggle("rightsGroup", "Gleiche zusammenfassen", true)),
    state.equipOnlyDiff ? el("p", { class: "diff-hint small" },
      `${visibleRows.length} Eintr${visibleRows.length === 1 ? "ag unterscheidet" : "äge unterscheiden"} sich.`,
      same.length ? ` Genau wie Global (ausgeblendet): ${same.map((e) => e.name).join(", ")}.` : "") : null,
    withRows.length ? withRows.map(({ sec, rows }) => el("section", { class: "section" },
      el("h3", {}, `${sec.title} (${rows.length})`),
      sec.hint ? el("p", { class: "muted small section-hint" }, sec.hint) : null,
      el("div", { class: "table-wrap" }, el("table", { class: "matrix equip" }, header(rows),
        el("tbody", {}, rows.map(([key, cells]) => el("tr", {},
          el("th", { class: "sticky-col rule" }, key),
          groups.map((grp) => cell(cells, grp)))))))))
      : empty(state.equipOnlyDiff ? "Keine Unterschiede – alle Projekte sind hier wie Global ausgestattet."
                                  : "Nichts eingerichtet: keine Hooks, Plugins, Skills, Agents, Commands oder MCP-Server gefunden."),
    emptyOnes.length && withRows.length ? el("p", { class: "muted small" },
      `${state.equipOnlyDiff ? "Ohne Unterschiede" : "Nichts vorhanden"}: ${emptyOnes.join(", ")}.`) : null,
  ];
}

// ==========================================================================
// Sammel-Bestätigung: derselbe Befund in mehreren Projekten
// ==========================================================================
// „Derselbe Befund“ = gleiche Art, gleiche Regel und gleiche beteiligte Einträge –
// nur der Ordner unterscheidet sich.
const findingGroupKey = (f) => JSON.stringify([f.type, f.rule_key, f.title,
  f.involved.map((i) => [i.layer, i.list, String(i.raw)]).sort()]);

let groupCache = null;
function findingGroups() {
  if (groupCache) return groupCache;
  const groups = new Map();
  for (const e of entities()) {
    for (const f of e.analysis.findings) {
      const k = findingGroupKey(f);
      if (!groups.has(k)) groups.set(k, { key: k, finding: f, items: [] });
      groups.get(k).items.push({ e, f });
    }
  }
  groupCache = groups;
  return groups;
}

// Rückfrage, bevor eine Entscheidung für mehrere Projekte auf einmal gespeichert wird
function confirmBulk(group, items, decision) {
  const modal = document.getElementById("modal");
  const verb = decision === "accepted" ? "bestätigen" : decision === "rejected" ? "ablehnen" : "wieder öffnen";
  const f = group.finding;
  const run = async (ev) => {
    ev.target.disabled = true;
    await setDecision(items.map((x) => x.f.fingerprint), decision);
    modal.close();
  };
  modal.replaceChildren(...[
    el("h2", { id: "modal-title" }, `In ${items.length} Projekt${items.length === 1 ? "" : "en"} ${verb}?`),
    el("p", {}, el("span", { class: `level ${f.level}` }, LEVEL[f.level]), " ", el("strong", {}, f.title),
       f.rule_key ? [" · ", el("code", {}, f.rule_key)] : null),
    el("p", { class: "muted" }, f.message),
    el("p", { class: "small" }, "Betrifft:"),
    el("ul", { class: "involved bulk-list" }, items.map((x) => el("li", {}, x.e.name))),
    decision === "accepted" && f.level !== "info" ? el("div", { class: "trust-box" },
      el("strong", {}, LEVEL[f.level]),
      el("p", { class: "small" }, "Dieser Befund ist kein bloßer Hinweis. Nach dem Bestätigen gilt er "
        + "in allen genannten Projekten als erledigt und zählt nicht mehr in der Ampel.")) : null,
    el("div", { class: "modal-actions" },
      el("button", { type: "button", onclick: () => modal.close() }, "Abbrechen"),
      el("button", { type: "button", class: "primary", onclick: run },
         `In ${items.length === 1 ? "diesem Projekt" : `allen ${items.length}`} ${verb}`)),
  ].filter(Boolean));
  if (!modal.open) modal.showModal();
}

// Knopf in der Befund-Kachel: „Auch in N weiteren Projekten bestätigen“
function bulkButton(f, decided) {
  if (decided) return null;
  const group = findingGroups().get(findingGroupKey(f));
  if (!group) return null;
  const open = group.items.filter((x) => !decisionOf(x.f));
  if (open.length < 2) return null;
  return el("button", { type: "button", class: "small-btn",
    title: "Derselbe Befund ist auch in anderen Projekten offen",
    onclick: () => confirmBulk(group, open, "accepted") },
    `In allen ${open.length} Projekten bestätigen …`);
}

// Seite „Alle Befunde“: jeder Befund einmal, mit allen betroffenen Projekten
function renderAllFindings() {
  const all = [...findingGroups().values()];
  const stat = (g) => ({
    open: g.items.filter((x) => !decisionOf(x.f)),
    acked: g.items.filter((x) => isAcked(x.f)),
    rejected: g.items.filter((x) => isRejected(x.f)),
  });
  const groups = all
    .map((g) => ({ g, ...stat(g) }))
    .filter((x) => (state.allShowDone || x.open.length || x.rejected.length)
                   && (!state.allOnlyMulti || x.g.items.length > 1))
    .sort((a, b) => LEVEL_ORDER[a.g.finding.level] - LEVEL_ORDER[b.g.finding.level]
                    || b.open.length - a.open.length || b.g.items.length - a.g.items.length);

  const toggle = (key, label) => el("label", {},
    el("input", { type: "checkbox", checked: state[key],
                  onchange: (ev) => { state[key] = ev.target.checked; render(); } }), ` ${label}`);

  const chipFor = (x) => {
    const d = decisionOf(x.f);
    return el("button", { type: "button", class: `proj-chip ${d || "open"}`,
      title: `${d === "accepted" ? "Bestätigt" : d === "rejected" ? "Abgelehnt" : "Offen"} – Befunde von ${x.e.name} öffnen`,
      onclick: () => { state.tab = "findings"; select(x.e.id); } },
      d === "accepted" ? "✓ " : d === "rejected" ? "✗ " : "", x.e.name);
  };

  const card = ({ g, open, acked, rejected }) => {
    const f = g.finding;
    const done = !open.length && !rejected.length;
    return el("article", { class: `finding ${f.level}${done ? " acked" : ""}` },
      el("div", { class: "finding-head" },
        el("span", { class: `level ${f.level}` }, LEVEL[f.level]),
        el("h3", {}, f.title),
        f.rule_key ? el("code", {}, f.rule_key) : null,
        el("span", { class: "grow" }),
        el("span", { class: "muted small" },
          `${g.items.length} Projekt${g.items.length === 1 ? "" : "e"} · ${open.length} offen`
          + (acked.length ? ` · ${acked.length} bestätigt` : "")
          + (rejected.length ? ` · ${rejected.length} abgelehnt` : ""))),
      el("div", {}, f.message),
      f.suggestion ? el("div", { class: "suggestion" }, "→ ", f.suggestion) : null,
      el("div", { class: "proj-chips" }, g.items.map(chipFor)),
      el("div", { class: "finding-actions" },
        open.length ? el("button", { type: "button", class: "primary",
          onclick: () => confirmBulk(g, open, "accepted") },
          open.length === 1 ? "Bestätigen …" : `In allen ${open.length} offenen bestätigen …`) : null,
        acked.length ? el("button", { type: "button", class: "small-btn",
          onclick: () => confirmBulk(g, acked, null) },
          `${acked.length} Bestätigung${acked.length === 1 ? "" : "en"} zurücknehmen …`) : null),
      open.length ? el("div", { class: "finding-foot" },
        el("button", { type: "button", class: "reject-btn",
                       onclick: () => confirmBulk(g, open, "rejected") },
           open.length === 1 ? "Ablehnen …" : `In allen ${open.length} offenen ablehnen …`)) : null);
  };

  const hiddenDone = all.length - all.filter((g) => { const x = stat(g); return x.open.length || x.rejected.length; }).length;
  return [
    el("div", { class: "page-head" }, el("h2", {}, "Alle Befunde")),
    el("p", { class: "muted" }, "Jeder Befund steht hier einmal, mit allen Projekten, in denen er vorkommt. "
      + "So bestätigst du denselben Unterschied für viele Projekte auf einmal. Vor dem Speichern wird nachgefragt."),
    el("div", { class: "filters" },
      toggle("allOnlyMulti", "Nur Befunde in mehreren Projekten"),
      toggle("allShowDone", `Auch vollständig bestätigte zeigen (${hiddenDone})`)),
    groups.length ? el("div", { class: "findings" }, groups.map(card))
                  : empty(all.length ? "Keine offenen Befunde für diese Auswahl." : "Keine Befunde."),
  ];
}

// ==========================================================================
// Rechte-Übersicht: alle Rechte und Einstellungen aller Projekte nebeneinander
// ==========================================================================
const ruleKey = (r) => (r.valid
  ? (r.specifier === null || r.specifier === undefined ? r.tool : `${r.tool}(${String(r.specifier).trim()})`)
  : String(r.raw));

// Spalten der ausgewählten Bereiche: je Settings-Datei („wie eingetragen“)
// oder je Bereich („wirksam“). Projekte ohne Settings-Datei bekommen eine
// Platzhalter-Spalte, damit jedes Projekt vergleichbar bleibt.
function rightsColumns(includeHidden = false) {
  const cols = [];
  for (const e of entities()) {
    if (!includeHidden && state.rightsHidden.has(e.id)) continue;
    if (state.rightsMode === "files") {
      const files = e.settings.filter((x) => x.exists);
      for (const s of files) {
        cols.push({ id: s.path, entity: e, title: e.name, sub: LAYER[s.scope] || s.scope, settings: s });
      }
      if (!files.length) {
        cols.push({ id: `${e.id}#leer`, entity: e, title: e.name, placeholder: true,
                    sub: e.kind === "global" ? "keine settings.json" : "keine eigene Settings-Datei" });
      }
    } else {
      cols.push({ id: e.id, entity: e, title: e.name, sub: e.kind === "global" ? "Global" : "wirksam" });
    }
  }
  return cols;
}

// Zeilen „Rechte“: Schlüssel → { Spalten-ID → Zelleninhalt }
function rightsRows(cols) {
  const rows = new Map();
  const cell = (key) => {
    if (!rows.has(key)) rows.set(key, {});
    return rows.get(key);
  };
  for (const c of cols) {
    if (c.placeholder) continue;
    if (state.rightsMode === "files") {
      const p = c.settings.permissions || {};
      for (const list of ["allow", "ask", "deny"]) {
        for (const r of p[list] || []) {
          const row = cell(ruleKey(r));
          (row[c.id] ||= []).push({ list, valid: r.valid, suggestion: r.suggestion,
                                    risk: list === "allow" ? r.risk : null });
        }
      }
    } else {
      for (const r of c.entity.analysis.rows) {
        const own = Object.keys(r.cells).some((l) => l === "project" || l === "local");
        cell(r.key)[c.id] = { effective: r.effective, inherited: c.entity.kind === "project" && !own,
                              restricted: r.restricted_by, risk: r.risk };
      }
    }
  }
  return rows;
}

// Zeilen „Weitere Einstellungen“
function settingsRows(cols) {
  const rows = new Map();
  const globalFiles = [...state.scan.global.settings, ...state.scan.managed.settings].filter((s) => s.exists);
  for (const c of cols) {
    if (c.placeholder) continue;
    let files;
    if (state.rightsMode === "files") files = [c.settings];
    // wirksam: Global, darüber Projekt, darüber Lokal, ganz oben Managed
    else if (c.entity.kind === "global") files = globalFiles;
    else files = [...state.scan.global.settings.filter((s) => s.exists),
                  ...c.entity.settings.filter((s) => s.exists && s.scope === "project"),
                  ...c.entity.settings.filter((s) => s.exists && s.scope === "local"),
                  ...state.scan.managed.settings.filter((s) => s.exists)];
    for (const s of files) {
      for (const [k, v] of otherSettings(s)) {
        if (!rows.has(k)) rows.set(k, {});
        rows.get(k)[c.id] = v;
      }
    }
  }
  return rows;
}

const cellSignature = (v) => (v === undefined ? "–" : JSON.stringify(v));

function renderRightsTool() {
  const cols = rightsColumns();
  const realCols = cols.filter((c) => !c.placeholder);
  const q = state.rightsQuery.trim().toLowerCase();

  // Alle Spalten zählen beim Vergleich mit – auch Projekte ohne eigene Settings-Datei
  // („–“): In der Ansicht „Wie eingetragen“ ist „nichts eingetragen“ ein echter
  // Unterschied, wenn Global etwas eingetragen hat.
  const sig = (cells, c) => cellSignature(cells[c.id] && (cells[c.id].effective ?? cells[c.id]));
  const keep = (key, cells) => {
    if (q && !key.toLowerCase().includes(q)) return false;
    if (!state.rightsOnlyDiff) return true;
    return new Set(cols.map((c) => sig(cells, c))).size > 1;
  };

  // Zeilen aus ALLEN Projekten bilden (auch ausgeblendeten), Zellen zeigen nur die
  // ausgewählten Spalten. So erscheinen beim direkten Vergleich auch Regeln, die in
  // keiner der gewählten Spalten stehen („–“) – „Nur Unterschiede“ blendet sie dann aus.
  const allCols = rightsColumns(true);
  const ruleRows = [...rightsRows(allCols)].filter(([k, cells]) => keep(k, cells))
    .sort(([a], [b]) => a.localeCompare(b));
  const otherRows = [...settingsRows(allCols)].filter(([k, cells]) => keep(k, cells))
    .sort(([a], [b]) => a.localeCompare(b));

  // „Nur Unterschiede“: je Tabelle Spalten ausblenden, die in DIESER Tabelle
  // genau wie die Referenz (Global) sind.
  const ref = cols.find((c) => c.entity.kind === "global" && !c.placeholder) || realCols[0] || null;
  const splitCols = (rows) => {
    if (!state.rightsOnlyDiff || !ref) return { shown: cols, same: [] };
    const same = cols.filter((c) => c !== ref && rows.every(([, cells]) => sig(cells, c) === sig(cells, ref)));
    return { shown: cols.filter((c) => !same.includes(c)), same };
  };
  // Gleiche zusammenfassen: Spalten, die in ALLEN Zeilen der Tabelle (nicht nur den
  // gerade sichtbaren) denselben Inhalt haben, werden zu einer Spalte. Global bleibt
  // als Bezug immer für sich.
  const groupCols = (split, fullRows) => {
    if (!state.rightsGroup) return { ...split, grouped: 0 };
    const groups = new Map();
    const shown = [];
    for (const c of split.shown) {
      if (c === ref) { shown.push(c); continue; }
      const id = [c.placeholder ? "leer" : c.sub, ...fullRows.map(([, cells]) => sig(cells, c))].join("\u0001");
      if (groups.has(id)) groups.get(id).members.push(c);
      else { const g = { ...c, members: [c] }; groups.set(id, g); shown.push(g); }
    }
    return { ...split, shown, grouped: split.shown.length - shown.length };
  };
  const ruleCols = groupCols(splitCols(ruleRows), [...rightsRows(allCols)]);
  const otherCols = groupCols(splitCols(otherRows), [...settingsRows(allCols)]);

  const colName = (c) => (state.rightsMode === "files" && !c.placeholder && c.sub !== c.title
    ? `${c.title} (${c.sub})` : c.title);
  const refName = ref ? colName(ref) : "Global";
  const diffHint = state.rightsOnlyDiff ? el("p", { class: "diff-hint small" },
    `${ruleRows.length} Regel${ruleRows.length === 1 ? "" : "n"} und ${otherRows.length} `
    + `Einstellung${otherRows.length === 1 ? "" : "en"} unterscheiden sich.`,
    ruleCols.same.length
      ? ` Bei den Rechten genau wie ${refName} (ausgeblendet): ${ruleCols.same.map(colName).join(", ")}.` : "",
    otherCols.same.length
      ? ` Bei den Einstellungen genau wie ${refName} (ausgeblendet): ${otherCols.same.map(colName).join(", ")}.` : "",
    el("span", { class: "diff-legend" },
      el("span", { class: "legend-swatch diff" }), ` weicht von ${refName} ab`,
      el("span", { class: "legend-swatch ref" }), ` Eintrag bei ${refName}, von dem abgewichen wird`),
  ) : null;

  // Hervorhebung bei „Nur Unterschiede“: Zellen, die von Global abweichen, bekommen
  // eine Farbfläche; die Gegenstelle bei Global einen gestrichelten Rahmen.
  // So fällt auch eine einzelne Abweichung auf, wenn die Zeile wegen anderer
  // Spalten ohnehin sichtbar bleiben muss.
  const marking = state.rightsOnlyDiff && ref;
  // Lesbarer Zellinhalt für den Tooltip (statt Rohdaten)
  const readable = (cells, c) => {
    const v = cells[c.id];
    if (v === undefined) return "nichts eingetragen";
    if (Array.isArray(v) && v.every((x) => x && x.list)) {
      return v.map((x) => (x.valid ? x.list : `${x.list} (ungültig)`)).join(", ");
    }
    if (v && typeof v === "object" && v.effective) return v.inherited ? `${v.effective} (geerbt)` : v.effective;
    const text = typeof v === "string" ? v : JSON.stringify(v);
    return text.length > 60 ? `${text.slice(0, 57)}…` : text;
  };
  const differs = (cells, c) => marking && c !== ref && sig(cells, c) !== sig(cells, ref);
  const cellAttrs = (cells, c, shownCols) => {
    if (!marking) return {};
    if (differs(cells, c)) {
      return { class: "diff-cell",
               title: `Abweichung zu ${refName}: dort ${readable(cells, ref)}, hier ${readable(cells, c)}` };
    }
    if (c === ref && sig(cells, ref) !== "–" && shownCols.some((o) => differs(cells, o))) {
      return { class: "ref-cell", title: "Eintrag in Global – mindestens eine Spalte weicht davon ab" };
    }
    return {};
  };

  const header = (shownCols, rows) => el("thead", {}, el("tr", {},
    el("th", { class: "sticky-col" }, ""),
    shownCols.map((c) => {
      const n = marking && c !== ref ? rows.filter(([, cells]) => differs(cells, c)).length : 0;
      const members = c.members && c.members.length > 1 ? c.members : null;
      const titleBtn = (m) => el("button", { type: "button", class: "link-btn col-title",
        title: `Detailansicht von ${m.title} öffnen`,
        onclick: () => { state.tab = "settings"; select(m.entity.id); } }, m.title);
      return el("th", { class: `col-head layer-${c.settings ? c.settings.scope : c.entity.kind}${c.placeholder ? " placeholder" : ""}${members ? " grouped" : ""}` },
        members ? [
          el("div", { class: "group-count" }, `${members.length} identisch`),
          el("div", { class: "group-members" }, members.map((m, i) => [i ? ", " : "", titleBtn(m)])),
        ] : titleBtn(c),
        el("div", { class: "muted small" }, c.sub),
        c.settings && !members ? pathLink(c.settings.path, { block: true }) : null,
        n ? el("div", { class: "diff-count" }, `${n} Abweichung${n === 1 ? "" : "en"} zu ${refName}`) : null);
    })));

  const ruleCell = (v) => {
    if (!v) return el("span", { class: "empty-cell" }, "–");
    if (state.rightsMode === "files") {
      return v.map((x) => x.valid ? [chip(x.list), riskBadge(x.risk)]
        : el("span", { class: "chip invalid", title: x.suggestion ? `richtig: ${x.suggestion}` : "ungültige Regel" },
             `${x.list} ⚠`));
    }
    return [
      el("span", { class: `chip ${v.effective}${v.inherited ? " inherited" : ""}`,
                   title: v.inherited ? "von Global geerbt" : "im Projekt eingetragen" }, v.effective),
      riskBadge(v.risk),
      v.restricted && v.restricted.length
        ? el("span", { class: "via" }, "durch ", v.restricted.map((x) => x.key).join(", ")) : null,
    ];
  };

  const ruleTable = el("table", { class: "matrix" }, header(ruleCols.shown, ruleRows),
    el("tbody", {}, ruleRows.map(([key, cells]) => el("tr", {},
      el("th", { class: "sticky-col rule" }, key),
      ruleCols.shown.map((c) => el("td", cellAttrs(cells, c, ruleCols.shown), ruleCell(cells[c.id])))))));

  const otherTable = el("table", { class: "matrix" }, header(otherCols.shown, otherRows),
    el("tbody", {}, otherRows.map(([key, cells]) => el("tr", {},
      el("th", { class: "sticky-col rule" }, key),
      otherCols.shown.map((c) => el("td", cellAttrs(cells, c, otherCols.shown), cells[c.id] === undefined
        ? el("span", { class: "empty-cell" }, "–") : renderValue(cells[c.id])))))));

  const modeBtn = (mode, label) => el("button", {
    type: "button", class: `seg-btn${state.rightsMode === mode ? " active" : ""}`,
    "aria-pressed": state.rightsMode === mode ? "true" : "false",
    onclick: () => { state.rightsMode = mode; render(); },
  }, label);

  const setHidden = (ids) => { state.rightsHidden = new Set(ids); savePrefs(); render(); };
  const everything = entities();
  const fileCount = (e) => e.settings.filter((s) => s.exists).length;

  return [
    el("div", { class: "page-head" }, el("h2", {}, "Rechte-Übersicht")),
    el("p", { class: "muted" },
      "Alle Rechte und Einstellungen aus Global und allen Projekten nebeneinander. "
      + "Ein Klick auf einen Projektnamen öffnet dessen Einstellungen, ein Klick auf den Pfad die Datei."),
    el("div", { class: "filters" },
      el("div", { class: "seg", role: "group", "aria-label": "Ansicht" },
        modeBtn("files", "Wie eingetragen (je Datei)"),
        modeBtn("effective", "Wirksam (je Projekt)")),
      el("label", {},
        el("input", { type: "checkbox", checked: state.rightsOnlyDiff,
                      onchange: (ev) => { state.rightsOnlyDiff = ev.target.checked; render(); } }),
        " Nur Unterschiede"),
      el("label", { title: "Projekte mit genau gleichem Inhalt in einer Spalte zeigen" },
        el("input", { type: "checkbox", checked: state.rightsGroup,
                      onchange: (ev) => { state.rightsGroup = ev.target.checked; savePrefs(); render(); } }),
        " Gleiche zusammenfassen"),
      el("input", { type: "search", class: "search", placeholder: "Regel suchen, z. B. Bash",
                    value: state.rightsQuery, "aria-label": "Regel suchen",
                    oninput: (ev) => {
                      state.rightsQuery = ev.target.value;
                      const pos = ev.target.selectionStart;
                      render();
                      const box = document.querySelector(".search");
                      if (box) { box.focus(); box.setSelectionRange(pos, pos); }
                    } }),
    ),
    el("div", { class: "col-toggles" },
      el("span", { class: "muted small" }, "Gegenüberstellen:"),
      everything.map((e) => el("label", { class: "col-toggle",
                                          title: `${fileCount(e)} Settings-Datei(en)` },
        el("input", { type: "checkbox", checked: !state.rightsHidden.has(e.id),
                      onchange: (ev) => {
                        const next = new Set(state.rightsHidden);
                        if (ev.target.checked) next.delete(e.id); else next.add(e.id);
                        setHidden(next);
                      } }),
        ` ${e.name}`, fileCount(e) ? null : el("span", { class: "muted small" }, " (ohne Settings)"))),
      el("button", { type: "button", class: "small-btn", onclick: () => setHidden([]) }, "Alle"),
      el("button", { type: "button", class: "small-btn",
                     onclick: () => setHidden(everything.map((e) => e.id)) }, "Keine"),
    ),
    !cols.length ? empty("Bitte oben mindestens ein Projekt oder Global auswählen.") : [
      diffHint,
      el("section", { class: "section" },
        el("h3", {}, `Rechte (${ruleRows.length})`),
        ruleRows.length ? el("div", { class: "table-wrap" }, ruleTable)
                        : empty(q || state.rightsOnlyDiff ? "Keine Regeln für diese Auswahl." : "Keine Rechte-Regeln eingetragen.")),
      el("section", { class: "section" },
        el("h3", {}, `Weitere Einstellungen (${otherRows.length})`),
        otherRows.length ? el("div", { class: "table-wrap" }, otherTable)
                         : empty("Keine weiteren Einstellungen für diese Auswahl.")),
      el("p", { class: "muted small" },
        state.rightsMode === "effective"
          ? "Wirksam: Regeln aus allen Ebenen zusammengeführt (deny vor ask vor allow). Blasse Markierung = von Global geerbt. "
            + "Einstellungen: Lokal überschreibt Projekt, Projekt überschreibt Global."
          : "Wie eingetragen: jede Spalte zeigt genau eine Settings-Datei. ⚠ = ungültige Regel (Tooltip zeigt die richtige Schreibweise)."),
    ],
  ];
}

// ==========================================================================
// Markdown-Vergleich (Phase 5)
// ==========================================================================
function compareFiles() {
  // Nur Markdown – Rechte/Settings vergleicht die Rechte-Übersicht strukturiert
  return entities().map((e) => {
    const md = e.markdown.map((m) => ({ ...m, kind: "md", entity: e.name, label: m.relative }));
    return { entity: e, files: md, hasMd: md.length > 0 };
  });
}

function renderMarkdownTool() {
  const groups = compareFiles();
  const files = groups.flatMap((g) => g.files);

  const select = (value, onchange) => el("select", { onchange },
    el("option", { value: "" }, "– Datei wählen –"),
    groups.map((g) => el("optgroup", { label: g.entity.name },
      g.files.map((f) => {
        const o = el("option", { value: f.path }, `${f.entity} › ${f.label}`);
        if (f.path === value) o.selected = true;
        return o;
      }),
      g.hasMd ? null : el("option", { disabled: true, value: "" },
        g.entity.kind === "global" ? "   (keine globale .md-Datei, z. B. CLAUDE.md, vorhanden)"
                                   : "   (keine .md-Datei vorhanden)"),
    )));

  const runDiff = async () => {
    if (!state.mdA || !state.mdB) { state.diff = null; render(); return; }
    try { state.diff = await api("/api/diff", { a: state.mdA, b: state.mdB }); }
    catch (err) { state.diff = null; toast(err.message, true); }
    render();
  };

  const a = files.find((m) => m.path === state.mdA);
  let result = null;
  if (state.diff && state.diff.a === state.mdA && state.diff.b === state.mdB) {
    result = el("section", { class: "section" },
      el("p", { class: "muted" },
        state.diff.added || state.diff.removed
          ? `${state.diff.removed} Zeile(n) nur in A, ${state.diff.added} Zeile(n) nur in B`
          : "Die beiden Dateien sind inhaltlich gleich."),
      renderDiff(state.diff.lines, {
        aTitle: files.find((m) => m.path === state.mdA)?.path,
        bTitle: files.find((m) => m.path === state.mdB)?.path,
      }));
  } else if (a && a.kind === "md" && !state.mdB) {
    result = el("section", { class: "section" },
      el("h3", {}, "Vorschau A"),
      el("div", { class: "preview" }, window.renderMarkdown(a.content || "")));
  }

  return [
    el("div", { class: "page-head" }, el("h2", {}, "Markdown-Vergleich")),
    el("p", { class: "muted" }, "Zwei beliebige .md-Dateien aus allen Projekten zeilenweise vergleichen, "
      + "z. B. die globale CLAUDE.md mit der eines Projekts. ",
      el("button", { type: "button", class: "link-btn", onclick: () => select("tool:rights") },
         "Rechte und Settings vergleichen → Rechte-Übersicht")),
    files.length ? el("div", { class: "compare-pickers" },
      el("label", {}, el("span", { class: "picker-label" }, "A"),
         select(state.mdA, (ev) => { state.mdA = ev.target.value; runDiff(); })),
      el("button", { type: "button", class: "small-btn", title: "A und B tauschen",
                     onclick: () => { [state.mdA, state.mdB] = [state.mdB, state.mdA]; runDiff(); } }, "⇄"),
      el("label", {}, el("span", { class: "picker-label" }, "B"),
         select(state.mdB, (ev) => { state.mdB = ev.target.value; runDiff(); })),
    ) : empty("Keine Markdown-Dateien gefunden."),
    result,
  ];
}

// Kopfzeile: Spalte 1 = Zeilennummer in A, Spalte 2 = in B, Rest = Vergleich.
// labels: { a, b, diff, aTitle, bTitle } – Tooltips zeigen z. B. den Dateinamen.
function renderDiff(lines, labels = {}) {
  const { a = "A", b = "B", diff = "Vergleich", aTitle, bTitle } = labels;
  const head = el("div", { class: "diff-line diff-head", role: "row" },
    el("span", { class: "ln", title: aTitle || null }, a),
    el("span", { class: "ln", title: bTitle || null }, b),
    el("span", { class: "diff-head-txt" }, diff));
  return el("div", { class: "diff" }, head, lines.map((l) => el("div", {
    class: `diff-line ${l.type === "+" ? "add" : l.type === "-" ? "del" : ""}`,
  },
    el("span", { class: "ln" }, l.a ?? ""),
    el("span", { class: "ln" }, l.b ?? ""),
    el("span", { class: "sign" }, l.type),
    el("span", { class: "txt" }, l.text || " "),
  )));
}

// ==========================================================================
// Korrekturen (Phase 6)
// ==========================================================================
async function openFixPreview(f) {
  const modal = document.getElementById("modal");
  modal.replaceChildren(el("p", { class: "muted" }, "Vorschau wird erstellt …"));
  if (!modal.open) modal.showModal();
  let proposal;
  try {
    proposal = await api("/api/fix/preview", { fingerprint: f.fingerprint });
  } catch (err) {
    modal.replaceChildren(
      el("h2", { id: "modal-title" }, "Korrektur nicht möglich"),
      el("div", { class: "error-box" }, err.message),
      el("div", { class: "modal-actions" },
        el("button", { type: "button", onclick: () => modal.close() }, "Schließen")));
    return;
  }

  // Dateien auf Netzlaufwerken/in der Cloud: erst nach ausdrücklicher Bestätigung schreibbar
  let sharedOk = false;
  const applyBtn = el("button", { type: "button", class: "primary", disabled: proposal.shared,
                                  onclick: (ev) => apply(ev) }, "Änderung übernehmen");
  const sharedBox = proposal.shared ? el("div", { class: "trust-box" },
    el("strong", {}, "Geteilte Datei"),
    el("p", { class: "small" },
      "Diese Datei liegt auf einem Netzlaufwerk oder in der Cloud: ",
      proposal.files.filter((x) => x.location.kind !== "local").map((x) => x.location.label).join(", "),
      ". Die Änderung gilt damit für alle, die dieses Projekt nutzen. Die Sicherungskopie liegt nur auf diesem Rechner."),
    el("label", { class: "small" },
      el("input", { type: "checkbox", onchange: (ev) => { sharedOk = ev.target.checked; applyBtn.disabled = !sharedOk; } }),
      " Ich habe verstanden, dass die Änderung auch andere betrifft")) : null;

  const apply = async (ev) => {
    ev.target.disabled = true;
    ev.target.textContent = "Wird geschrieben …";
    const confirmed = Object.fromEntries(proposal.files.map((x) => [x.path, x.after_sha]));
    try {
      const data = await api("/api/fix/apply", { fingerprint: f.fingerprint, confirmed,
                                                 confirm_shared: proposal.shared ? sharedOk : false });
      state.scan = data.scan;
      await loadChanges();
      modal.close();
      render();
      toast("Änderung gespeichert – Sicherung angelegt. Rückgängig unter „Änderungen“.");
    } catch (err) {
      modal.querySelector(".modal-error").replaceChildren(el("div", { class: "error-box" }, err.message));
      ev.target.disabled = false;
      ev.target.textContent = "Änderung übernehmen";
    }
  };

  modal.replaceChildren(...[
    el("h2", { id: "modal-title" }, "Korrektur ansehen"),
    el("p", {}, el("strong", {}, proposal.label)),
    el("p", { class: "muted" }, proposal.message),
    proposal.files.map((x) => el("section", { class: "section" },
      el("h3", {}, `${LAYER[x.scope] || x.scope}: `, pathLink(x.path), " ", locationBadge(x.location)),
      renderDiff(x.diff, { a: "Vorher", b: "Nachher", diff: "Änderung" }))),
    el("p", { class: "muted small" },
      "Vor dem Schreiben wird eine Sicherungskopie angelegt. Die Datei wird neu formatiert; "
      + "Kommentare in der Datei gehen dabei verloren."),
    sharedBox,
    el("div", { class: "modal-error" }),
    el("div", { class: "modal-actions" },
      el("button", { type: "button", onclick: () => modal.close() }, "Abbrechen"),
      applyBtn),
  ].flat(Infinity));
}

async function loadChanges() {
  try { state.changes = (await api("/api/changes")).changes || []; }
  catch (_) { state.changes = []; }
}

function renderChanges() {
  const list = [...state.changes].reverse();
  const undo = (c) => {
    const modal = document.getElementById("modal");
    const run = async (ev) => {
      ev.target.disabled = true;
      try {
        const data = await api("/api/undo", { id: c.id });
        state.scan = data.scan;
        await loadChanges();
        modal.close();
        render();
        toast("Änderung rückgängig gemacht.");
      } catch (err) {
        modal.querySelector(".modal-error").replaceChildren(el("div", { class: "error-box" }, err.message));
        ev.target.disabled = false;
      }
    };
    modal.replaceChildren(
      el("h2", { id: "modal-title" }, "Änderung rückgängig machen?"),
      el("p", {}, el("strong", {}, c.label)),
      el("p", { class: "muted" }, c.kind === "relocate"
        ? "Die Dateien werden an ihren alten Ort bzw. unter ihren alten Namen zurückgelegt:"
        : "Die Sicherungskopie wird zurückgespielt in (neu angelegte Dateien werden gelöscht):"),
      el("ul", { class: "involved" }, c.files.map((x) => el("li", {}, el("span", { class: "path" }, x.path)))),
      el("div", { class: "modal-error" }),
      el("div", { class: "modal-actions" },
        el("button", { type: "button", onclick: () => modal.close() }, "Abbrechen"),
        el("button", { type: "button", class: "primary", onclick: run }, "Rückgängig machen")),
    );
    modal.showModal();
  };
  return [
    el("div", { class: "page-head" }, el("h2", {}, "Änderungen")),
    el("p", { class: "muted" }, "Alle Korrekturen und kopierten/verschobenen Hooks, die das Dashboard geschrieben hat – mit Sicherungskopie."),
    list.length ? el("div", { class: "findings" }, list.map((c) => el("article", { class: `finding ${c.undone ? "acked" : "info"}` },
      el("div", { class: "finding-head" },
        el("h3", {}, c.label), el("span", { class: "grow" }),
        el("span", { class: "muted small" }, formatTime(c.time)),
        c.undone ? el("span", { class: "acked-label" }, `rückgängig am ${formatTime(c.undone)}`)
                 : el("button", { type: "button", onclick: () => undo(c) }, "Rückgängig")),
      el("div", { class: "muted" }, c.message),
      el("ul", { class: "involved" }, c.files.map((x) => el("li", {},
        pathLink(x.path, { exists: c.undone ? false : undefined }),
        x.moved_from ? [x.role === "renamed" ? " — umbenannt, vorher: " : " — verschoben, vorher: ",
                        el("span", { class: "path" }, x.moved_from)]
        : x.created ? " — neu angelegt (Rückgängig löscht sie wieder)"
                    : [" — Sicherung: ", pathLink(x.backup)]))),
    ))) : empty("Noch keine Änderungen."),
  ];
}

// ==========================================================================
// Bericht (Phase 7)
// ==========================================================================
function buildReport() {
  const s = state.scan;
  const out = [`# Bericht – Dashboard für Claude`, "",
    `Scan vom ${formatTime(s.scanned_at)}${s.demo ? " (Demo-Daten)" : ""}`, ""];
  out.push("| Bereich | Status | Fehler | Warnungen | Hinweise | Abgelehnt | Bestätigt |",
           "|---|---|---|---|---|---|---|");
  for (const e of entities()) {
    const c = openCounts(e);
    out.push(`| ${e.name} | ${STATUS[statusOf(e)]} | ${c.error} | ${c.warning} | ${c.info} | ${c.rejected} | ${c.acked} |`);
  }
  for (const e of entities()) {
    out.push("", `## ${e.name}`, "", `\`${e.path}\``, "");
    if (!e.analysis.findings.length) out.push("Keine Befunde.");
    for (const f of [...e.analysis.findings].sort((a, b) => LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level])) {
      const mark = isAcked(f) ? "[x]" : "[ ]";
      const note = isRejected(f) ? " *(abgelehnt)*" : "";
      out.push(`- ${mark} **${LEVEL[f.level]} – ${f.title}:**${note} ${f.message}`);
      if (f.suggestion) out.push(`  - Vorschlag: ${f.suggestion}`);
    }
    if (e.analysis.rows.length) {
      out.push("", "| Regel | Global | Projekt | Lokal | Wirksam |", "|---|---|---|---|---|");
      for (const r of e.analysis.rows) {
        const cell = (l) => (r.cells[l] || []).join(", ") || "–";
        out.push(`| \`${r.key}\` | ${cell("global")} | ${cell("project")} | ${cell("local")} | ${r.effective} |`);
      }
    }
  }
  const changes = state.changes;
  if (changes.length) {
    out.push("", "## Änderungen durch das Dashboard", "");
    for (const c of changes) {
      out.push(`- ${formatTime(c.time)}: ${c.label}${c.undone ? " (rückgängig gemacht)" : ""}`);
    }
  }
  return out.join("\n") + "\n";
}

function exportReport() {
  const blob = new Blob([buildReport()], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = el("a", { href: url, download: `claude-dashboard-bericht-${new Date().toISOString().slice(0, 10)}.md` });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast("Bericht gespeichert. Er enthält Ordnerpfade und Projektnamen – vor dem Weitergeben bitte prüfen.");
}

// ==========================================================================
// Steuerung
// ==========================================================================
function select(id) {
  state.selected = id;
  savePrefs();
  render();
  window.scrollTo(0, 0);
}

function render() {
  if (!state.scan) return;
  groupCache = null;
  const tools = { "tool:findings": renderAllFindings, "tool:rights": renderRightsTool,
                  "tool:equip": renderEquipment, "tool:hooks": renderHooksTool,
                  "tool:markdown": renderMarkdownTool,
                  "tool:changes": renderChanges, "tool:setup": renderSetup };
  // Ersteinrichtung: bis die Ablageorte gespeichert sind, nur den Einrichtungsbildschirm zeigen
  if (needsSetup()) {
    document.getElementById("sidebar").replaceChildren(
      el("div", { class: "nav-group" }, "Einrichtung"),
      el("div", { class: "nav-item", "aria-current": "true" }, el("span", { class: "dot" }), "Ablageorte wählen"));
    document.getElementById("main").replaceChildren(...[renderOutdatedBanner(), renderSetup()].flat(Infinity).filter(Boolean));
    document.getElementById("scan-time").textContent = "";
    document.getElementById("demo-badge").hidden = true;
    return;
  }
  if (state.selected !== "tool:setup") state.setupDraft = null;
  if (state.selected !== "overview" && !tools[state.selected] && !findEntity(state.selected)) {
    state.selected = "overview";
  }
  renderSidebar();
  const main = document.getElementById("main");
  let content;
  if (tools[state.selected]) content = tools[state.selected]();
  else if (state.selected === "overview") content = renderOverview();
  else content = renderDetail(findEntity(state.selected));
  main.replaceChildren(...[renderOutdatedBanner(), content].flat(Infinity).filter(Boolean));
  document.getElementById("scan-time").textContent = `Scan: ${formatTime(state.scan.scanned_at)}`;
  document.getElementById("demo-badge").hidden = !state.scan.demo;
}

async function load(rescan) {
  const button = document.getElementById("rescan");
  if (button.disabled) return;
  button.disabled = true;
  button.textContent = rescan ? "Scanne …" : "Lade …";
  try {
    state.scan = rescan ? await api("/api/rescan", {}) : await api("/api/scan");
    await loadChanges();
    if (state.diff && state.mdA && state.mdB) {
      try { state.diff = await api("/api/diff", { a: state.mdA, b: state.mdB }); } catch (_) { state.diff = null; }
    }
    render();
  } catch (err) {
    if (err instanceof TokenError) {
      document.getElementById("sidebar").replaceChildren();
      document.getElementById("main").replaceChildren(
        el("div", { class: "page-head" }, el("h2", {}, "Zugang geschützt")),
        el("div", { class: "error-box" },
          el("strong", {}, "Diese Seite braucht den Sitzungsschlüssel. "),
          "Das Dashboard ist geschützt, damit andere Programme oder Personen nicht auf deine "
          + "Projekte zugreifen können. Bitte öffne die Adresse, die beim Start im Terminal "
          + "angezeigt wird (beginnt mit http://localhost:… und enthält „#t=“). "
          + "Nach jedem Neustart gibt es einen neuen Schlüssel."));
      return;
    }
    document.getElementById("main").replaceChildren(
      el("div", { class: "error-box" }, "Scan konnte nicht geladen werden: ", err.message,
         ". Läuft „python dashboard.py“ noch? Das Dashboard beendet sich von selbst, "
         + "wenn eine Weile kein Tab mehr offen war – dann einfach neu starten."));
  } finally {
    button.disabled = false;
    button.textContent = "Neu scannen";
  }
}

function setAutoScan(on) {
  state.autoScan = on;
  savePrefs();
  clearInterval(autoTimer);
  autoTimer = on ? setInterval(() => {
    if (!document.hidden && !document.getElementById("modal").open) load(true);
  }, AUTOSCAN_MS) : null;
}

document.getElementById("rescan").addEventListener("click", () => load(true));
document.getElementById("export").addEventListener("click", exportReport);
document.getElementById("autoscan").addEventListener("change", (ev) => setAutoScan(ev.target.checked));
loadPrefs();
document.getElementById("autoscan").checked = state.autoScan;
setAutoScan(state.autoScan);
// Beim Öffnen und bei jedem Neuladen der Seite (F5, Reload-Knopf des Browsers) frisch
// scannen – sonst sähe man nach Änderungen an Dateien nur den Stand des letzten Scans.
load(true);
