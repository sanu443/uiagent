// uiagent Studio client. No framework, no build: state in `S`, one render function per region.
// Layout (ChatGPT-like): main area (Chat, Script or App Model) + one sidebar: App switcher, New chat,
// App Model, Scripts, Chats (the app's own; a Script's chats sit behind its Chats button). Chats live on the
// server (/api/apps/<id>/chats), not in the browser. Names follow GLOSSARY.md (App Model, State, Capability, Script, Parameter file …).
"use strict";

// ------------------------------------------------------------------ helpers
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = s => window.escapeHtml(String(s ?? ""));
const html = s => { const t = document.createElement("template"); t.innerHTML = s.trim(); return t.content.firstElementChild; };
const store = {
  get(k, d) { try { const v = localStorage.getItem("studio." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("studio." + k, JSON.stringify(v)); } catch { /* full */ } },
  del(k) { localStorage.removeItem("studio." + k); },
};

const ICON_PATHS = {
  chat: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2Z"/><path d="M4 19V5"/><path d="M9 7h6"/>',
  code: '<path d="m8 8-4 4 4 4"/><path d="m16 8 4 4-4 4"/><path d="m14 4-4 16"/>',
  play: '<path d="M7 4.5v15l12-7.5Z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
  send: '<path d="M12 19V5"/><path d="m5 12 7-7 7 7"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="1.5"/>',
  check: '<path d="m5 12 5 5 9-10"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.8-4M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.8 4M20 20v-4h-4"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  updown: '<path d="m7 9 5-5 5 5M7 15l5 5 5-5"/>',
  tool: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4Z"/>',
  save: '<path d="M5 3h11l3 3v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"/><path d="M7 3v5h8V3M7 21v-7h10v7"/>',
  compass: '<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5Z"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5Z"/><path d="m3 13 9 5 9-5"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
  panelL: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  hand: '<path d="M18 11V6a2 2 0 0 0-4 0v5M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8a8 8 0 0 0 16 0v-3a2 2 0 0 0-4 0"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9M17 6l3 3M15 8l2 2"/>',
  app: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  pointer: '<path d="m4 4 7 17 2.5-7.5L21 11Z"/>',
  more: '<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
};
const icon = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICON_PATHS[n] || ""}</svg>`;

function toast(text, kind = "ok") {
  const el = html(`<div class="toast ${kind}">${icon(kind === "bad" ? "x" : "check")}<span>${esc(text)}</span></div>`);
  $("#toasts").append(el);
  setTimeout(() => el.remove(), kind === "bad" ? 6000 : 2600);
}
function ago(t) {
  const s = (Date.now() - t) / 1000;
  if (s < 60) return "now"; if (s < 3600) return `${Math.floor(s / 60)}m`; if (s < 86400) return `${Math.floor(s / 3600)}h`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)}d`; return new Date(t).toLocaleDateString();
}

const api = {
  async call(method, path, body) {
    const r = await fetch(path, { method, headers: { "Content-Type": "application/json", "X-Studio": "1" },
      body: body === undefined ? undefined : JSON.stringify(body) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(data.error || r.statusText); e.status = r.status; e.data = data; throw e; }
    return data;
  },
  get: p => api.call("GET", p),
  post: (p, b = {}) => api.call("POST", p, b),
  del: p => api.call("DELETE", p),
  async stream(path, body, onEvent, signal) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Studio": "1" }, body: JSON.stringify(body), signal });
    return api.read(r, onEvent);
  },
  // the events of a long operation the engine holds (a run): GET, read until it ends (docs/api.md "Long operations")
  async follow(path, onEvent) { return api.read(await fetch(path), onEvent); },
  async read(r, onEvent) {
    if (!r.ok) { const d = await r.json().catch(() => ({})); const e = new Error(d.error || r.statusText); e.status = r.status; e.data = d; throw e; }
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        const line = chunk.split("\n").find(l => l.startsWith("data: "));
        if (line) onEvent(JSON.parse(line.slice(6)));
      }
    }
  },
};

const PROVIDERS = {
  copilot: { name: "GitHub Copilot", short: "Copilot", color: "#24292f", mark: "GH" },
  claude: { name: "Claude Code", short: "Claude", color: "#d97757", mark: "C" },
};
const STATUS_ORDER = ["verified", "described", "seen", "unverified", "pruned", "unknown"];
const AVATAR_COLORS = ["#6574f5", "#2f9e72", "#d9822b", "#b45bd6", "#2b8fd9", "#d94b6a", "#5e8c31"];
const avatarColor = id => AVATAR_COLORS[[...id].reduce((a, c) => a + c.charCodeAt(0), 0) % AVATAR_COLORS.length];
const initials = name => name.replace(/\(.*?\)/g, "").trim().split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase() || "?";

// ------------------------------------------------------------------ state
const S = {
  settings: {}, apps: [], providers: { copilot: {}, claude: {} },
  models: { copilot: store.get("models.copilot", []), claude: [] },
  tools: [],                                   // uiagent MCP tools {name, description, kind}
  appId: store.get("appId", null), summary: {}, scripts: [],
  projects: [], project: null, openProjects: new Set(),  // the app's Projects; project: the open Project page; openProjects: expanded in the sidebar
  view: "chat",                                // chat | steps (step-list Script) | script (Python Script) | model
  mode: store.get("mode", "author"),           // author (Studio) | run (the Run view for Operators: published Scripts only)
  published: [],                               // the Run view's Scripts
  chats: [], chat: null, chatId: null, pending: null,  // chats: the app's own (not a Script's); chat: the open one; pending: settings of a chat not sent yet
  msgs: [], busy: false, ctrl: null,
  openScript: null, openSteps: null, kbPage: null, filter: "", toolsOpen: false,
  closedGroups: new Set(store.get("closedGroups", [])),
};
const curApp = () => S.apps.find(a => a.id === S.appId);
const curChat = () => S.chat || S.pending;
const chatsUrl = () => `/api/apps/${S.appId}/chats`;
const scriptUrl = id => `/api/apps/${S.appId}/scripts/${encodeURIComponent(id)}`;
const scriptTitle = id => S.scripts.find(x => x.id === id)?.title || id;
const when = t => t ? ago(Date.parse(String(t).replace(" ", "T"))) : "";
const modelName = (p, id) => (S.models[p] || []).find(m => m.id === id)?.name || id;
const isRead = name => (S.tools.find(t => t.name === name) || {}).kind === "read";

// script: the Script a new chat is about; forScript: "New script" (the agent's first draft makes the Script)
// project: "New script" on a Project (the draft belongs to it)
function newPending(script = null, forScript = false, project = null) {
  const s = S.settings;
  return { id: null, provider: s.provider || "copilot", model: (s.models || {})[s.provider || "copilot"] || null,
    tools: script || forScript ? S.tools.map(t => t.name) : [...(s.tools || [])], script, forScript, project };   // Script chats act (ticket 13)
}

// ------------------------------------------------------------------ boot
async function boot() {
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") { closeModal(); closeMenu(); if (S.toolsOpen) { S.toolsOpen = false; renderComposer(); } }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && S.view === "script") { e.preventDefault(); saveScript(); }
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "o") { e.preventDefault(); newChat(); }
  });
  document.addEventListener("mousedown", e => {
    if (!e.target.closest(".menu")) closeMenu();
    if (S.toolsOpen && !e.target.closest(".tools-pop") && !e.target.closest("#toolsChip")) { S.toolsOpen = false; renderComposer(); }
  });
  try {
    const st = await api.get("/api/state");
    S.settings = st.settings; S.apps = st.apps;
    S.providers.copilot = st.providers.copilot;
    S.providers.claude = { installed: st.providers.claude.installed };
    S.tools = (await api.get("/api/tools")).tools;
  } catch (e) {
    $("#main").innerHTML = `<div class="empty"><h2>The Studio server is not reachable</h2><p>Start it with <code>py -m uiagent studio</code>.</p></div>`;
    return;
  }
  S.models.claude = [{ id: "sonnet", name: "Sonnet (latest)" }, { id: "opus", name: "Opus (latest)" }, { id: "haiku", name: "Haiku (latest)" }];
  S.engine = new EventSource("/api/engine");    // held open: an engine with a Studio window is not stopped without asking
  applyLayout();
  if (!curApp()) S.appId = S.apps[0]?.id || null;
  await selectApp(S.appId);
  await route();
  refreshClaude();
  if (S.providers.copilot.signed_in && !S.models.copilot.length) loadModels("copilot");
}

function applyLayout() {
  const app = $("#app");
  app.classList.toggle("sb-left", S.settings.sidebar === "left");
  app.classList.toggle("sb-right", S.settings.sidebar !== "left");
  app.classList.toggle("sb-collapsed", !!store.get("sbCollapsed", false));
}

// Deep links: #run (the Run view), #model, #settings, #add-app, #explore, #steps=<id> (step-list Script),
// #script=<path> (Python), #chat=<id>
async function route() {
  const h = decodeURIComponent(location.hash.slice(1));
  if (!h) return;
  const [k, v] = h.split("=");
  if (k === "run") { if (!isRunView()) setMode("run"); return; }
  if (isRunView()) setMode("author");
  if (k === "model") showModel();
  if (k === "settings") openSettings();
  if (k === "add-app") openAppModal();
  if (k === "explore") { showModel(); openExplore(); }
  if (k === "script" && v) await openScript(v);
  if (k === "steps" && v) await openSteps(v);
  if (k === "chat" && v) openChat(v);
}

async function refreshClaude() {
  try { S.providers.claude = await api.get("/api/providers/claude/status"); } catch (e) { S.providers.claude = { error: e.message }; }
  renderSidebar(); if (S.view === "chat") { renderHead(); renderComposer(); }
  if ($(".modal [data-card]")) openSettings();
}
async function loadModels(p) {
  try {
    const r = await api.get(`/api/providers/${p}/models`);
    S.models[p] = r.models; if (p === "copilot") store.set("models.copilot", r.models);
    if (S.view === "chat") renderHead();
  } catch { /* not signed in yet */ }
}
async function saveSettings(patch) {
  try { S.settings = await api.post("/api/settings", patch); } catch (e) { toast(e.message, "bad"); }
}

async function selectApp(id) {
  if (S.busy) stopChat();
  S.appId = id; store.set("appId", id);
  S.summary = {}; S.scripts = []; S.published = []; S.openScript = null; S.openSteps = null; S.kbPage = null;
  S.projects = []; S.project = null;
  S.chats = []; S.chat = null;
  S.chatId = null; S.pending = newPending(); S.msgs = []; S.view = "chat";
  render();
  if (!id) return;
  await Promise.all([loadSummary(), loadScripts(), loadChats(), loadPublished(), loadProjects()]);
  if (isRunView()) S.view = "steps";
  render();
}
async function loadSummary() { try { S.summary = await api.get(`/api/apps/${S.appId}/model`); } catch (e) { S.summary = { error: e.message }; } }
async function loadChats() { try { S.chats = (await api.get(chatsUrl())).chats; } catch { S.chats = []; } }
async function loadScripts() { try { S.scripts = (await api.get(`/api/apps/${S.appId}/scripts`)).scripts; } catch { S.scripts = []; } }
async function loadProjects() { try { S.projects = (await api.get(`/api/apps/${S.appId}/projects`)).projects; } catch { S.projects = []; } }

// ------------------------------------------------------------------ render: frame
function render() { renderSidebar(); renderMain(); }

function coverageBar(sum, cls = "coverage") {
  const c = sum?.state_status || {}, total = sum?.states || 0;
  if (!total) return `<div class="${cls}"></div>`;
  return `<div class="${cls}">${STATUS_ORDER.map(s => c[s] ? `<i style="width:${100 * c[s] / total}%;background:var(--st-${s})" title="${s}: ${c[s]}"></i>` : "").join("")}</div>`;
}

const isOpen = fl => fl.kind === "steps" ? S.view === "steps" && S.openSteps?.id === fl.id
  : S.view === "script" && S.openScript?.path === fl.path;
function renderSidebar() { return isRunView() ? renderRunSidebar() : renderSidebarStudio(); }
function renderSidebarStudio() {
  // ChatGPT-like: app switcher, New chat, then two lists (Scripts, Chats). Each Script has a Run button on hover:
  // one click runs it with its default values. App Model, Projects import, Run view and samples live in the app menu.
  const sb = $("#sidebar"), a = curApp();
  const f = S.filter.toLowerCase();
  const general = S.scripts.filter(fl => !fl.project && (!f || (fl.title + " " + fl.group).toLowerCase().includes(f)));
  const scriptRow = (fl, cls = "") => `<div class="item ${cls} ${isOpen(fl) ? "on" : ""}" ${fl.kind === "steps" ? `data-steps="${esc(fl.id)}"` : `data-script="${esc(fl.path)}"`} title="${esc(fl.title)}">
      <span class="t">${esc(fl.title)}</span>
      <button class="icon-btn run" data-quickrun="${esc(fl.kind === "steps" ? fl.id : fl.path)}" data-kind="${fl.kind}" title="Run with its default values">${icon("play")}</button></div>`;
  const scriptsHtml = general.length ? general.map(fl => scriptRow(fl)).join("")
    : `<div class="side-empty">${S.scripts.length ? "No Script matches." : "No Scripts yet."}</div>`;
  const projectsHtml = S.projects.map(p => `<div class="item ${S.view === "project" && S.project?.project.id === p.id ? "on" : ""}" data-project="${esc(p.id)}" title="${esc(p.path)}">
      <span class="t">${esc(p.name)}</span></div>
      ${S.openProjects.has(p.id) ? S.scripts.filter(x => x.project === p.id).map(fl => scriptRow(fl, "sub")).join("") : ""}`).join("");
  const chatsHtml = S.chats.length ? S.chats.map(c => `<div class="item ${S.view === "chat" && S.chatId === c.id ? "on" : ""}" data-chat="${esc(c.id)}" title="${esc(c.title)}">
      <span class="t">${esc(c.title)}</span>
      <button class="icon-btn del" data-delchat="${esc(c.id)}" title="Delete chat">${icon("trash")}</button></div>`).join("")
    : `<div class="side-empty">No chats yet.</div>`;
  const signedIn = ["copilot", "claude"].some(p => S.providers[p]?.signed_in);
  sb.innerHTML = `
    <div class="sb-top">
      <button class="app-switch" id="appSwitch" title="Switch app">
        ${a ? `<div class="app-avatar" style="background:${avatarColor(a.id)}">${esc(initials(a.name))}</div><span class="name">${esc(a.name)}</span>`
          : `<div class="app-avatar" style="background:var(--panel-3);color:var(--muted)">${icon("plus")}</div><span class="name">Add an app</span>`}
        ${icon("chevron", "chev")}</button>
      <button class="icon-btn" id="sbHide" title="Close sidebar">${icon("panelL")}</button></div>
    ${a ? `<button class="sb-row" id="newChat">${icon("edit")}New chat</button>
    <div class="sb-scroll">
      <div class="sb-section">
        <div class="sb-head">Scripts<button class="icon-btn" id="newScript" title="New Script (a chat that writes one)">${icon("plus")}</button></div>
        ${S.scripts.length > 8 ? `<div class="search">${icon("search")}<input class="input" id="scriptFilter" placeholder="Search Scripts" value="${esc(S.filter)}"></div>` : ""}
        ${scriptsHtml}
      </div>
      ${S.projects.length ? `<div class="sb-section"><div class="sb-head">Projects</div>${projectsHtml}</div>` : ""}
      <div class="sb-section">
        <div class="sb-head">Chats</div>
        ${chatsHtml}
      </div>
    </div>` : `<div class="sb-scroll"></div>`}
    <div class="sb-bottom"><button class="sb-row" id="settingsBtn" title="Sign-in and settings">${icon("gear")}Settings
      <span class="dot ${signedIn ? "ok" : "bad"}" title="${signedIn ? "An agent is signed in" : "No agent signed in"}"></span></button></div>`;
  $("#sbHide", sb).onclick = () => { store.set("sbCollapsed", true); applyLayout(); renderMain(); };
  $("#appSwitch", sb).onclick = e => a ? openAppMenu(e.currentTarget) : openAppModal();
  $("#settingsBtn", sb).onclick = () => openSettings();
  if (!a) return;
  $("#newChat", sb).onclick = () => newChat();
  $("#newScript", sb).onclick = () => newChat(null, true);
  $$("[data-project]", sb).forEach(el => el.onclick = () => {
    const id = el.dataset.project; S.openProjects.has(id) && S.project?.project.id === id ? S.openProjects.delete(id) : S.openProjects.add(id);
    openProject(id);
  });
  const ff = $("#scriptFilter", sb);
  if (ff) ff.oninput = () => { S.filter = ff.value; const pos = ff.selectionStart; renderSidebar(); const n = $("#scriptFilter"); n.focus(); n.setSelectionRange(pos, pos); };
  $$("[data-quickrun]", sb).forEach(b => b.onclick = e => { e.stopPropagation(); quickRun(b.dataset.kind, b.dataset.quickrun); });
  $$("[data-script]", sb).forEach(el => el.onclick = () => openScript(el.dataset.script));
  $$("[data-steps]", sb).forEach(el => el.onclick = () => openSteps(el.dataset.steps));
  $$("[data-chat]", sb).forEach(el => el.onclick = e => {
    if (e.target.closest("[data-delchat]")) return deleteChat(el.dataset.chat);
    openChat(el.dataset.chat);
  });
}

// One click on a Script's Run button: run it with its default values. Only when the values can't run or a step is
// marked dangerous does the usual confirmation open, because then the user has to decide.
async function quickRun(kind, id) {
  if (kind !== "steps") { await openScript(id); if (S.view === "script") runScript(); return; }
  if (!(S.view === "steps" && S.openSteps?.id === id)) await openSteps(id);   // the open page keeps its Project and values
  const f = S.openSteps; if (!f || f.id !== id || S.view !== "steps" || f.running) return;
  let pre;
  try { pre = await api.post(`${scriptUrl(f.id)}/preview`, { values: f.values, set: f.set, project: f.project || undefined }); }
  catch (e) { return toast(e.message, "bad"); }
  if (Object.keys(pre.errors || {}).length || pre.danger.length) return openRunConfirm(f, f.values, f.set);
  runSteps(f, { values: pre.values, set: f.set, project: f.project || undefined });
}

// ---- floating menus
function openMenu(anchor, inner, align = "left") {
  closeMenu();
  const m = html(`<div class="menu">${inner}</div>`);
  document.body.append(m);
  const r = anchor.getBoundingClientRect(), w = m.offsetWidth;
  m.style.top = Math.min(r.bottom + 6, innerHeight - m.offsetHeight - 8) + "px";
  m.style.left = Math.max(8, Math.min(align === "right" ? r.right - w : r.left, innerWidth - w - 8)) + "px";
  return m;
}
function closeMenu() { $$(".menu").forEach(m => m.remove()); }

function openAppMenu(anchor) {
  const m = openMenu(anchor, `<div class="label">Apps</div>
    ${S.apps.map(a => `<div class="mi" data-app="${esc(a.id)}"><div class="app-avatar" style="background:${avatarColor(a.id)};width:24px;height:24px;font-size:10px">${esc(initials(a.name))}</div>
      <div class="meta"><div>${esc(a.name)}</div><div class="sub">${esc(a.process || a.exe || "")}</div></div>${a.id === S.appId ? `<span class="check">${icon("check")}</span>` : ""}</div>`).join("")}
    <div class="sep"></div>
    <div class="mi" data-act="model">${icon("book")}App Model</div>
    <div class="mi" data-act="project">${icon("folder")}Import a Project…</div>
    <div class="mi" data-act="edit">${icon("gear")}App settings…</div>
    <div class="mi" data-act="add">${icon("plus")}Add an app…</div>
    <div class="mi" data-act="run">${icon("play")}Run view (published Scripts only)</div>
    <div class="mi" data-act="import">${icon("plus")}Import a Script…</div>
    ${S.apps.some(a => a.id === "eclipse-sample") ? "" : `<div class="mi" data-act="sample">${icon("layers")}Load the Eclipse sample</div>`}`);
  $$("[data-app]", m).forEach(el => el.onclick = () => { closeMenu(); if (el.dataset.app !== S.appId) selectApp(el.dataset.app); });
  $$("[data-act]", m).forEach(el => el.onclick = () => {
    closeMenu();
    ({ model: showModel, project: openProjectModal, edit: () => openAppModal(curApp()), add: () => openAppModal(), sample: addSample, run: () => setMode("run"), import: importScript })[el.dataset.act]();
  });
}

function renderMain() {
  const m = $("#main");
  if (!S.appId) { m.innerHTML = `${headBar("")}${onboardingHtml()}`; bindHead(); bindOnboarding(m); return; }
  if (isRunView()) {
    if (S.view === "steps" && S.openSteps) return renderStepsView();
    m.innerHTML = `${headBar(`${icon("play")}<h2>Run</h2>`)}<div class="view"><div class="empty"><p>${S.published.length ? "Pick a Script on the side." : "No published Scripts yet: an Author publishes them from Studio."}</p></div></div>`;
    return bindHead();
  }
  if (S.view === "script") return renderScriptView();
  if (S.view === "steps") return renderStepsView();
  if (S.view === "model") return renderModel();
  if (S.view === "project") return renderProjectView();
  m.innerHTML = `<div class="main-head" id="head"></div><div class="view" id="view"></div>`;
  renderHead(); renderChatView();
}
const showSidebarBtn = () => $("#app").classList.contains("sb-collapsed") ? `<button class="icon-btn" id="sbShow" title="Show sidebar">${icon(S.settings.sidebar === "left" ? "panelL" : "panel")}</button>` : "";
function headBar(inner, cls = "") {
  return `<div class="main-head ${cls}">${S.settings.sidebar === "left" ? showSidebarBtn() : ""}${inner}<div class="right" id="headRight">${S.settings.sidebar !== "left" ? showSidebarBtn() : ""}</div></div>`;
}
function bindHead() { const b = $("#sbShow"); if (b) b.onclick = () => { store.set("sbCollapsed", false); applyLayout(); renderMain(); renderSidebar(); }; }

function onboardingHtml() {
  return `<div class="empty">
    ${icon("app", "big")}
    <h2>Automate a Windows app, one verified step at a time</h2>
    <p>Add the app you want to automate. Studio keeps its App Model, lets you chat with GitHub Copilot or Claude
       about it through the uiagent MCP server, and turns the answers into Scripts: Python files that run with no LLM.</p>
    <div class="btn-row" style="justify-content:center">
      <button class="btn primary" id="obAdd">${icon("plus")}Add an app</button>
      <button class="btn" id="obSample">${icon("layers")}Load the Eclipse sample</button>
    </div>
    ${pipelineHtml()}
  </div>`;
}
function bindOnboarding(m) { $("#obAdd", m).onclick = () => openAppModal(); $("#obSample", m).onclick = addSample; }
function pipelineHtml() {
  return `<div class="pipeline">
    <div><b>Seed</b>Your docs become the app index.<br><em>unverified</em></div>
    <div><b>Survey</b>Menus and safe dialogs, read-only. No LLM.<br><em>seen</em></div>
    <div><b>Triage · Describe</b>One call per Episode writes Screen cards.<br><em>described</em></div>
    <div><b>Practice</b>Capabilities run in a Sandbox.<br><em>verified</em></div>
    <div><b>Script</b>You chat; the agent composes Capabilities into a Script.</div>
  </div>`;
}
// Script exchange (studio/exchange.py): a raw zip body; an unknown app or Project is asked for (409), then sent again.
function importScript() {
  const f = Object.assign(document.createElement("input"), { type: "file", accept: ".zip" });
  f.onchange = async () => {
    if (!f.files[0]) return;
    const body = await f.files[0].arrayBuffer(), q = new URLSearchParams();
    for (;;) {
      const r = await fetch(`/api/scripts/import?${q}`, { method: "POST", headers: { "X-Studio": "1", "Content-Type": "application/zip" }, body });
      const d = await r.json().catch(() => ({}));
      if (r.status === 409 && (d.needs_app || d.needs_project)) {
        const path = prompt(d.error, d.needs_project ? d.needs_project.path || "" : "");
        if (!path) return;
        q.set(d.needs_app ? "app_path" : "project_path", path.trim().replace(/^"|"$/g, ""));
        continue;
      }
      if (!r.ok) return toast(d.error || r.statusText, "bad");
      S.apps = (await api.get("/api/state")).apps;
      if (d.app !== S.appId) await selectApp(d.app); else await Promise.all([loadScripts(), loadPublished(), loadProjects()]);
      toast(`Imported ${d.title}` + (d.not_verified_on_version ? ` (not verified on this version: made on ${d.not_verified_on_version.exported_on})` : ""));
      return openSteps(d.script);
    }
  };
  f.click();
}
async function addSample() {
  try { const a = await api.post("/api/apps/sample"); S.apps = (await api.get("/api/state")).apps; await selectApp(a.id); toast("Eclipse sample added"); }
  catch (e) { toast(e.message, "bad"); }
}

// ------------------------------------------------------------------ chats
// Chats are saved by the server with their whole transcript; opening one loads it, sending goes on from it.
async function openChat(id) {
  if (S.busy) stopChat();
  let c;
  try { c = await api.get(`${chatsUrl()}/${encodeURIComponent(id)}`); } catch (e) { return toast(e.message, "bad"); }
  S.msgs = (c.messages || []).map(m => ({ ...m, done: true })); delete c.messages;
  S.chat = c; S.chatId = id; S.pending = null; S.view = "chat"; S.toolsOpen = false;
  renderSidebar(); renderMain();
}
function newChat(script = null, forScript = false, project = null) {
  if (!S.appId) return;
  if (S.busy) stopChat();
  S.chat = null; S.chatId = null; S.pending = newPending(script, forScript, project); S.msgs = []; S.view = "chat"; S.toolsOpen = false;
  renderSidebar(); renderMain();
  setTimeout(() => $("#prompt")?.focus(), 0);
}
async function deleteChat(id) {
  const c = S.chats.find(x => x.id === id);
  if (!c || !confirm(`Delete the chat "${c.title}"?`)) return;
  try { await api.del(`${chatsUrl()}/${encodeURIComponent(id)}`); } catch (e) { return toast(e.message, "bad"); }
  S.chats = S.chats.filter(x => x.id !== id);
  if (S.chatId === id) newChat(); else renderSidebar();
}
function updateChatCfg(patch) {
  const c = curChat(); Object.assign(c, patch);
  if (c.id) api.post(`${chatsUrl()}/${encodeURIComponent(c.id)}`, patch).catch(e => toast(e.message, "bad"));
}

// ------------------------------------------------------------------ chat view
function renderHead() {
  const h = $("#head"); if (!h) return;
  const c = curChat(), info = PROVIDERS[c.provider];
  h.outerHTML = headBar(`<button class="model-btn" id="modelBtn" title="Provider and model">${info.short}<span class="sub">${esc(c.model ? modelName(c.provider, c.model) : "default model")}</span>${icon("chevron", "chev")}</button>
    ${c.script ? `<button class="btn ghost sm" id="chatScript" title="Open the Script this chat is about">${icon("code")}${esc(scriptTitle(c.script))}</button>` : ""}`).replace('class="main-head ', 'id="head" class="main-head ');
  bindHead();
  $("#modelBtn").onclick = e => openModelMenu(e.currentTarget);
  const cs = $("#chatScript"); if (cs) cs.onclick = () => openSteps(c.script);
}

function openModelMenu(anchor) {
  const c = curChat();
  const section = p => {
    const st = S.providers[p] || {}, models = S.models[p] || [];
    return `<div class="label">${PROVIDERS[p].name} ${st.signed_in ? "" : st.signed_in === false ? "· not signed in" : ""}</div>
      <div class="mi" data-p="${p}" data-m=""><div class="meta"><div>Default model</div></div>${c.provider === p && !c.model ? `<span class="check">${icon("check")}</span>` : ""}</div>
      ${models.map(m => `<div class="mi" data-p="${p}" data-m="${esc(m.id)}"><div class="meta"><div>${esc(m.name)}</div>${m.note ? `<div class="sub">${esc(m.note)}</div>` : ""}</div>${c.provider === p && c.model === m.id ? `<span class="check">${icon("check")}</span>` : ""}</div>`).join("")}
      ${p === "copilot" && !models.length && st.signed_in ? `<div class="mi" data-load="1">${icon("refresh")}Load the models your plan allows</div>` : ""}`;
  };
  const m = openMenu(anchor, `${section("copilot")}<div class="sep"></div>${section("claude")}<div class="sep"></div><div class="mi" data-sign="1">${icon("key")}Sign-in and providers…</div>`);
  $$("[data-p]", m).forEach(el => el.onclick = async () => {
    closeMenu();
    const p = el.dataset.p, model = el.dataset.m || null;
    updateChatCfg({ provider: p, model });
    await saveSettings({ provider: p, models: { [p]: model } });
    if (p === "copilot" && S.providers.copilot.signed_in && !S.models.copilot.length) loadModels("copilot");
    renderHead(); renderComposer();
  });
  const ld = $("[data-load]", m); if (ld) ld.onclick = () => { closeMenu(); loadModels("copilot").then(() => toast("Copilot models loaded")); };
  $("[data-sign]", m).onclick = () => { closeMenu(); openSettings(); };
}

function renderChatView() {
  const v = $("#view"), cc = curChat();
  if (!S.msgs.length && (cc.script || cc.forScript)) {
    v.innerHTML = `<div class="chat"><div class="welcome">
        <h1>${cc.script ? `A chat about ${esc(scriptTitle(cc.script))}` : "Describe the workflow"}</h1>
        <p class="lead">${cc.script ? "Ask about the Script or say what to change. Each change the agent makes is saved as a new draft." : "Say in plain words what should happen and which values should change each time. The agent fills in the obvious steps and writes the Script; it appears as a draft."}</p>
        <div class="composer-wrap" id="composerWrap"></div>
      </div></div>`;
  } else if (!S.msgs.length) {
    v.innerHTML = `<div class="chat"><div class="welcome">
        <h1>What should we automate in ${esc(curApp().name)}?</h1>
        <div class="composer-wrap" id="composerWrap"></div>
      </div></div>`;
  } else {
    v.innerHTML = `<div class="chat"><div class="messages" id="messages"></div><div class="composer-wrap" id="composerWrap"></div></div>`;
    renderMessages();
  }
  renderComposer();
}

function renderMessages() {
  const box = $("#messages"); if (!box) return;
  CODE.length = 0;
  box.innerHTML = S.msgs.map((m, i) => msgHtml(m, i)).join("");
  bindMessageActions(box);
  box.scrollTop = box.scrollHeight;
}

let rafPending = false;
function renderLastMessage() {
  if (rafPending) return; rafPending = true;
  requestAnimationFrame(() => {
    rafPending = false;
    if (!$("#messages")) { renderChatView(); return; }
    const box = $("#messages");
    const i = S.msgs.length - 1;
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
    const old = box.querySelector(`[data-msg="${i}"]`);
    const el = html(msgHtml(S.msgs[i], i));
    old ? old.replaceWith(el) : box.append(el);
    bindMessageActions(el);
    if (nearBottom) box.scrollTop = box.scrollHeight;
  });
}

const CODE = []; // code blocks of the rendered chat, by data-cid
function msgHtml(m, i) {
  if (m.role === "user") return `<div class="msg user" data-msg="${i}"><div class="bubble">${esc(m.text)}</div></div>`;
  const info = PROVIDERS[m.provider] || PROVIDERS.copilot;
  const parts = (m.parts || []).map(p => {
    if (p.t === "text") return `<div class="prose">${window.renderMarkdown(p.text, { code: codeBlockHtml })}</div>`;
    if (p.t === "thought") return `<details class="thought"><summary>${icon("spark")}Thinking</summary><div>${esc(p.text)}</div></details>`;
    if (p.t === "tool") return toolHtml(p);
    if (p.t === "error") return `<div class="err">${esc(p.text)}</div>`;
    if (p.t === "explore") return planHtml(p.job);           // an Exploration plan waiting for Start (ticket 11)
    if (p.t === "approval") return approvalHtml(p.request);  // an action waiting for the user's OK (ticket 13)
    return "";
  }).join("");
  const live = !m.done, st = m.stats || {};
  const nTools = (m.parts || []).filter(p => p.t === "tool").length;
  const stats = m.done ? [st.seconds && `${st.seconds} s`, st.turns && `${st.turns} turns`, st.cost_usd && `$${(+st.cost_usd).toFixed(3)}`, nTools && `${nTools} tool calls`].filter(Boolean).join(" · ") : "";
  return `<div class="msg assistant" data-msg="${i}">
    <div class="who"><span class="dot ${live ? "busy" : "ok"}"></span><b>${info.short}</b>${m.model ? `<span>${esc(modelName(m.provider, m.model))}</span>` : ""}${m.status && live ? `<span>· ${esc(m.status)}</span>` : ""}</div>
    ${parts}${live && !(m.parts || []).length ? `<div class="prose"><p class="cursor"></p></div>` : ""}
    ${m.script ? `<button class="btn sm" data-openscript="${esc(m.script.id)}">${icon("code")}Open the Script${m.script.revision ? ` (draft ${m.script.revision})` : ""}</button>` : ""}
    ${stats ? `<div class="stats">${esc(stats)}</div>` : ""}
  </div>`;
}

function toolHtml(p) {
  const name = String(p.name || "tool").replace(/^mcp__\w+__/, "").replace(/^uiagent[-/]/, "");
  let arg = "";
  try { const o = JSON.parse(p.input || "{}"); arg = Object.entries(o).slice(0, 3).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(" "); }
  catch { arg = String(p.input || "").slice(0, 120); }
  const blocked = p.status === "failed" && /permission|denied|rejected|not run because|haven't granted/i.test(p.output || "");
  const state = p.status === "running" ? `<span class="dot busy"></span>running` : blocked ? `${icon("hand")}not allowed in this chat` : p.status === "failed" ? `<span class="dot bad"></span>failed` : `<span class="dot ok"></span>done`;
  return `<details class="tool ${p.status}"><summary>${icon(isRead(name) ? "eye" : name.startsWith("ui_") ? "pointer" : "tool")}<b>${esc(name)}</b><span class="arg">${esc(arg)}</span><span class="state">${state}</span></summary>
    <div class="io">${p.input ? `<label>Input</label><pre>${esc(p.input)}</pre>` : ""}${p.output ? `<label>Output</label><pre>${esc(p.output)}</pre>` : ""}</div></details>`;
}

function parseScriptHeader(code) {
  const m = String(code).match(/^\s*#\s*uiagent-script:\s*(\{.*\})\s*$/m);
  if (!m) return null;
  try { return JSON.parse(m[1]); } catch { return null; }
}
const scriptSteps = code => [...String(code).matchAll(/with\s+step\(\s*(["'])(.*?)\1/g)].map(x => x[2]);

function codeBlockHtml(code, lang, idx, open) {
  const cid = CODE.push({ code, lang }) - 1;
  if (lang === "uiagent-script") {  // the agent's Script hand-over: saved as a draft by the server, JSON behind a click
    let title = ""; try { title = JSON.parse(code).title || ""; } catch { /* shown as is */ }
    return `<details class="codeblock scriptblock"><summary>${icon("code")}<span>Script draft${title ? ": " + esc(title) : ""}</span><span class="hint">show JSON</span></summary><pre><code>${esc(code)}</code></pre></details>`;
  }
  const py = lang === "python" || lang === "py";
  const meta = py ? parseScriptHeader(code) : null;
  const acts = `<button class="btn ghost sm" data-copy="${cid}">${icon("copy")}Copy</button>` +
    (meta && !open ? `<button class="btn sm primary" data-savescript="${cid}">${icon("save")}Save as Script</button>` : "");
  return `<div class="codeblock"><div class="bar"><span class="lang">${meta ? "Script" : esc(lang || "text")}</span>${meta ? `<span class="scripttitle">${esc(meta.title || "")}</span>` : ""}<div class="acts">${acts}</div></div>
    <pre><code>${py ? hlPy(code) : esc(code)}</code></pre></div>`;
}

function hlPy(code) {
  const KW = /^(False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)$/;
  const re = /(#[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]\w*)(?=\s*\()|([A-Za-z_]\w*)/g;
  let out = "", last = 0, m;
  while ((m = re.exec(code))) {
    out += esc(code.slice(last, m.index)); last = re.lastIndex;
    if (m[1]) out += `<span class="tok-c">${esc(m[1])}</span>`;
    else if (m[2]) out += `<span class="tok-s">${esc(m[2])}</span>`;
    else if (m[3]) out += `<span class="tok-n">${m[3]}</span>`;
    else if (m[4]) out += KW.test(m[4]) ? `<span class="tok-k">${m[4]}</span>` : `<span class="tok-f">${m[4]}</span>`;
    else out += KW.test(m[5]) ? `<span class="tok-k">${m[5]}</span>` : m[5];
  }
  return out + esc(code.slice(last));
}

function bindMessageActions(root) {
  $$("[data-copy]", root).forEach(b => b.onclick = () => { navigator.clipboard.writeText(CODE[b.dataset.copy].code); toast("Copied"); });
  $$("[data-savescript]", root).forEach(b => b.onclick = () => openSaveScript(CODE[b.dataset.savescript].code));
  $$("[data-openscript]", root).forEach(b => b.onclick = () => openSteps(b.dataset.openscript));
  $$("a.doc-link", root).forEach(a => a.onclick = () => { S.kbPage = a.dataset.path.replace(/^\.?\//, ""); showModel(); });
  bindAgentWork(root);
}

// ---- composer with the tool picker
function renderComposer() {
  const w = $("#composerWrap"); if (!w) return;
  const c = curChat(), st = S.providers[c.provider] || {};
  const prev = $("#prompt")?.value || "";
  const nAct = c.tools.filter(t => (S.tools.find(x => x.name === t) || {}).kind === "act").length;
  let banner = "";
  if (st.installed === false) banner = `<div class="banner">${icon("x")}<span>${PROVIDERS[c.provider].name} is not installed on this PC. ${esc(st.detail || "")}</span></div>`;
  else if (st.signed_in === false) banner = `<div class="banner">${icon("key")}<span>${PROVIDERS[c.provider].name} is not signed in.</span><button class="btn sm primary" id="bannerSignin">Sign in</button></div>`;
  w.innerHTML = `${banner}<div class="composer">
      ${S.toolsOpen ? toolsPopHtml(c) : ""}
      <textarea id="prompt" rows="1" placeholder="Ask anything, or describe what to automate">${esc(prev)}</textarea>
      <div class="row">
        <button class="chip ${S.toolsOpen ? "on" : ""} ${nAct ? "warn" : ""}" id="toolsChip" title="uiagent tools the agent may use in this chat">${icon("tool")}${nAct ? "Can act on the app" : "Read-only"}</button>
        <button class="send ${S.busy ? "stop" : ""}" id="sendBtn" title="${S.busy ? "Stop" : "Send (Enter)"}">${icon(S.busy ? "stop" : "send")}</button>
      </div>
    </div>
    ${nAct ? `<div class="hint-line">This chat may act on the live app. Scripts still run only when you press Run.</div>` : ""}`;
  const t = $("#prompt");
  t.oninput = () => autoGrow(t); autoGrow(t);
  t.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } };
  $("#sendBtn").onclick = () => S.busy ? stopChat() : sendChat();
  $("#toolsChip").onclick = () => { S.toolsOpen = !S.toolsOpen; renderComposer(); };
  const bs = $("#bannerSignin"); if (bs) bs.onclick = () => openSettings();
  if (S.toolsOpen) bindToolsPop(c);
}
const autoGrow = t => { t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 260) + "px"; };

function toolsPopHtml(c) {
  const sel = new Set(c.tools);
  const opt = t => `<label class="tool-opt"><input type="checkbox" data-tool="${esc(t.name)}" ${sel.has(t.name) ? "checked" : ""}><b>${esc(t.name)}</b><span>${esc((t.description || "").split(/(?<=\.)\s/)[0])}</span></label>`;
  const read = S.tools.filter(t => t.kind === "read"), act = S.tools.filter(t => t.kind === "act"), learn = S.tools.filter(t => t.kind === "learn");
  const preset = sel.size === 0 ? "none" : sel.size === S.tools.length ? "all" : read.every(t => sel.has(t.name)) && sel.size === read.length ? "read" : "custom";
  return `<div class="tools-pop">
    <div class="top"><b>Tools for this chat</b>
      <div class="seg">${[["none", "None"], ["read", "Read only"], ["all", "Read and act"]].map(([k, l]) => `<button data-preset="${k}" class="${preset === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
    <div class="grp">${icon("eye")}Start the app, read it and the App Model</div>${read.map(opt).join("")}
    ${learn.length ? `<div class="grp">${icon("book")}Write what it learned into the App Model</div>${learn.map(opt).join("")}` : ""}
    <div class="grp">${icon("pointer")}Act on the live app <span class="badge act">changes the app</span></div>${act.map(opt).join("")}
    <div class="grp">${icon("eye")}Where it works</div><label class="tool-opt"><input type="checkbox" id="chatBackground" ${c.background ? "checked" : ""}><b>In the background</b><span>The agent starts and drives the app on a hidden desktop, never on your screen.</span></label>
    <div class="foot">The App Model files are always readable. No shell, no file writes.
      <button class="btn sm" id="toolsDefault">Use for new chats</button></div>
  </div>`;
}
function bindToolsPop(c) {
  $("#chatBackground").onchange = e => { updateChatCfg({ background: e.target.checked }); renderComposer(); };
  const apply = tools => { updateChatCfg({ tools }); renderComposer(); };
  $$("[data-tool]").forEach(cb => cb.onchange = () => apply($$("[data-tool]").filter(x => x.checked).map(x => x.dataset.tool)));
  $$("[data-preset]").forEach(b => b.onclick = () => apply(
    b.dataset.preset === "none" ? [] : b.dataset.preset === "all" ? S.tools.map(t => t.name) : S.tools.filter(t => t.kind === "read").map(t => t.name)));
  $("#toolsDefault").onclick = async () => { await saveSettings({ tools: curChat().tools }); toast("New chats start with these tools"); };
}

// auto: the text of a failure the server holds for this chat (repair.py); the request sends an empty message for it
async function sendChat(auto) {
  const t = $("#prompt"), text = typeof auto === "string" ? auto : t.value.trim();
  if (!text || S.busy) return;
  let chat = curChat();
  if (!chat.id) {  // the first message creates the chat on disk
    try { chat = await api.post(chatsUrl(), { provider: chat.provider, model: chat.model, tools: chat.tools, script: chat.script || null, project: chat.project || null, background: !!chat.background }); }
    catch (e) { return toast(e.message, "bad"); }
    delete chat.messages; chat.title = text.replace(/\s+/g, " ").slice(0, 48); chat.forScript = S.pending?.forScript;
    S.chat = chat; S.chatId = chat.id; S.pending = null;
    if (!chat.script) S.chats.unshift(chat);
  }
  S.msgs.push({ role: "user", text, done: true });
  const m = { role: "assistant", provider: chat.provider, model: chat.model, parts: [], done: false, status: "" };
  S.msgs.push(m);
  t.value = "";
  S.busy = true; S.ctrl = new AbortController(); S.toolsOpen = false;
  renderSidebar(); renderChatView();
  const tools = {};
  let made = null;
  const add = (type, s) => { const last = m.parts[m.parts.length - 1]; if (last && last.t === type) last.text += s; else m.parts.push({ t: type, text: s }); };
  try {
    await api.stream(`/api/apps/${S.appId}/chat`, { chat_id: chat.id, provider: chat.provider, model: chat.model, tools: chat.tools, message: typeof auto === "string" ? "" : text }, ev => {
      if (ev.type === "text") { add("text", ev.text); m.status = ""; }
      else if (ev.type === "thought") { add("thought", ev.text); m.status = "thinking"; }
      else if (ev.type === "tool") {
        let part = tools[ev.id];
        if (!part) { part = tools[ev.id] = { t: "tool", id: ev.id, name: ev.name, input: ev.input, status: ev.status }; m.parts.push(part); }
        for (const [k, v] of Object.entries(ev)) if (v != null && k !== "type") part[k] = v;
        part.t = "tool";
        m.status = ev.status === "running" ? `calling ${String(ev.name).replace(/^mcp__\w+__/, "")}` : "";
      }
      else if (ev.type === "status") m.status = ev.text;
      else if (ev.type === "session") { if (ev.models?.length) { S.models[chat.provider] = ev.models; if (chat.provider === "copilot") store.set("models.copilot", ev.models); } }
      else if (ev.type === "mcp") { const bad = (ev.servers || []).filter(s => s.status !== "connected"); if (bad.length) m.parts.push({ t: "error", text: `uiagent MCP server: ${bad.map(s => s.status).join(", ")}` }); if (ev.model) m.model = ev.model; }
      else if (ev.type === "script") { made = ev; m.script = { id: ev.id, revision: ev.revision }; }
      else if (ev.type === "script_error") m.parts.push({ t: "error", text: `The Script in this answer was not saved: ${ev.error}` });
      else if (ev.type === "explore") m.parts.push({ t: "explore", job: ev.job });
      else if (ev.type === "explore_error") m.parts.push({ t: "error", text: `The Exploration plan was not started: ${ev.error}` });
      else if (ev.type === "approval") m.parts.push({ t: "approval", request: ev.request });
      else if (ev.type === "error") m.parts.push({ t: "error", text: ev.text });
      else if (ev.type === "done") m.stats = ev.stats || {};
      renderLastMessage();
    }, S.ctrl.signal);
  } catch (e) { if (e.name !== "AbortError") m.parts.push({ t: "error", text: e.message }); }
  m.done = true; S.busy = false;
  for (const part of Object.values(tools)) if (part.status === "running") part.status = "done";
  if (made) {  // the chat now belongs to that Script: it leaves the sidebar's Chats and shows under the Script
    await loadScripts();
    if (made.created) { chat.script = made.id; S.chats = S.chats.filter(x => x.id !== chat.id); }
    toast(made.created ? `Script draft "${made.title}" saved` : `Draft ${made.revision} of "${made.title}" saved`);
  }
  await loadChats();
  renderSidebar();
  if (S.chatId === chat.id) { renderHead(); renderLastMessage(); renderComposer(); }
  if (/not signed in|login|authenticat|unauthori/i.test(JSON.stringify(m.parts.filter(x => x.t === "error")))) {
    S.providers[chat.provider] = { ...S.providers[chat.provider], signed_in: false }; renderSidebar(); renderComposer();
  }
}
function stopChat() {
  if (S.chatId) api.post(`/api/apps/${S.appId}/chat/cancel`, { chat_id: S.chatId }).catch(() => {});
  const ctrl = S.ctrl; setTimeout(() => ctrl?.abort(), 1500);
}

// ---- save a Script written in the chat
function openSaveScript(code) {
  const meta = parseScriptHeader(code) || {};
  const params = meta.params || {}, steps = scriptSteps(code);
  const groups = [...new Set(S.scripts.map(f => f.group))];
  const m = modal(`${modalHead("Save as Script", "save")}
    <div class="modal-body">
      <label class="field"><span>Title</span><input class="input" id="sfTitle" value="${esc(meta.title || "")}"></label>
      <label class="field"><span>Group (App Model area)</span><input class="input" id="sfGroup" value="${esc(meta.group || "")}" list="sfGroups">
        <datalist id="sfGroups">${groups.map(g => `<option value="${esc(g)}">`).join("")}</datalist></label>
      ${Object.keys(params).length ? `<div class="field"><span>Parameter file (values the Script runs with)</span><div class="params-grid">${Object.entries(params).map(([k, v]) => `<label>${esc(k)}</label><input class="input" data-pv="${esc(k)}" value="${esc(v)}">`).join("")}</div></div>` : ""}
      <div class="field"><span>Steps</span><div class="steps-mini">${steps.map((s, i) => `<div><b>${i + 1}</b>${esc(s)}</div>`).join("") || "<div>No <code>with step(...)</code> blocks found.</div>"}</div></div>
      <div class="hint">Saved as <b>draft</b> in the App Model under <code>scripts\\</code>. Set it to verified once it passed.</div>
    </div>
    <div class="modal-foot"><button class="btn" data-close-modal>Cancel</button><button class="btn primary" id="sfSave">${icon("save")}Save Script</button></div>`);
  $("#sfSave", m).onclick = async () => {
    const pv = {}; $$("[data-pv]", m).forEach(i => pv[i.dataset.pv] = i.value);
    try {
      const f = await api.post(`/api/apps/${S.appId}/script`, { code, meta: { ...meta, title: $("#sfTitle").value.trim(), group: $("#sfGroup").value.trim(), status: meta.status || "draft" },
        param_values: Object.keys(pv).length ? pv : null });
      closeModal(); await loadScripts(); toast(`Saved Script "${f.meta.title}"`); openScript(f.path);
    } catch (e) { toast(e.message, "bad"); }
  };
}

// ------------------------------------------------------------------ Script view
async function openScript(path) {
  if (path) {
    try { const r = await api.get(`/api/apps/${S.appId}/script?path=${encodeURIComponent(path)}`);
      S.openScript = { path, code: r.code, meta: r.meta, values: { ...r.param_values }, paramFile: r.param_file, dirty: false }; }
    catch (e) { return toast(e.message, "bad"); }
  } else return;
  S.view = "script"; renderMain(); renderSidebar();
}

function renderScriptView() {
  const f = S.openScript; if (!f) { S.view = "chat"; return renderMain(); }
  if (!f.editing) return renderScriptRunPage(f);
  const m = $("#main");
  const params = f.meta.params || {};
  const lines = f.code.split("\n").length;
  m.innerHTML = `${headBar(`${icon("code")}
      <input class="title-in" id="fTitle" value="${esc(f.meta.title || "")}" placeholder="Script title">
      <input class="input group-in" id="fGroup" value="${esc(f.meta.group || "")}" placeholder="Group" list="fGroups" title="Group (App Model area)">
      <datalist id="fGroups">${[...new Set(S.scripts.map(x => x.group))].map(g => `<option value="${esc(g)}">`).join("")}</datalist>
      <select class="select" id="fStatus" title="Status">${["draft", "verified", "failing"].map(s => `<option ${s === (f.meta.status || "draft") ? "selected" : ""}>${s}</option>`).join("")}</select>
      <button class="btn primary" id="fSave">${icon("save")}Save${f.dirty ? " •" : ""}</button>
      ${f.path ? `<button class="icon-btn" id="fDelete" title="Delete this Script">${icon("trash")}</button>` : ""}
      <button class="btn ghost sm" id="fDone" title="Back to the Script's page">Done</button>`, "bordered")}
    <div class="view"><div class="script">
      <div class="script-main"><div class="editor"><div class="gutter" id="gutter">${Array.from({ length: lines }, (_, i) => i + 1).join("\n")}</div>
        <div class="code-area"><pre id="codeHl" aria-hidden="true">${hlPy(f.code)}\n</pre><textarea id="code" spellcheck="false" wrap="off">${esc(f.code)}</textarea></div></div></div>
      <aside class="script-side">
        <section><h4>Parameter file<span class="sub">${esc(f.paramFile || "not saved")}</span></h4>
          ${Object.keys(params).length ? `<div class="params-grid">${Object.keys(params).map(k => `<label title="default: ${esc(params[k])}">${esc(k)}</label><input class="input" data-pv="${esc(k)}" value="${esc(f.values[k] ?? params[k])}">`).join("")}</div>
            <div class="btn-row"><button class="btn sm" id="fSaveParams" ${f.path ? "" : "disabled"}>${icon("save")}Save Parameter file</button><button class="btn sm ghost" id="fResetParams">Defaults</button></div>`
          : `<div class="side-empty" style="padding:0">This Script declares no params in its header.</div>`}
        </section>
        <section>
          <div class="btn-row"><button class="btn primary" id="fRun" ${f.running ? "disabled" : ""}>${icon(f.running ? "refresh" : "play", f.running ? "spin" : "")}${f.running ? "Running…" : "Run Script"}</button>
            <button class="btn ghost" id="fCmd" title="Copy the command line">${icon("copy")}Command</button></div>
          <div class="hint">Runs here with no LLM and acts on the real app (without your mouse or keyboard).</div>
        </section>
        <section id="runLog">${runLogHtml(f)}</section>
      </aside>
    </div></div>`;
  bindHead();
  const ta = $("#code"), gut = $("#gutter"), hl = $("#codeHl");
  ta.onscroll = () => { gut.scrollTop = ta.scrollTop; hl.scrollTop = ta.scrollTop; hl.scrollLeft = ta.scrollLeft; };
  ta.oninput = () => {
    f.code = ta.value; markDirty();
    hl.innerHTML = hlPy(ta.value) + "\n"; hl.scrollTop = ta.scrollTop; hl.scrollLeft = ta.scrollLeft;
    const n = ta.value.split("\n").length; if (gut.textContent.split("\n").length !== n) gut.textContent = Array.from({ length: n }, (_, i) => i + 1).join("\n");
  };
  ta.onkeydown = e => { if (e.key === "Tab") { e.preventDefault(); document.execCommand("insertText", false, "    "); } };
  $("#fTitle").oninput = e => { f.meta.title = e.target.value; markDirty(); };
  $("#fGroup").oninput = e => { f.meta.group = e.target.value; markDirty(); };
  $("#fStatus").onchange = e => { f.meta.status = e.target.value; markDirty(); };
  $("#fSave").onclick = saveScript;
  $("#fDone").onclick = async () => { if (f.dirty) await saveScript(); f.editing = false; renderScriptView(); };
  const del = $("#fDelete"); if (del) del.onclick = deleteScript;
  $$("[data-pv]").forEach(i => i.oninput = () => f.values[i.dataset.pv] = i.value);
  const sp = $("#fSaveParams"); if (sp) sp.onclick = saveParamFile;
  const rp = $("#fResetParams"); if (rp) rp.onclick = () => { f.values = { ...params }; renderScriptView(); };
  $("#fRun").onclick = runScript;
  $("#fCmd").onclick = () => {
    const ps = Object.entries(f.values || {}).map(([k, v]) => ` --param ${k}=${/\s/.test(v) ? JSON.stringify(String(v)) : v}`).join("");
    navigator.clipboard.writeText(`py "${(S.summary.model_dir || "") + "\\scripts\\" + (f.path || "<save first>").replace(/\//g, "\\")}"${ps}`); toast("Command copied");
  };
}
// The Python Script's own page, like a step-list Script's: what it does, its values, Run and the last run's output.
function renderScriptRunPage(f) {
  const params = f.meta.params || {}, keys = Object.keys(params), r = f.run;
  const out = r ? r.lines.filter(l => !/^> /.test(l)) : [];
  const line = !r ? "" : r.exit == null ? `<span class="dot busy"></span>Running${r.steps.length ? ": " + esc(r.steps[r.steps.length - 1].name) : "…"}`
    : r.exit === 0 ? `<span class="dot ok"></span>Passed · ${r.steps.length} steps · ${r.seconds} s`
    : `<span class="dot bad"></span>Failed${r.steps.find(x => !x.ok) ? " at: " + esc(r.steps.find(x => !x.ok).name) : ` (exit ${r.exit})`}`;
  $("#main").innerHTML = `${headBar(`<h2>${esc(f.meta.title || f.path)}</h2>
      ${f.showValues && keys.length ? `<button class="btn ghost sm on" id="pHide">Values ${icon("x")}</button>` : ""}
      <span class="spacer"></span>
      <button class="icon-btn" id="pMore" title="Values, code, command line">${icon("more")}</button>
      <button class="btn primary" id="pRun" ${f.running ? "disabled" : ""}>${icon(f.running ? "refresh" : "play", f.running ? "spin" : "")}${f.running ? "Running…" : "Run"}</button>`, "bordered")}
    <div class="view"><div class="steps-page">
      ${f.showValues && keys.length ? `<div class="values-panel"><div class="form-group">${keys.map(k => `<label class="field"><span>${esc(k)}</span>
          <input class="input" data-pv="${esc(k)}" value="${esc(f.values[k] ?? params[k])}"></label>`).join("")}</div>
        <div class="btn-row"><button class="btn sm" id="pSaveVals">${icon("save")}Save as default</button><button class="btn sm ghost" id="pReset">Defaults</button></div></div>` : ""}
      ${f.meta.description ? `<p class="lead-text">${esc(f.meta.description)}</p>` : ""}
      ${r ? `<button class="run-line" id="pLine">${line}${icon("chevron", f.runOpen ? "up" : "")}</button>` : ""}
      ${r && (f.runOpen || r.exit != null) ? `<pre class="console">${esc(out.join("\n")) || "No output."}</pre>` : ""}
    </div></div>`;
  bindHead();
  const on = (id, fn) => { const el = $("#" + id); if (el) el.onclick = fn; };
  on("pRun", runScript);
  on("pHide", () => { f.showValues = false; renderScriptView(); });
  on("pLine", () => { f.runOpen = !f.runOpen; renderScriptView(); });
  on("pSaveVals", saveParamFile);
  on("pReset", () => { f.values = { ...params }; renderScriptView(); });
  $$("[data-pv]").forEach(i => i.oninput = () => f.values[i.dataset.pv] = i.value);
  on("pMore", e => {
    const m = openMenu(e.currentTarget, `${keys.length ? `<div class="mi" data-k="values">${icon("edit")}Values</div>` : ""}
      <div class="mi" data-k="code">${icon("code")}Edit code</div><div class="mi" data-k="cmd">${icon("copy")}Copy command line</div>`, "right");
    $$("[data-k]", m).forEach(el => el.onclick = () => {
      closeMenu();
      if (el.dataset.k === "values") { f.showValues = !f.showValues; renderScriptView(); }
      if (el.dataset.k === "code") { f.editing = true; renderScriptView(); }
      if (el.dataset.k === "cmd") {
        const ps = Object.entries(f.values || {}).map(([k, v]) => ` --param ${k}=${/\s/.test(v) ? JSON.stringify(String(v)) : v}`).join("");
        navigator.clipboard.writeText(`py "${(S.summary.model_dir || "") + "\\scripts\\" + f.path.replace(/\//g, "\\")}"${ps}`); toast("Command copied");
      }
    });
  });
}
function markDirty() { const f = S.openScript; if (!f.dirty) { f.dirty = true; const b = $("#fSave"); if (b) b.innerHTML = `${icon("save")}Save •`; } }
function runLogHtml(f) {
  const r = f.run;
  if (!r) return `<h4>Last run</h4><div class="side-empty" style="padding:0">Not run in this session.</div>`;
  return `<h4>Last run ${r.exit == null ? `<span class="dot busy"></span>` : ""}</h4>
    ${r.exit != null ? `<div class="result ${r.exit === 0 ? "ok" : "fail"}">${icon(r.exit === 0 ? "check" : "x")}${r.exit === 0 ? "Passed" : "Failed (exit " + r.exit + ")"} · ${r.seconds} s</div>` : ""}
    <div class="run-steps">${r.steps.map(s => `<div class="run-step ${s.ok ? "" : "fail"}"><span class="dot ${s.ok ? "ok" : "bad"}"></span>${esc(s.name)}<span class="t">${s.seconds.toFixed(2)} s</span></div>`).join("")}</div>
    <pre class="console">${esc(r.lines.join("\n"))}</pre>`;
}
async function saveScript() {
  const f = S.openScript; if (!f) return;
  try {
    const r = await api.post(`/api/apps/${S.appId}/script`, { code: f.code, meta: f.meta, path: f.path });
    Object.assign(f, { path: r.path, code: r.code, meta: r.meta, dirty: false, paramFile: r.param_file });
    await loadScripts(); renderScriptView(); renderSidebar(); toast("Script saved");
  } catch (e) { toast(e.message, "bad"); }
}
async function saveParamFile() {
  const f = S.openScript;
  try { const r = await api.post(`/api/apps/${S.appId}/script/params`, { path: f.path, values: f.values }); f.paramFile = r.param_file; renderScriptView(); toast("Parameter file saved"); }
  catch (e) { toast(e.message, "bad"); }
}
async function deleteScript() {
  const f = S.openScript; if (!f?.path || !confirm(`Delete the Script "${f.meta.title}"? The file and its Parameter file are removed from the App Model folder.`)) return;
  try { await api.del(`/api/apps/${S.appId}/script?path=${encodeURIComponent(f.path)}`); } catch (e) { return toast(e.message, "bad"); }
  S.openScript = null; S.view = "chat"; await loadScripts(); render(); toast("Script deleted");
}
async function runScript(newInstance) {
  const f = S.openScript; if (!f) return;
  if (f.dirty) await saveScript();
  if (!f.path) return;
  f.running = true; f.run = { steps: [], lines: [], exit: null };
  renderScriptView();
  const upd = () => {
    if (S.openScript !== f || S.view !== "script") return;
    if (!f.editing) return renderScriptRunPage(f);
    const el = $("#runLog"); if (el) { el.innerHTML = runLogHtml(f); const c = $(".console", el); if (c) c.scrollTop = c.scrollHeight; }
  };
  try {
    const op = await api.post(`/api/apps/${S.appId}/script/run`, { path: f.path, params: f.values, new_instance: newInstance === true, use_open: true, wait: false });
    await api.follow(`/api/operations/${op.id}/events`, ev => {
      if (ev.type === "line") f.run.lines.push(ev.text);
      else if (ev.type === "step") f.run.steps.push(ev);
      else if (ev.type === "exit") { f.run.exit = ev.code; f.run.seconds = ev.seconds; }
      upd();
    });
  } catch (e) {
    if (e.data?.already_open) {
      f.running = false; f.run = null; renderScriptView();
      if (secondInstance(e)) runScript(true);
      return;
    }
    f.run.lines.push(String(e.message)); f.run.exit = -1; f.run.seconds = 0;
  }
  f.running = false;
  if (S.openScript === f && S.view === "script") renderScriptView();
}

// ------------------------------------------------------------------ step-list Script view
// A Script is a step list (ADR 0003): the page shows its plain-language steps and Run. Values (the typed
// Parameter form and its named Parameter files), Chats, Revisions, Runs, per-step run results and the generated
// code each stay hidden until their control is clicked. In the Run view (Operators, S.mode "run") the same page
// shows the published revision, opens on the form, and has no Chats, Revisions or code.
const isRunView = () => S.mode === "run";
const setScope = () => isRunView() ? "operator" : "author";
// project: opened from a Project page ("Run on this Project"): the form gets that Project's path
async function openSteps(id, project = null) {
  const op = isRunView();
  try {
    const r = await api.get(op ? `${scriptUrl(id)}/published` : scriptUrl(id));
    S.openSteps = { id, op, show: op ? "values" : null, run: null, runOpen: false, set: null, errors: {}, form: null, project };
    applyScriptView(S.openSteps, r);
    await loadForm(S.openSteps);
  } catch (e) { return toast(e.message, "bad"); }
  S.view = "steps"; renderMain(); renderSidebar();
}
function applyScriptView(f, r) {
  Object.assign(f, { script: r.script, steps: r.steps_text, revision: r.revision,
    code: null, chats: null, revs: null, diff: null, runs: null, runDetail: null, needsRun: !!r.needs_passing_run,
    notVerified: r.not_verified_on_version || null });
  if (!f.op) f.published = r.published;
}
// The form (studio/runs.py): typed Parameters with options and groups, the Parameter files, the chosen set's values.
async function loadForm(f, set = null) {
  // POST: the form reads the running app's lists (live options), so it carries X-Studio like every acting request
  const r = await api.post(`${scriptUrl(f.id)}/form`, { published: !!f.op, set: set || undefined, project: f.project || undefined });
  f.form = r; f.set = r.set; f.values = { ...r.values };
  await checkValues(f);
}
// Server-side validation: the preview's errors keep Run disabled until the values can run.
async function checkValues(f) {
  try { f.errors = (await api.post(`${scriptUrl(f.id)}/preview`, { values: f.values, set: f.set, published: f.op, project: f.project || undefined })).errors || {}; }
  catch (e) { f.errors = { "": e.message }; }
  updErrors(f);
}
let checkTimer = null;
const scheduleCheck = f => { clearTimeout(checkTimer); checkTimer = setTimeout(() => checkValues(f), 250); };
function updErrors(f) {
  if (S.openSteps !== f || S.view !== "steps") return;
  $$("[data-err]").forEach(el => { el.textContent = f.errors[el.dataset.err] || ""; });
  const b = $("#stRun"), errs = Object.values(f.errors);
  if (b) { b.disabled = !!f.running || errs.length > 0; b.title = errs.length ? "Fix the values first: " + errs.join("; ") : ""; }
}
function renderStepsView() {
  const f = S.openSteps; if (!f) { S.view = "chat"; return renderMain(); }
  const params = f.script.params || [];
  const panel = f.show === "values" ? valuesHtml(f)
    : f.show === "chats" ? chatsPanelHtml(f)
    : f.show === "revisions" ? revisionsHtml(f)
    : f.show === "runs" ? runsHtml(f)
    : f.show === "code" ? `<div class="codeblock"><div class="bar"><span class="lang">python</span><div class="acts"><button class="btn sm ghost" id="stCopy">${icon("copy")}Copy</button></div></div><pre><code>${f.code == null ? "Loading…" : hlPy(f.code)}</code></pre></div>`
    : "";
  const blocked = Object.keys(f.errors || {}).length > 0;
  $("#main").innerHTML = `${headBar(`<h2>${esc(f.script.title)}</h2>
      ${f.show ? `<button class="btn ghost sm on" id="stHide" title="Close the panel">${esc({ values: "Values", chats: "Chats", revisions: "Revisions", runs: "Runs", code: "Code" }[f.show])} ${icon("x")}</button>` : ""}
      <span class="spacer"></span>
      <button class="icon-btn" id="stMore" title="Values, chats, revisions, runs, code">${icon("more")}</button>
      <button class="btn primary" id="stRun" ${f.running || blocked ? "disabled" : ""} title="${blocked ? esc("Fix the values first: " + Object.values(f.errors).join("; ")) : "Run with the current values"}">${icon(f.running ? "refresh" : "play", f.running ? "spin" : "")}${f.running ? "Running…" : f.op ? "Run" : f.project ? `Run on ${esc(S.projects.find(p => p.id === f.project)?.name || "the Project")}` : "Run"}</button>`, "bordered")}
    <div class="view"><div class="steps-page">
      ${f.notVerified ? `<div class="hint">Not verified on this version: made on ${esc(f.notVerified.exported_on)}, this PC has ${esc(f.notVerified.this_pc)}. Check the first run closely.</div>` : ""}
      ${panel}
      ${f.op ? "" : `<ol class="steps-list">${f.steps.map(s => `<li>${esc(s)}</li>`).join("")}</ol>`}
      <div id="stProgress">${progressHtml(f)}</div>
    </div></div>`;
  bindHead();
  const on = (id, fn) => { const el = $("#" + id); if (el) el.onclick = fn; };
  on("stHide", () => { f.show = null; renderStepsView(); });
  on("stMore", e => openStepsMenu(f, e.currentTarget));
  on("stNewChat", () => newChat(f.id));
  $$("[data-sc]").forEach(el => el.onclick = () => openChat(el.dataset.sc));
  $$("[data-cmp]").forEach(b => b.onclick = () => compareRevision(+b.dataset.cmp));
  $$("[data-rb]").forEach(b => b.onclick = () => rollbackTo(+b.dataset.rb));
  $$("[data-pub]").forEach(b => b.onclick = () => publishRevision(b.dataset.pub ? +b.dataset.pub : null));
  on("stRun", () => quickRun("steps", f.id));
  on("stCopy", () => { navigator.clipboard.writeText(f.code || ""); toast("Code copied"); });
  bindValues(f);
  bindRuns(f);
  bindProgress(f);
}
// The Script page's "..." menu: everything that isn't Run. Each item opens one panel above the steps.
function openStepsMenu(f, anchor) {
  const params = f.script.params || [];
  const items = [
    params.length && ["values", "edit", "Values and Parameter files"],
    !f.op && ["chats", "chat", "Chats about this Script"],
    !f.op && ["revisions", "layers", "Revisions and Publish"],
    ["runs", "refresh", "Run history"],
    !f.op && ["code", "code", "Show code"],
    !f.op && ["test", "play", "Test run (a failure goes to the agent)"],
    !f.op && !f.script.project && S.projects.length && ["runon", "folder", "Run on a Project…"],
  ].filter(Boolean);
  const m = openMenu(anchor, items.map(([k, ic, label]) => `<div class="mi" data-k="${k}">${icon(ic)}${esc(label)}</div>`).join(""), "right");
  $$("[data-k]", m).forEach(el => el.onclick = () => {
    closeMenu();
    const k = el.dataset.k;
    if (k === "code") return showStepsCode();
    if (k === "test") return openRunConfirm(f, f.values, f.set);
    if (k === "runon") return openRunOnMenu(f, anchor);
    if (k === "values") { f.show = f.show === "values" ? null : "values"; return renderStepsView(); }
    toggleStepsPanel(k);
  });
}
async function toggleStepsPanel(kind) {
  const f = S.openSteps; if (!f) return;
  f.show = f.show === kind ? null : kind; f.diff = null; renderStepsView();
  try {
    if (f.show === "chats") f.chats = (await api.get(`${scriptUrl(f.id)}/chats`)).chats;
    if (f.show === "revisions") f.revs = (await api.get(`${scriptUrl(f.id)}/revisions`)).revisions;
    if (f.show === "runs") { f.runs = (await api.get(`${scriptUrl(f.id)}/runs`)).runs; f.runDetail = null; }
  } catch (e) { f.show = null; toast(e.message, "bad"); }
  if (S.openSteps === f && S.view === "steps") renderStepsView();
}
function chatsPanelHtml(f) {
  const list = f.chats == null ? `<div class="hint">Loading…</div>` : f.chats.length
    ? f.chats.map(c => `<div class="item" data-sc="${esc(c.id)}"><span class="t">${esc(c.title)}</span><span class="when">${when(c.updated)}</span></div>`).join("")
    : `<div class="hint">No chats about this Script.</div>`;
  return `<div class="values-panel"><div class="panel-list">${list}</div>
    <div class="btn-row"><button class="btn sm" id="stNewChat">${icon("edit")}New chat about this Script</button></div></div>`;
}
const REV_SOURCE = { agent: "by the agent", user: "saved by hand", rollback: "rolled back", earlier: "before revisions" };
function revisionsHtml(f) {
  if (f.revs == null) return `<div class="values-panel"><div class="hint">Loading…</div></div>`;
  const rows = f.revs.map(r => `<div class="rev-row"><b>${r.revision}</b><span class="t">${esc(r.title)}</span>
      <span class="hint">${esc(r.at)} · ${esc(REV_SOURCE[r.source] || r.source)}${r.from ? ` from ${r.from}` : ""}${r.published ? " · published" : ""}${r.revision === f.revision ? " · current" : ""}</span>
      <span class="acts">${r.revision !== f.revision ? `<button class="btn sm ghost" data-cmp="${r.revision}">Compare</button><button class="btn sm ghost" data-rb="${r.revision}">Roll back</button>` : ""}${r.published ? "" : `<button class="btn sm ghost" data-pub="${r.revision}">Publish</button>`}</span></div>`).join("");
  const diff = f.diff ? `<div class="diff"><div class="hint">Revision ${f.diff.a} → current (${f.diff.b})</div>${f.diff.diff.map(d => `<div class="${d.op === "+" ? "add" : d.op === "-" ? "del" : ""}">${esc(d.op)} ${esc(d.text)}</div>`).join("")}</div>` : "";
  return `<div class="values-panel">${rows || `<div class="hint">No revisions yet.</div><div class="btn-row"><button class="btn sm" data-pub="">Publish this version</button></div>`}${diff}
    ${f.needsRun ? `<div class="hint">The current draft is the agent's repair: it needs a passing run before it can be published.</div>` : ""}
    <div class="hint">Operators run the published revision; later drafts don't change it.</div>
    <div class="btn-row"><a class="btn sm ghost" href="${scriptUrl(f.id)}/export" download title="The published revision (else the draft) as one file that runs on its own: py -m uiagent run-script file.zip">Export</a>
      <a class="btn sm ghost" href="${scriptUrl(f.id)}/export?chats=1" download title="The same, with this Script's chats">Export with chats</a></div></div>`;
}
async function compareRevision(n) {
  const f = S.openSteps;
  try { f.diff = await api.get(`${scriptUrl(f.id)}/compare?a=${n}`); } catch (e) { return toast(e.message, "bad"); }
  renderStepsView();
}
async function rollbackTo(n) {
  const f = S.openSteps;
  if (!confirm(`Make revision ${n} the current draft again? It is saved as a new revision; nothing is lost.`)) return;
  try { applyScriptView(f, await api.post(`${scriptUrl(f.id)}/rollback`, { revision: n })); } catch (e) { return toast(e.message, "bad"); }
  await loadScripts(); renderSidebar(); toast(`Rolled back to revision ${n}`);
  f.show = null; toggleStepsPanel("revisions");
}
async function publishRevision(n) {
  const f = S.openSteps;
  try { const r = await api.post(`${scriptUrl(f.id)}/publish`, n == null ? {} : { revision: n }); f.published = r.published; f.revision = r.revision; }
  catch (e) { return toast(e.message, "bad"); }
  toast(`Revision ${f.published} published`); f.show = null; toggleStepsPanel("revisions");
}
// The typed Parameter form, grouped as the agent laid it out, with the named Parameter files above it.
function fieldHtml(p, v) {
  const n = esc(p.name), label = esc(p.label || p.name), opts = p.options || [];
  const err = `<div class="field-err" data-err="${n}"></div>`;
  if (p.kind === "checkbox") return `<div class="field"><label class="check-line"><input type="checkbox" data-sv="${n}" ${v ? "checked" : ""}>${label}</label>${err}</div>`;
  let input;
  if (p.kind === "longtext") input = `<textarea class="input" rows="3" data-sv="${n}">${esc(v)}</textarea>`;
  else if (p.kind === "choice" && opts.length) input = `<select class="input" data-sv="${n}">${(v && !opts.includes(v) ? [v, ...opts] : v ? opts : ["", ...opts]).map(o => `<option value="${esc(o)}" ${o === v ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  else if (p.kind === "checklist" && opts.length) input = `<div class="check-list">${opts.map(o => `<label class="check-line"><input type="checkbox" data-cl="${n}" value="${esc(o)}" ${(v || []).includes(o) ? "checked" : ""}>${esc(o)}</label>`).join("")}</div>`;
  else if (p.kind === "checklist") input = `<input class="input" data-sv="${n}" value="${esc((v || []).join(", "))}" placeholder="item, item">`;
  else if (p.kind === "file" || p.kind === "folder") input = `<div class="input-row"><input class="input" data-sv="${n}" value="${esc(v)}"><button class="btn" data-browse="${n}" data-kind="${p.kind}">${icon("folder")}Browse</button></div>`;
  else input = `<input class="input" data-sv="${n}" value="${esc(v)}">`;
  return `<div class="field"><span>${label}${p.required ? "" : ` <span class="opt">· optional</span>`}</span>${input}${err}</div>`;
}
function valuesHtml(f) {
  if (!f.form) return `<div class="values-panel"><div class="hint">Loading…</div></div>`;
  const { params, groups, sets } = f.form;
  const body = groups.map(g => `<div class="form-group">${g ? `<div class="form-group-head">${esc(g)}</div>` : ""}
      ${params.filter(p => (p.group || "") === g).map(p => fieldHtml(p, f.values[p.name])).join("")}</div>`).join("");
  const opt = x => `${x.scope}/${x.id}`;
  const picker = sets.length ? `<select class="input sm" id="stSet" title="Parameter file">${f.set ? "" : `<option value="" selected>Parameter defaults</option>`}
      ${sets.map(x => `<option value="${esc(opt(x))}" ${opt(x) === f.set ? "selected" : ""}>${esc(x.name)}${x.default ? " (default)" : ""}${x.scope === "operator" ? " · this PC" : ""}</option>`).join("")}</select>` : "";
  return `<div class="values-panel"><div class="sets-row">${picker}<button class="btn sm ghost" id="stSetMenu">${sets.length ? "Sets…" : "Save as a set…"}</button>
      <span class="hint-inline">Changes here are for the next run only unless you save them to a set.</span></div>
    <div class="form-groups">${body}</div></div>`;
}
function bindValues(f) {
  $$("[data-sv]").forEach(i => i.oninput = i.onchange = () => {
    f.values[i.dataset.sv] = i.type === "checkbox" ? i.checked : i.value; scheduleCheck(f);
  });
  $$("[data-cl]").forEach(i => i.onchange = () => {
    f.values[i.dataset.cl] = $$(`[data-cl="${i.dataset.cl}"]`).filter(x => x.checked).map(x => x.value); scheduleCheck(f);
  });
  $$("[data-browse]").forEach(b => b.onclick = async () => {
    const r = await api.post("/api/pick", { kind: b.dataset.kind === "folder" ? "folder" : "file" }).catch(e => toast(e.message, "bad"));
    if (r?.path) { f.values[b.dataset.browse] = r.path; renderStepsView(); checkValues(f); }
  });
  const sel = $("#stSet"); if (sel) sel.onchange = async () => { try { await loadForm(f, sel.value || null); } catch (e) { toast(e.message, "bad"); } renderStepsView(); };
  const m = $("#stSetMenu"); if (m) m.onclick = () => openSetMenu(f, m);
  updErrors(f);
}
// Parameter files: an Author saves sets that ship with the Script, an Operator (Run view) sets kept on this PC.
function openSetMenu(f, anchor) {
  const cur = f.form.sets.find(x => `${x.scope}/${x.id}` === f.set), mine = cur && cur.scope === setScope();
  const items = [["new", "Save as a new set…"]];
  if (mine) items.unshift(["save", `Save these values to “${cur.name}”`]);
  if (mine) items.push(["rename", "Rename…"], ["delete", "Delete"]);
  if (cur && !cur.default && (mine || isRunView())) items.push(["default", "Use by default"]);
  const m = openMenu(anchor, items.map(([k, t]) => `<div class="mi" data-set-act="${k}">${esc(t)}</div>`).join(""));
  const url = cur ? `${scriptUrl(f.id)}/sets/${cur.scope}/${cur.id}` : null;
  $$("[data-set-act]", m).forEach(el => el.onclick = async () => {
    closeMenu();
    try {
      const k = el.dataset.setAct;
      if (k === "new") { const name = prompt("Name of the new set of values:"); if (!name) return;
        const r = await api.post(`${scriptUrl(f.id)}/sets`, { scope: setScope(), name, values: f.values }); f.set = `${r.scope}/${r.id}`; }
      if (k === "save") await api.post(url, { values: f.values });
      if (k === "rename") { const name = prompt("New name:", cur.name); if (!name) return; await api.post(url, { name }); }
      if (k === "delete") { if (!confirm(`Delete the set “${cur.name}”?`)) return; await api.del(url); f.set = null; }
      if (k === "default") await api.post(url, { default: true, by: setScope() });
      const keep = { ...f.values };
      await loadForm(f, f.set); if (k === "save" || k === "new" || k === "rename" || k === "default") f.values = keep;
      toast("Saved");
    } catch (e) { toast(e.message, "bad"); }
    renderStepsView();
  });
}
// A step's result below its line: what was expected and found, or that the app showed no reaction to it (it still passed).
function stepResult(s) {
  if (!s.ok) return `<div class="run-fail"><div><b>Expected</b> <code>${esc(s.expected)}</code></div><div><b>Found</b> ${esc(s.found)}</div></div>`;
  return s.no_reaction ? `<div class="hint-inline">No visible change after this step. If it changes the screen, add a wait for something only the new screen has.</div>` : "";
}
// Runs on this PC: listed only when opened; a click shows its steps; "Run again" reuses its values.
function runsHtml(f) {
  if (f.runs == null) return `<div class="values-panel"><div class="hint">Loading…</div></div>`;
  if (!f.runs.length) return `<div class="values-panel"><div class="hint">No runs on this PC yet.</div></div>`;
  const d = f.runDetail;
  return `<div class="values-panel"><div class="panel-list">${f.runs.map(r => `<div class="rev-row">
      <span class="dot ${r.ok ? "ok" : "bad"}"></span><span class="t" data-run="${esc(r.id)}" style="cursor:pointer">${esc(r.at)}</span>
      <span class="hint-inline">${r.ok ? "Passed" : r.error && r.failed_step == null ? esc(r.error) : `Failed at step ${(r.failed_step ?? 0) + 1}`}${r.published ? "" : " · draft"}</span>
      <span class="acts"><button class="btn sm ghost" data-again="${esc(r.id)}">Run again with these values</button></span></div>
      ${d && d.id === r.id ? `<div class="run-steps"><div class="hint-inline">${Object.entries(d.values || {}).map(([k, v]) => `${esc(k)} = ${esc(Array.isArray(v) ? v.join(", ") : v)}`).join(" · ")}</div>
        ${(d.steps || []).map(s => `<div class="run-step ${s.ok ? "" : "fail"}"><span class="dot ${s.ok ? "ok" : "bad"}"></span>${s.index + 1}. ${esc(s.text)}</div>
        ${stepResult(s)}`).join("")}
        ${d.ok ? "" : `<div class="btn-row"><button class="btn sm" data-repair="${esc(d.id)}">Repair with agent</button></div>`}</div>` : ""}`).join("")}</div></div>`;
}
function bindRuns(f) {
  $$("[data-run]").forEach(el => el.onclick = async () => {
    if (f.runDetail?.id === el.dataset.run) f.runDetail = null;
    else try { f.runDetail = await api.get(`${scriptUrl(f.id)}/runs/${encodeURIComponent(el.dataset.run)}`); } catch (e) { return toast(e.message, "bad"); }
    renderStepsView();
  });
  $$("[data-again]").forEach(b => b.onclick = async () => {
    try { const r = await api.get(`${scriptUrl(f.id)}/runs/${encodeURIComponent(b.dataset.again)}`); openRunConfirm(f, r.values, null); }
    catch (e) { toast(e.message, "bad"); }
  });
  $$("[data-repair]").forEach(b => b.onclick = () => repairRun(f, b.dataset.repair));
}
// Pressing Run: the steps with the values filled in (from the step list, no LLM); dangerous steps need a tick.
async function openRunConfirm(f, values, set) {
  if (f.running) return;
  let pre;
  try { pre = await api.post(`${scriptUrl(f.id)}/preview`, { values, set, published: f.op, project: f.project || undefined }); } catch (e) { return toast(e.message, "bad"); }
  const n = pre.danger.length, errs = Object.values(pre.errors || {});
  modal(`${modalHead("Run " + f.script.title, "play")}<div class="modal-body">
      ${errs.length ? `<div class="err">These values can't run: ${errs.map(esc).join("; ")}</div>` : ""}
      <ol class="steps-list preview">${pre.steps.map(s => `<li class="${s.danger ? "danger" : ""}">${esc(s.text)}${s.danger ? `<div class="why">Dangerous: ${esc(s.danger)}</div>` : ""}</li>`).join("")}</ol>
      ${n ? `<label class="check-line"><input type="checkbox" id="rcOk">I confirm the ${n === 1 ? "dangerous step" : n + " dangerous steps"} marked above</label>` : ""}
    </div><div class="modal-foot"><button class="btn ghost" data-close-modal>Cancel</button>
      <button class="btn primary" id="rcRun" ${errs.length || n ? "disabled" : ""}>${icon("play")}Run</button></div>`);
  const ok = $("#rcOk"), go = $("#rcRun");
  if (ok) ok.onchange = () => { go.disabled = !ok.checked || errs.length > 0; };
  go.onclick = () => { closeModal(); runSteps(f, { values: pre.values, set, published: f.op, confirm: n ? true : undefined,
    // Authors always Test-run (failures go into the Script chat); on a real Project the server warns first.
    // The Operator's Run view runs normally.
    project: f.project || undefined, test: f.op ? undefined : true }); };
}
// One line while running; the per-step list (expected vs found on a failure) only after a click on it.
function progressHtml(f) {
  const r = f.run; if (!r) return "";
  const n = r.total || f.steps.length, failed = r.steps.find(s => !s.ok);
  const line = r.done == null && !r.steps.length && r.status ? `<span class="dot busy"></span>${esc(r.status)}…`
    : r.done == null ? `<span class="dot busy"></span>Step ${Math.min(r.steps.length + 1, n)} of ${n}${r.steps.length < n ? ": " + esc(r.texts[r.steps.length] || "") : ""}`
    : r.done.error ? `<span class="dot bad"></span>Could not run: ${esc(r.done.error)}`
    : r.done.ok ? `<span class="dot ok"></span>Passed · ${n} steps · ${r.done.seconds.toFixed(1)} s`
    : `<span class="dot bad"></span>Failed at step ${failed ? failed.index + 1 : "?"}${failed ? ": " + esc(failed.text) : ""}`;
  const details = r.steps.map(s => `<div class="run-step ${s.ok ? "" : "fail"}"><span class="dot ${s.ok ? "ok" : "bad"}"></span>${s.index + 1}. ${esc(s.text)}<span class="t">${s.seconds.toFixed(2)} s</span></div>
      ${stepResult(s)}`).join("");
  const repair = r.done && !r.done.ok && r.done.run ? `<div class="btn-row"><button class="btn sm" data-repair="${esc(r.done.run)}">Repair with agent</button></div>` : "";
  return `<button class="run-line" id="stLine" title="${r.steps.length ? "Show or hide each step" : ""}">${line}${r.steps.length ? icon("chevron", f.runOpen ? "up" : "") : ""}</button>
    ${f.runOpen && r.steps.length ? `<div class="run-steps">${details}${repair}</div>` : ""}`;
}
function bindProgress(f) {
  const l = $("#stLine"); if (l) l.onclick = () => { f.runOpen = !f.runOpen; updProgress(f); };
  $$("#stProgress [data-repair]").forEach(b => b.onclick = () => repairRun(f, b.dataset.repair));
}
function updProgress(f) { const el = $("#stProgress"); if (el && S.openSteps === f && S.view === "steps") { el.innerHTML = progressHtml(f); bindProgress(f); } }
async function showStepsCode() {
  const f = S.openSteps; if (!f) return;
  f.show = f.show === "code" ? null : "code"; renderStepsView();
  if (f.show === "code" && f.code == null) {
    try { f.code = (await api.get(`/api/apps/${S.appId}/scripts/${encodeURIComponent(f.id)}/code`)).code; }
    catch (e) { f.show = null; toast(e.message, "bad"); }
    if (S.openSteps === f && S.view === "steps") renderStepsView();
  }
}
// This engine runs on the hidden desktop and the app is open on the user's (docs/background.md): true when the user wants
// a second one there.
const secondInstance = e => e.status === 409 && !!e.data?.already_open && confirm(
  `${e.message}.\n\nStart a second one in the background? (An app that allows only one may hand the start over to the open one.) ` +
  "To work in the open one instead, end this engine (uiagent engine stop) and open Studio again.");

async function runSteps(f, body) {
  if (!f || f.running) return;
  f.running = true; f.runOpen = false; f.run = { steps: [], texts: f.steps, total: f.steps.length, done: null, status: "" };
  if (f.show === "runs") f.show = null;
  renderStepsView();
  let repairChat = null;
  try {
    // use_open: pressing Run in Studio is the user's own request to run in the app open on their desktop
    const op = await api.post(`${scriptUrl(f.id)}/run`, { use_open: true, ...body, wait: false });   // the run belongs to the engine
    await api.follow(`/api/operations/${op.id}/events`, ev => {
      if (ev.type === "repair") repairChat = ev.chat;
      else if (ev.type === "status") f.run.status = ev.text;
      else if (ev.type === "start") { f.run.total = ev.total; f.run.texts = ev.steps; }
      else if (ev.type === "step") f.run.steps.push(ev);
      else if (ev.type === "done") f.run.done = ev;
      updProgress(f);
    });
  } catch (e) {
    if (e.status === 409 && (e.data?.project_open || e.data?.no_playground || e.data?.real_project)) {   // the user decides first (projects.py, repair.py)
      f.running = false; f.run = null; renderStepsView();
      if (e.data.project_open) return askProjectSwitch(f, body, e.data.project_open);
      const warn = (e.data.no_playground || e.data.real_project).warning;
      if (confirm(`${warn}\n\nRun the Test anyway?`)) runSteps(f, { ...body, confirm_real: true });
      return;
    }
    if (e.data?.already_open) {
      f.running = false; f.run = null; renderStepsView();
      if (secondInstance(e)) runSteps(f, { ...body, new_instance: true });
      return;
    }
    f.run.done = { ok: false, error: e.message, seconds: 0 };
  }
  if (!f.run.done) f.run.done = { ok: false, error: "the run ended early", seconds: 0 };
  f.running = false; f.runs = null;
  if (f.run.done.ok && !f.op) f.needsRun = false;
  if (S.openSteps === f && S.view === "steps") renderStepsView();
  if (repairChat) { toast("The failure went into the Script chat"); openRepair(repairChat); }
}

const runLabel = f => f.op ? "Run" : f.project ? `Run on ${S.projects.find(p => p.id === f.project)?.name || "the Project"}` : "Test run";
// "Run on…": a general Script on one of the app's Projects (its Project Parameter gets the path).
function openRunOnMenu(f, anchor) {
  const items = S.projects.map(p => `<div class="mi" data-run-on="${esc(p.id)}" title="${esc(p.path)}">${esc(p.name)}${p.playground ? " · playground" : ""}</div>`).join("");
  const m = openMenu(anchor, items + (f.project ? `<div class="mi" data-run-on="">Test run (no Project chosen)</div>` : ""));
  $$("[data-run-on]", m).forEach(el => el.onclick = async () => {
    closeMenu(); f.project = el.dataset.runOn || null;
    try { await loadForm(f, f.set); } catch (e) { toast(e.message, "bad"); }
    renderStepsView();
  });
}
// The app has another (or an unknown) Project open, or was started and can't open the target: open it in the app
// (the App Model's open-Project Capability), restart with it, or the user says the target is open ("here").
function askProjectSwitch(f, body, info) {
  const app = curApp()?.name || "The app";
  const what = info.started
    ? `<p>${esc(app)} was started, but Studio has no way to open <code>${esc(info.target)}</code> in it (no open-Project Capability in the App Model, no start command in its profile). Open it in ${esc(app)} yourself, then run.</p>`
    : info.open
      ? `<p>${esc(app)} has <code>${esc(info.open)}</code> open; this run is for <code>${esc(info.target)}</code>.</p>`
      : `<p>Studio can't tell which Project ${esc(app)} has open: no window shows <code>${esc(info.target)}</code>. Another Project may be open.</p>`;
  const how = info.started ? ""
    : info.can_open ? "<p>Studio can open it in the running app.</p>"
    : `<p class="err">${info.open_failed ? "Opening it in the running app did not work." : "The App Model has no way to open another Project in the running app."} Restarting is the fallback. ${esc(info.warning)}</p>`;
  const act = info.started ? ""
    : info.can_open ? `<button class="btn primary" id="psOpen">Open it</button>` : `<button class="btn primary" id="psRestart">Restart with it</button>`;
  modal(`${modalHead(info.started ? "The Project isn't open" : "Another Project is open", "folder")}<div class="modal-body">
      ${what}${how}
    </div><div class="modal-foot"><button class="btn ghost" data-close-modal>Cancel</button>
      ${info.open && !info.started ? "" : `<button class="btn ghost" id="psHere" title="${esc(info.target)} is open in ${esc(app)} now">It is open, run</button>`}
      ${act}</div>`);
  const o = $("#psOpen"); if (o) o.onclick = () => { closeModal(); runSteps(f, { ...body, switch: "open" }); };
  const r = $("#psRestart"); if (r) r.onclick = () => { closeModal(); runSteps(f, { ...body, switch: "restart" }); };
  const h = $("#psHere"); if (h) h.onclick = () => { closeModal(); runSteps(f, { ...body, switch: "here" }); };
}
// A failed run to the agent: a Script chat seeded with the failure (repair.py), sent at once.
async function repairRun(f, rid) {
  let chat;
  try { chat = await api.post(`${scriptUrl(f.id)}/runs/${encodeURIComponent(rid)}/repair`); }
  catch (e) {
    if (!e.data?.needs_app_model) return toast(e.message, "bad");
    return modal(`${modalHead("Repair needs the App Model", "book")}<div class="modal-body"><p>${esc(e.message)}</p></div>
      <div class="modal-foot"><button class="btn primary" data-close-modal>OK</button></div>`);
  }
  if (isRunView()) { S.mode = "author"; store.set("mode", "author"); if (location.hash === "#run") history.replaceState(null, "", "#"); }
  await openRepair(chat.id);
}
async function openRepair(cid) {
  await openChat(cid);
  const p = S.chat?.id === cid && S.chat.pending;
  if (p) { delete S.chat.pending; sendChat(p); }
}

// ------------------------------------------------------------------ Projects
// A Project page: its own Scripts, then the general ones already run on it ("Recently used here"), nothing else.
async function openProject(id) {
  try { S.project = await api.get(`/api/apps/${S.appId}/projects/${encodeURIComponent(id)}`); } catch (e) { return toast(e.message, "bad"); }
  S.view = "project"; renderMain(); renderSidebar();
}
function renderProjectView() {
  const pg = S.project; if (!pg) { S.view = "chat"; return renderMain(); }
  const p = pg.project;
  const row = (x, here) => `<div class="rev-row"><span class="t" data-pj-open="${esc(x.id)}" style="cursor:pointer">${esc(x.title)}</span>
      ${here ? `<span class="acts"><button class="btn sm ghost" data-pj-run="${esc(x.id)}">Run on this Project</button></span>` : ""}</div>`;
  $("#main").innerHTML = `${headBar(`${icon("folder")}<h2>${esc(p.name)}</h2>
      <button class="btn ghost" id="pjMore" title="Path, playground, forget">More</button>
      <button class="btn primary" id="pjNew">${icon("plus")}New script</button>`, "bordered")}
    <div class="view"><div class="steps-page">
      ${pg.scripts.length ? `<div class="panel-list">${pg.scripts.map(x => row(x, false)).join("")}</div>` : `<div class="hint">No Scripts for this Project yet: New script describes one.</div>`}
      ${pg.recent.length ? `<div class="form-group-head">Recently used here</div><div class="panel-list">${pg.recent.map(x => row(x, true)).join("")}</div>` : ""}
    </div></div>`;
  bindHead();
  $("#pjNew").onclick = () => newChat(null, true, p.id);
  $("#pjMore").onclick = e => openProjectMenu(e.currentTarget, p);
  $$("[data-pj-open]").forEach(el => el.onclick = () => openSteps(el.dataset.pjOpen));
  $$("[data-pj-run]").forEach(el => el.onclick = () => openSteps(el.dataset.pjRun, p.id));
}
function openProjectMenu(anchor, p) {
  const m = openMenu(anchor, `<div class="mi" style="cursor:default" title="${esc(p.path)}">${esc(p.path)}</div>
    <div class="mi" data-pj-act="play">${p.playground ? "Not the playground" : "Use as the playground (the Sandbox for Test runs)"}</div>
    <div class="mi" data-pj-act="forget">Forget this Project</div>`);
  $$("[data-pj-act]", m).forEach(el => el.onclick = async () => {
    closeMenu();
    const url = `/api/apps/${S.appId}/projects/${encodeURIComponent(p.id)}`;
    try {
      if (el.dataset.pjAct === "play") { await api.post(url, { playground: !p.playground }); await loadProjects(); return openProject(p.id); }
      if (!confirm(`Forget the Project "${p.name}"? Its files stay.`)) return;
      await api.del(url); await loadProjects(); S.project = null; S.view = "chat"; render();
    } catch (e) { toast(e.message, "bad"); }
  });
}
function openProjectModal() {
  modal(`${modalHead("Import a Project", "folder")}<div class="modal-body">
      <label class="field"><span>Path</span><div class="input-row"><input class="input" id="pjPath" placeholder="The project's folder or file">
        <button class="btn" id="pjBrowse">${icon("folder")}Browse</button></div></label>
      <label class="field"><span>Name <span class="opt">· optional</span></span><input class="input" id="pjName"></label>
      <label class="check-line"><input type="checkbox" id="pjPlay">Playground: a throwaway copy the agent and Test runs may change freely</label>
    </div><div class="modal-foot"><button class="btn ghost" data-close-modal>Cancel</button><button class="btn primary" id="pjSave">Import</button></div>`);
  $("#pjBrowse").onclick = () => pick("folder", $("#pjPath"));
  $("#pjSave").onclick = async () => {
    let p;
    try { p = await api.post(`/api/apps/${S.appId}/projects`, { path: $("#pjPath").value.trim(), name: $("#pjName").value.trim(), playground: $("#pjPlay").checked }); }
    catch (e) { return toast(e.message, "bad"); }
    closeModal(); await loadProjects(); openProject(p.id);
  };
}

// ------------------------------------------------------------------ Run view (Operators)
// Published Scripts only, their form and Run; no chats, code, revisions or Exploration.
function setMode(mode) {
  S.mode = mode; store.set("mode", mode);
  S.openSteps = null; S.view = mode === "run" ? "steps" : "chat";
  if (mode === "run") history.replaceState(null, "", "#run"); else if (location.hash === "#run") history.replaceState(null, "", "#");
  loadPublished().then(render);
}
async function loadPublished() { try { S.published = (await api.get(`/api/apps/${S.appId}/published`)).scripts; } catch { S.published = []; } }
function renderRunSidebar() {
  const sb = $("#sidebar"), a = curApp();
  const items = S.published.map(x => `<div class="item ${S.openSteps?.id === x.id ? "on" : ""}" data-run-script="${esc(x.id)}" title="${esc(x.title)}"><span class="t">${esc(x.title)}</span></div>`).join("")
    || `<div class="side-empty">No published Scripts yet.</div>`;
  sb.innerHTML = `
    <div class="sb-top"><div class="brand"><img src="/icon.svg" alt=""><span>uiagent <b>Run</b></span></div>
      <button class="icon-btn" id="sbHide" title="Hide sidebar">${icon(S.settings.sidebar === "left" ? "panelL" : "panel")}</button></div>
    ${a ? `<button class="app-switch" id="appSwitch" title="Switch app"><div class="app-avatar" style="background:${avatarColor(a.id)}">${esc(initials(a.name))}</div>
      <div class="meta"><div class="name">${esc(a.name)}</div></div>${icon("updown")}</button>` : ""}
    <div class="sb-scroll"><div class="sb-section"><div class="sb-head">Scripts</div>${items}</div></div>
    <div class="sb-bottom"><button class="btn sm ghost" id="leaveRun" title="Back to Studio (authoring)">Studio</button></div>`;
  $("#sbHide", sb).onclick = () => { store.set("sbCollapsed", true); applyLayout(); renderMain(); };
  const sw = $("#appSwitch", sb);
  if (sw) sw.onclick = e => { const m = openMenu(e.currentTarget, S.apps.map(x => `<div class="mi" data-app="${esc(x.id)}">${esc(x.name)}</div>`).join(""));
    $$("[data-app]", m).forEach(el => el.onclick = async () => { closeMenu(); await selectApp(el.dataset.app); }); };
  $("#leaveRun", sb).onclick = () => setMode("author");
  $$("[data-run-script]", sb).forEach(el => el.onclick = () => openSteps(el.dataset.runScript));
}

// ------------------------------------------------------------------ App Model view
function showModel() { S.view = "model"; renderMain(); renderSidebar(); }
function renderModel() {
  const m = $("#main"), sum = S.summary || {}, a = curApp();
  m.innerHTML = `${headBar(`${icon("book")}<h2>App Model</h2><span class="path" title="${esc(sum.model_dir)}">${esc(sum.model_dir || "")}</span>`)}<div class="view" id="view"></div>`;
  bindHead();
  $("#headRight").insertAdjacentHTML("afterbegin", `<button class="btn ghost" id="kbReveal">${icon("folder")}Open folder</button>
    <button class="btn ghost" id="kbRefresh">${icon("refresh")}Refresh</button><button class="btn primary" id="kbExplore">${icon("compass")}Explore…</button>`);
  $("#kbRefresh").onclick = async () => { await loadSummary(); renderModel(); renderSidebar(); };
  $("#kbRefresh").insertAdjacentHTML("beforebegin", `<button class="btn ghost ${S.kbDetails ? "on" : ""}" id="kbDetails" title="Counts and the Knowledge status">Details</button>`);
  $("#kbDetails").onclick = () => { S.kbDetails = !S.kbDetails; renderModel(); };   // counts only when asked (ticket 11)
  $("#kbExplore").onclick = openExplore;
  $("#kbReveal").onclick = () => api.post(`/api/apps/${S.appId}/reveal`).catch(e => toast(e.message, "bad"));
  $("#kbReveal").insertAdjacentHTML("afterend", `<a class="btn ghost" id="kbExport" href="/api/apps/${encodeURIComponent(S.appId)}/model/export" download title="The whole App Model as one file, with the app version">Export</a>
    <button class="btn ghost" id="kbImport" title="Merge an exported App Model into this one; the better-known version of each item wins">Import…</button>`);
  $("#kbImport").onclick = () => {   // App Model exchange (explore/exchange.py): raw zip body, merged on the server
    const f = Object.assign(document.createElement("input"), { type: "file", accept: ".zip" });
    f.onchange = async () => {
      if (!f.files[0]) return;
      const r = await fetch(`/api/apps/${S.appId}/model/import`, { method: "POST", headers: { "X-Studio": "1", "Content-Type": "application/zip" }, body: await f.files[0].arrayBuffer() });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) return toast(d.error || r.statusText, "bad");
      toast(`Imported (app version ${d.manifest?.app_version || "unknown"}): ${d.added} added, ${d.upgraded} upgraded, ${d.kept} kept`);
      await loadSummary(); renderModel(); renderSidebar();
    };
    f.click();
  };
  const v = $("#view");
  if (sum.error) { v.innerHTML = `<div class="empty"><h2>Could not read the App Model</h2><p>${esc(sum.error)}</p></div>`; return; }
  const ss = sum.state_status || {}, fs = sum.frontier_status || {};
  const caps = sum.capabilities || [], pages = sum.pages || [];
  const top = !S.kbDetails ? "" : `<div class="kb-top">
      <div class="tiles">
        <div class="tile"><div class="v">${sum.states || 0}</div><div class="k">${icon("layers")}States</div></div>
        <div class="tile"><div class="v">${(ss.described || 0) + (ss.verified || 0)}</div><div class="k"><span class="dot s-described"></span>States described</div></div>
        <div class="tile"><div class="v">${caps.filter(c => c.status === "verified").length}<span style="font-size:14px;color:var(--faint)"> / ${caps.length}</span></div><div class="k"><span class="dot s-verified"></span>Capabilities verified</div></div>
        <div class="tile"><div class="v">${fs.unknown || 0}</div><div class="k"><span class="dot s-unknown"></span>Frontier left</div></div>
        <div class="tile"><div class="v">${fs.pruned || 0}</div><div class="k"><span class="dot s-pruned"></span>Pruned by Triage</div></div>
      </div>
      <div class="legend"><b>Knowledge status</b>${coverageBar(sum, "bigbar")}${STATUS_ORDER.map(s => `<span><span class="dot s-${s}"></span>${s}</span>`).join("")}</div>
    </div>`;
  if (!sum.states && !pages.length && !caps.length) {
    v.innerHTML = `<div class="kb">${top}<div class="empty">${icon("compass", "big")}<h2>The App Model of ${esc(a.name)} is empty</h2>
      <p>Exploration fills it: a Survey reads ${a.docs_dir ? "your docs and " : ""}the app's menus and safe dialogs, Describe writes a Screen card per State, and Practice proves Capabilities in a Sandbox.
      Meanwhile the agent can still look at the live app with the tools you allow in a chat.</p>
      <button class="btn primary" id="kbExplore2">${icon("compass")}Explore ${esc(a.name)}…</button>${pipelineHtml()}</div></div>`;
    $("#kbExplore2").onclick = openExplore; return;
  }
  const sec = (title, items) => items.length ? `<div class="group-head"><span>${title}</span><span class="count">${items.length}</span></div>${items.join("")}` : "";
  const node = (path, label, status, ic) => `<div class="kb-node ${S.kbPage === path ? "on" : ""}" data-page="${esc(path)}">${status ? `<span class="dot s-${esc(status)}" title="${esc(status)}"></span>` : icon(ic)}<span>${esc(label)}</span></div>`;
  const tree = [
    sec("App index", pages.filter(p => p.kind === "index").map(p => node(p.path, "index.md", null, "book"))),
    sec("Area guides", pages.filter(p => p.kind === "area").map(p => node(p.path, p.title, p.status, "folder"))),
    sec("Capabilities", caps.map(c => node(c.path, c.title, c.status))),
    sec("Screen cards", pages.filter(p => p.kind === "screen").map(p => node(p.path, p.title, p.status || "described"))),
  ].join("");
  if (!S.kbPage) S.kbPage = pages.find(p => p.kind === "index")?.path || caps[0]?.path || pages[0]?.path;
  v.innerHTML = `<div class="kb">${top}<div class="kb-body"><div class="kb-tree">${tree}</div><div class="kb-reader" id="reader"></div></div></div>`;
  $$(".kb-node", v).forEach(n => n.onclick = () => { S.kbPage = n.dataset.page; $$(".kb-node", v).forEach(x => x.classList.toggle("on", x === n)); loadPage(); });
  loadPage();
}
async function loadPage() {
  const r = $("#reader"); if (!r || !S.kbPage) return;
  try {
    const pg = await api.get(`/api/apps/${S.appId}/page?path=${encodeURIComponent(S.kbPage)}`);
    r.innerHTML = `<div class="crumbs">${esc(pg.path)}</div>` + (pg.path.endsWith(".json") ? capabilityHtml(pg.text) : `<div class="prose">${window.renderMarkdown(pg.text)}</div>`);
    $$("a.doc-link", r).forEach(a => a.onclick = () => {
      const base = S.kbPage.includes("/") ? S.kbPage.slice(0, S.kbPage.lastIndexOf("/") + 1) : "";
      const out = [];
      for (const p of (base + a.dataset.path.split("#")[0]).split("/")) p === ".." ? out.pop() : p && p !== "." && out.push(p);
      S.kbPage = out.join("/"); renderModel();
    });
    const ask = $("#capAsk", r);
    if (ask) ask.onclick = () => {
      const title = $("h1", r)?.textContent || "this Capability", page = S.kbPage;
      newChat();
      const t = $("#prompt"); t.value = `Write a Script from the Capability "${title}" (${page}), with its parameters exposed.`; autoGrow(t); t.focus();
    };
  } catch (e) { r.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
}
function capabilityHtml(text) {
  let c; try { c = JSON.parse(text); } catch { return `<pre class="console">${esc(text)}</pre>`; }
  const params = c.params || {};
  const step = s => `<li><span class="do">${esc(s.do || s.action || "")}</span><span class="tg">${esc(s.target || s.value || "")}${s.target && s.value ? ` = ${esc(s.value)}` : ""}</span></li>`;
  return `<div class="prose"><h1>${esc(c.title || c.name || "Capability")}</h1>
    <p><span class="badge s-${esc(c.status || "seen")}">${esc(c.status || "seen")}</span>
    ${c.verified_on ? ` <span class="badge">verified on ${esc(c.verified_on.app_version || "")} · ${esc(c.verified_on.date || "")}${c.verified_on.sandbox ? " · Sandbox: " + esc(c.verified_on.sandbox) : ""}</span>` : ""}</p>
    ${c.description ? `<p>${esc(c.description)}</p>` : ""}
    ${Object.keys(params).length ? `<h3>Params</h3><div class="table-wrap"><table><thead><tr><th>Name</th><th>Default</th></tr></thead><tbody>${Object.entries(params).map(([k, v]) => `<tr><td><code>${esc(k)}</code></td><td>${esc(typeof v === "object" ? JSON.stringify(v) : v)}</td></tr>`).join("")}</tbody></table></div>` : ""}
    ${(c.preconditions || []).length ? `<h3>Preconditions</h3><ul>${c.preconditions.map(p => `<li>${esc(typeof p === "string" ? p : JSON.stringify(p))}</li>`).join("")}</ul>` : ""}
    <h3>Steps</h3></div><ol class="cap-steps">${(c.steps || []).map(step).join("")}</ol>
    ${c.postcondition ? `<div class="prose"><h3>Postcondition</h3><pre class="console">${esc(JSON.stringify(c.postcondition, null, 1))}</pre></div>` : ""}
    <div class="btn-row" style="margin-top:14px"><button class="btn" id="capAsk">${icon("chat")}New chat: write a Script from this Capability</button></div>`;
}

// ------------------------------------------------------------------ modals
function modal(inner, cls = "") {
  closeModal();
  const back = html(`<div class="modal-back"><div class="modal ${cls}">${inner}</div></div>`);
  back.onmousedown = e => { if (e.target === back) closeModal(); };
  $("#modalRoot").append(back);
  $$("[data-close-modal]", back).forEach(b => b.onclick = closeModal);
  return back;
}
function closeModal() { $("#modalRoot").innerHTML = ""; }
const modalHead = (title, ic) => `<div class="modal-head">${icon(ic)}<h2>${esc(title)}</h2><button class="icon-btn" data-close-modal>${icon("x")}</button></div>`;

async function pick(kind, input) {
  try { const r = await api.post("/api/pick", { kind, start: input.value }); if (r.path) { input.value = r.path; input.dispatchEvent(new Event("input")); } }
  catch (e) { toast(e.message, "bad"); }
}

// "Add an app": type the program's name, pick one of the programs found on this PC (store.find_programs: Start menu,
// App Paths, PATH, Store apps, Settings). The technical fields stay under Details, filled in by the pick.
// Documentation is never picked per app: it lives in the one docs folder (Settings), under the app's id.
function openAppModal(a) {
  const isNew = !a; a = a || {};
  const m = modal(`${modalHead(isNew ? "Add an app" : `App settings · ${a.name}`, "app")}
    <div class="modal-body">
      ${isNew ? `<div class="search big">${icon("search")}<input class="input" id="aFind" placeholder="Type the program's name: Notepad, Eclipse, Settings…" autocomplete="off"></div>
      <div class="pick-list" id="aFound"></div>` : ""}
      <details class="details" id="aDetails" ${isNew ? "" : "open"}><summary>${isNew ? "Details (filled in for you)" : "Details"}</summary>
        <div class="details-body">
          <label class="field"><span>Executable</span><div class="input-row"><input class="input" id="aExe" placeholder="C:\\Program Files\\Vendor\\App\\app.exe  or  ms-settings:" value="${esc(a.exe || "")}">
            <button class="btn" data-pick="file" data-for="aExe">${icon("folder")}Browse</button></div></label>
          <div class="two">
            <label class="field"><span>Name</span><input class="input" id="aName" placeholder="Eclipse" value="${esc(a.name || "")}"></label>
            <label class="field"><span>Process</span><input class="input" id="aProc" placeholder="eclipse.exe" value="${esc(a.process || "")}"></label>
          </div>
          <label class="field"><span>Main window title (regex)</span><input class="input" id="aWin" placeholder="Eclipse" value="${esc(a.window || "")}"></label>
          <label class="field"><span>App Model folder</span><div class="input-row"><input class="input" id="aModel" placeholder="default: %LOCALAPPDATA%\\uiagent\\models\\&lt;app&gt;" value="${esc(a.model_dir || "")}">
            <button class="btn" data-pick="folder" data-for="aModel">${icon("folder")}Browse</button></div></label>
          <small class="muted-line">Documentation: ${a.docs_dir ? `<code>${esc(a.docs_dir)}</code>` : `the app's folder in the documentation folder (Settings)`}</small>
        </div></details>
    </div>
    <div class="modal-foot">${isNew ? "" : `<button class="btn ghost danger left" id="aDelete">${icon("trash")}Remove from Studio</button>`}
      <button class="btn" data-close-modal>Cancel</button><button class="btn primary" id="aSave" ${isNew ? "disabled" : ""}>${isNew ? "Add app" : "Save"}</button></div>`);
  $$("[data-pick]", m).forEach(b => b.onclick = () => pick(b.dataset.pick, $("#" + b.dataset.for)));
  const fill = r => { $("#aExe").value = r.exe; $("#aName").value = r.name; $("#aProc").value = r.process; $("#aWin").value = r.window;
    $("#aSave").disabled = false; };
  const canSave = () => { $("#aSave").disabled = !($("#aExe").value.trim() && $("#aName").value.trim()); };
  $("#aExe").oninput = () => {
    const exe = $("#aExe").value.trim().replace(/^"|"$/g, ""), base = exe.split(/[\\/]/).pop();
    if (base && !/^[a-z][a-z0-9+.-]+:/i.test(exe)) {   // a URI (ms-settings:) names no process
      const nice = base.replace(/\.(exe|lnk|bat|cmd)$/i, "").replace(/[-_]/g, " ").replace(/\b\w/g, c => c.toUpperCase());
      for (const [id, val] of [["aProc", base], ["aName", nice], ["aWin", nice]]) {
        const el = $("#" + id); if (!el.value || el.dataset.auto) { el.value = val; el.dataset.auto = 1; }
      }
    }
    canSave();
  };
  ["aProc", "aName", "aWin"].forEach(id => $("#" + id).addEventListener("keydown", e => delete e.target.dataset.auto));
  $("#aName").addEventListener("input", canSave);
  const find = $("#aFind");
  if (find) {
    let timer = null, seq = 0;
    find.oninput = () => {
      clearTimeout(timer);
      const q = find.value.trim(), box = $("#aFound");
      if (q.length < 2) { box.innerHTML = ""; return; }
      box.innerHTML = `<div class="side-empty">${icon("refresh", "spin")} Looking for “${esc(q)}”…</div>`;
      timer = setTimeout(async () => {
        const my = ++seq;
        let found = [];
        try { found = (await api.get(`/api/programs?q=${encodeURIComponent(q)}`)).programs; } catch (e) { return toast(e.message, "bad"); }
        if (my !== seq) return;
        box.innerHTML = found.length ? found.map((r, i) => `<button class="pick-row" data-i="${i}" title="${esc(r.exe)}">
            <div class="app-avatar" style="background:${avatarColor(r.name.toLowerCase())}">${esc(initials(r.name))}</div>
            <div class="meta"><div class="name">${esc(r.name)}</div><div class="sub">${esc(r.source)} · ${esc(r.exe)}</div></div></button>`).join("")
          : `<div class="side-empty">Nothing found for “${esc(q)}”. Open Details and Browse to its .exe.</div>`;
        $$(".pick-row", box).forEach(b => b.onclick = () => {
          $$(".pick-row", box).forEach(x => x.classList.toggle("on", x === b)); fill(found[+b.dataset.i]);
        });
        if (found.length === 1) $(".pick-row", box).click();
      }, 250);
    };
  }
  $("#aSave").onclick = async () => {
    try {
      const rec = await api.post("/api/apps", { id: a.id, created: a.created, name: $("#aName").value, exe: $("#aExe").value, process: $("#aProc").value,
        window: $("#aWin").value, model_dir: $("#aModel").value, research: isNew });
      S.apps = (await api.get("/api/state")).apps; closeModal();
      await selectApp(rec.id); toast(isNew ? `${rec.name} added` : "Saved");
      if (rec.job) followJob(rec.job);   // a never-explored app: web research, then a Survey (ticket 12)
    } catch (e) { toast(e.message, "bad"); }
  };
  const del = $("#aDelete");
  if (del) del.onclick = async () => {
    if (!confirm(`Remove ${a.name} from Studio? Its App Model and Scripts stay on disk in ${a.model_dir}.`)) return;
    await api.del(`/api/apps/${a.id}`); S.apps = (await api.get("/api/state")).apps; closeModal();
    selectApp(S.apps[0]?.id || null);
  };
  setTimeout(() => (isNew ? $("#aFind") : $("#aName")).focus(), 30);
}

// Connecting Copilot (studio/connect.py; the same routes as `uiagent provider connect|disconnect copilot`): personal
// (github.com, also company seats there) or enterprise (a GHE.com host), device flow with the code shown here, or a token.
S.copilotKind = null; S.copilotFlow = null;
const flowFinal = f => ["connected", "failed", "expired", "cancelled", "none"].includes(f?.state);
function flowBox(f) {
  if (!f || f.state === "none") return "";
  const live = !flowFinal(f);
  return `<div class="field" id="cFlow"><span>Device flow · ${esc(f.state)}</span>
    <div class="hint">${esc(f.do)}</div>
    ${f.parsed && live ? `<div class="btn-row"><code style="font-size:20px;letter-spacing:2px">${esc(f.code)}</code>
      <button class="btn" id="cCopyCode">${icon("copy")}Copy code</button>
      <a class="btn primary" href="${esc(f.url)}" target="_blank" rel="noopener">${icon("external")}Open ${esc(f.url)}</a></div>` : ""}
    ${live ? `<div class="btn-row"><button class="btn ghost" id="cFlowCancel">Cancel</button></div>` : ""}</div>`;
}
async function followFlow() {
  while ($(".modal") && S.copilotFlow && !flowFinal(S.copilotFlow)) {
    try { S.copilotFlow = await api.get("/api/providers/copilot/connect?wait=10"); } catch (e) { toast(e.message, "bad"); return; }
    const box = $("#cFlow"); if (box) box.outerHTML = flowBox(S.copilotFlow) || "<div id=\"cFlow\"></div>";
    bindFlow();
  }
  if (S.copilotFlow?.state === "connected") { toast(S.copilotFlow.do); $("[data-verify=copilot]")?.click(); }
}
function bindFlow() {
  const cc = $("#cCopyCode"); if (cc) cc.onclick = () => navigator.clipboard.writeText(S.copilotFlow.code).then(() => toast("Code copied"));
  const fc = $("#cFlowCancel"); if (fc) fc.onclick = async () => { S.copilotFlow = await api.post("/api/providers/copilot/connect/cancel").catch(e => (toast(e.message, "bad"), S.copilotFlow)); if ($(".modal")) openSettings(); };
}

function openSettings() {
  const host = S.settings.copilot_host || "";
  const kind = S.copilotKind || (host ? "enterprise" : "personal");
  const card = p => {
    const st = S.providers[p] || {}, info = PROVIDERS[p];
    const on = p === "copilot" ? ["connected", "not connected"] : ["signed in", "signed out"];
    const badge = st.installed === false ? `<span class="badge s-failing">not installed</span>` : st.signed_in ? `<span class="badge s-verified">${icon("check")}${on[0]}</span>` : st.signed_in === false ? `<span class="badge s-pruned">${on[1]}</span>` : `<span class="badge">checking…</span>`;
    const rows = [];
    if (st.account) rows.push(["Account", st.account]);
    if (p === "copilot" && st.kind) rows.push(["Kind", st.kind]);
    if (p === "copilot") rows.push(["Host", st.host || "https://github.com"]);
    if (p === "copilot" && st.source) rows.push(["Program", `${st.version || "?"} (${st.source})`]);
    if (st.plan) rows.push(["Plan", st.plan]);
    if (st.verified) rows.push(["Checked", `session opened · ${st.models} models: ${(st.model_ids || []).join(", ")}`]);
    if (st.detail) rows.push(["Detail", st.detail]);
    return `<div class="prov-card" data-card="${p}">
      <div class="prov-top"><div class="prov-logo" style="background:${info.color}">${info.mark}</div>
        <div><h3>${info.name}</h3><div class="sub">${p === "copilot" ? "Copilot CLI · github.com, Enterprise Cloud, ghe.com" : "Claude Code CLI · Claude plan or API key"}</div></div>${badge}</div>
      ${rows.length ? `<dl class="kv">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}
      ${p === "copilot" && st.installed === false ? `
        <div class="btn-row"><button class="btn primary" id="cInstall">${icon("save")}Install Copilot CLI</button></div>
        <small>Downloads GitHub's Copilot CLI (about 150 MB) into uiagent's own folder, checked by its checksum. Same as <code>uiagent provider install copilot</code>.</small>` : ""}
      ${p === "copilot" && st.installed !== false ? `
        <div class="field"><span>Account</span><div class="seg" style="justify-self:start" id="cKind">
          <button data-kind="personal" class="${kind === "personal" ? "on" : ""}">Personal or company on github.com</button><button data-kind="enterprise" class="${kind === "enterprise" ? "on" : ""}">Enterprise on GHE.com</button></div>
          <small>${kind === "personal" ? "Free, Pro, Pro+, and company seats on github.com (Business, Enterprise, Enterprise Managed Users)." : "A company with data residency signs in on its own host. GitHub Enterprise Server: the Copilot seat is on github.com or GHE.com, so choose that."}</small></div>
        <label class="field" ${kind === "enterprise" ? "" : "hidden"}><span>GHE.com host</span><input class="input" id="cHost" placeholder="https://YOUR-ORG.ghe.com" value="${esc(host)}"></label>
        <div class="btn-row"><button class="btn primary" id="cConnect">${icon("key")}Connect</button>
          <button class="btn" id="cTokenToggle">${icon("key")}Use a token</button>
          <button class="btn ghost" data-verify="copilot">${icon("refresh")}Test connection</button>
          ${st.signed_in ? `<button class="btn ghost danger" id="cDisconnect">Disconnect</button>` : ""}</div>
        ${flowBox(S.copilotFlow)}
        <div id="cTokenBox" hidden class="field"><span>Fine-grained personal access token</span><div class="input-row"><input class="input" id="cToken" type="password" placeholder="github_pat_…">
          <button class="btn" id="cTokenSave">Save to credential store</button></div>
          <small>Needs the "Copilot Requests" permission; classic <code>ghp_</code> tokens are not supported. Copilot CLI stores it in the Windows credential store, never Studio.</small></div>` : ""}
      ${p === "copilot" ? ""
      : `<div class="btn-row"><button class="btn primary" data-login="claude">${icon("external")}Sign in</button>
          <button class="btn ghost" data-verify="claude">${icon("refresh")}Refresh</button>
          ${st.signed_in ? `<button class="btn ghost danger" id="claudeLogout">Sign out</button>` : ""}</div>`}
    </div>`;
  };
  const m = modal(`${modalHead("Settings", "gear")}
    <div class="modal-body">
      <div class="hint">Studio never sees your password or API key: each CLI signs in by itself and keeps its token in the Windows credential store.
        Copilot: <b>Connect</b> shows a code to enter on GitHub's page. Claude: sign-in opens a console window; finish there, then press <b>Refresh</b>.</div>
      <div class="two" style="align-items:start">${card("copilot")}${card("claude")}</div>
      <label class="field"><span>Documentation folder (all apps)</span><div class="input-row"><input class="input" id="sDocs" placeholder="%LOCALAPPDATA%\\uiagent\\docs" value="${esc(S.settings.docs_root || "")}">
        <button class="btn" data-pick="folder" data-for="sDocs">${icon("folder")}Browse</button></div>
        <small>One place for every app's documentation: each app gets its own subfolder, named after the app. Apps added later use it.</small></label>
      <div class="field"><span>Sidebar</span><div class="seg" style="justify-self:start" id="sbSide">
        <button data-side="left" class="${S.settings.sidebar === "left" ? "on" : ""}">Left</button><button data-side="right" class="${S.settings.sidebar !== "left" ? "on" : ""}">Right</button></div></div>
      <div class="field"><span>Tools for new chats</span><small>${(S.settings.tools || []).length} of ${S.tools.length} uiagent tools: ${esc((S.settings.tools || []).join(", ") || "none")}. Change them from a chat's Tools menu with "Use for new chats".</small></div>
    </div>
    <div class="modal-foot"><span class="left" style="color:var(--faint);font-size:12px">uiagent Studio · local server on ${esc(location.host)}</span><button class="btn" data-close-modal>Done</button></div>`, "wide");
  const rerender = () => { if ($(".modal")) openSettings(); };
  const copilotHost = () => kind === "enterprise" ? ($("#cHost")?.value.trim() || "") : "";
  $$("#cKind [data-kind]", m).forEach(b => b.onclick = () => { S.copilotKind = b.dataset.kind; rerender(); });
  const ci = $("#cInstall", m);
  if (ci) ci.onclick = async () => {
    ci.disabled = true; ci.innerHTML = `${icon("refresh", "spin")}Installing… (150 MB)`;
    try { const r = await api.post("/api/providers/copilot/install"); S.providers.copilot = r.status; toast(`Copilot CLI ${r.version} installed`); }
    catch (e) { toast(e.message, "bad"); }
    renderSidebar(); rerender();
  };
  const cn = $("#cConnect", m);
  if (cn) cn.onclick = async () => {
    const body = { host: copilotHost() };
    if (kind === "enterprise" && !body.host) { toast("Type the GHE.com host, such as https://YOUR-ORG.ghe.com", "bad"); return; }
    cn.disabled = true;
    try { S.copilotFlow = await api.post("/api/providers/copilot/connect", body); }
    catch (e) {
      if (e.status === 409 && confirm(`${e.message}\n\nConnect again?`)) {
        try { S.copilotFlow = await api.post("/api/providers/copilot/connect", { ...body, again: true }); } catch (e2) { toast(e2.message, "bad"); }
      } else if (e.status !== 409) toast(e.message, "bad");
    }
    S.settings.copilot_host = body.host; rerender(); followFlow();
  };
  const cd = $("#cDisconnect", m);
  if (cd) cd.onclick = async () => {
    try { const r = await api.post("/api/providers/copilot/disconnect"); toast(`Disconnected ${r.removed.join(", ")}`); S.copilotFlow = null; }
    catch (e) { toast(e.message, "bad"); }
    try { S.providers.copilot = await api.get("/api/providers/copilot/status"); } catch (e) { /* shown on the card */ }
    renderSidebar(); rerender();
  };
  bindFlow();
  if (!S.copilotFlow && S.providers.copilot?.installed !== false)      // a flow started by `provider connect copilot`
    api.get("/api/providers/copilot/connect").then(f => { if (!flowFinal(f)) { S.copilotFlow = f; rerender(); followFlow(); } }).catch(() => {});
  $$("[data-login]", m).forEach(b => b.onclick = async () => {
    const p = b.dataset.login;
    try {
      await api.post(`/api/providers/${p}/login`, {});
      toast("Finish signing in in the console window, then refresh.");
    } catch (e) { toast(e.message, "bad"); }
  });
  $$("[data-verify]", m).forEach(b => b.onclick = async () => {
    const p = b.dataset.verify; b.disabled = true; b.innerHTML = `${icon("refresh", "spin")}Checking…`;
    try {
      if (p === "copilot" && copilotHost() !== (S.settings.copilot_host || "")) await saveSettings({ copilot_host: copilotHost() });
      S.providers[p] = await api.get(`/api/providers/${p}/status${p === "copilot" ? "?deep=1" : ""}`);
      if (p === "copilot" && S.providers.copilot.signed_in) { S.models.copilot = []; loadModels("copilot"); }
    } catch (e) { S.providers[p] = { ...S.providers[p], signed_in: false, detail: e.message }; }
    renderSidebar(); if (S.view === "chat") renderComposer(); rerender();
  });
  const tt = $("#cTokenToggle", m); if (tt) tt.onclick = () => { $("#cTokenBox").hidden = !$("#cTokenBox").hidden; $("#cToken").focus(); };
  const ts = $("#cTokenSave", m);
  if (ts) ts.onclick = async () => {
    try { await api.post("/api/providers/copilot/token", { token: $("#cToken").value, host: copilotHost() }); $("#cToken").value = ""; toast("Token stored. Testing…"); $("[data-verify=copilot]").click(); }
    catch (e) { toast(e.message, "bad"); }
  };
  const lo = $("#claudeLogout", m);
  if (lo) lo.onclick = async () => { await api.post("/api/providers/claude/logout").catch(e => toast(e.message, "bad")); await refreshClaude(); };
  $$("[data-side]", m).forEach(b => b.onclick = async () => { await saveSettings({ sidebar: b.dataset.side }); applyLayout(); render(); rerender(); });
  $$("[data-pick]", m).forEach(b => b.onclick = () => pick(b.dataset.pick, $("#" + b.dataset.for)));
  const sd = $("#sDocs", m);
  sd.onchange = sd.oninput = () => { clearTimeout(sd._t); sd._t = setTimeout(() => saveSettings({ docs_root: sd.value.trim() }), 400); };
}

// ------------------------------------------------------------------ Exploration jobs (studio/jobs.py, tickets 11-12)
// Nothing runs before the user's OK: Explore asks for a plan (an estimate), Start runs it. A running job is one line
// (#jobLine, bottom of the window); a click opens its report. Focused Explorations are planned in a chat.
function openExplore() {
  const a = curApp();
  let mode = "general";
  const m = modal(`${modalHead(`Explore ${a.name}`, "compass")}
    <div class="modal-body">
      <div class="mode-cards">
        <div class="mode-card on" data-mode="general"><b>The whole app</b>Survey, Triage and Describe everywhere it is safe.</div>
        <div class="mode-card" data-mode="survey"><b>Survey only</b>Menus and safe dialogs, read-only. No LLM, no tokens.</div>
        <div class="mode-card" data-mode="chat"><b>One area</b>Describe it in a chat; the agent proposes a Goal and what to skip.</div>
      </div>
      <details class="field"><summary>Limits</summary><div class="two" style="grid-template-columns:repeat(2,1fr)">
        <label class="field"><span>Actions</span><input class="input" id="eActions" type="number" placeholder="default" min="5"></label>
        <label class="field"><span>Time (min)</span><input class="input" id="eMin" type="number" placeholder="default" min="1"></label></div></details>
      <div id="eResult"></div>
    </div>
    <div class="modal-foot"><button class="btn" data-close-modal>Cancel</button><button class="btn primary" id="eRun">Estimate</button></div>`);
  $$(".mode-card", m).forEach(c => c.onclick = () => { mode = c.dataset.mode; $$(".mode-card", m).forEach(x => x.classList.toggle("on", x === c)); $("#eResult").innerHTML = ""; $("#eRun").textContent = mode === "chat" ? "Open a chat" : "Estimate"; });
  $("#eRun").onclick = async () => {
    if (mode === "chat") {
      closeModal(); newChat();
      const t = $("#prompt"); t.value = "Explore only this part of the app: "; autoGrow(t); t.focus(); return;
    }
    const budget = {}; if (+$("#eActions").value) budget.actions = +$("#eActions").value; if (+$("#eMin").value) budget.seconds = 60 * $("#eMin").value;
    try {
      const { job } = await api.post(`/api/apps/${S.appId}/explore`, { mode, budget });
      $("#eResult").innerHTML = `<div class="hint">${esc(job.estimate.text)} Nothing is clicked until you press Start.</div>`;
      const run = $("#eRun"); run.innerHTML = `${icon("play")}Start`;
      run.onclick = async () => { await startJob(job); closeModal(); };
      $("[data-close-modal]", m.querySelector(".modal-foot")).onclick = () => { api.post(jobUrl(job, "cancel")).catch(() => {}); closeModal(); };
    } catch (e) { $("#eResult").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  };
}
const jobUrl = (job, rest = "") => `/api/apps/${encodeURIComponent(job.app)}/jobs/${encodeURIComponent(job.id)}${rest ? "/" + rest : ""}`;
// An Exploration asks before it works in the user's own copy or starts the app with the user's own settings
// (studio/jobs.py `_asks`, docs/background.md "Jobs never take the user's app").
async function startJob(job, answers = {}) {
  try { const r = await api.post(jobUrl(job, "start"), answers); followJob(r.job); }
  catch (e) {
    if (e.data?.user_desktop) {
      if (confirm(`${e.message}.\n\nExplore in that copy anyway? It clicks through its menus and dialogs, and may change ` +
                  "what is open there. (To explore away from your screen, end this engine and start one with uiagent " +
                  "engine start --background.)")) await startJob(job, { ...answers, use_open: true });
      return;
    }
    if (e.data?.already_open) { if (secondInstance(e)) await startJob(job, { ...answers, new_instance: true }); return; }
    if (e.data?.no_playground) {
      if (confirm(`${e.data.no_playground.warning}.\n\nStart it with your own settings anyway?`))
        await startJob(job, { ...answers, confirm_real: true });
      return;
    }
    toast(e.message, "bad");
  }
}
function followJob(job) {
  S.job = job; showJobLine(job.line);
  const es = new EventSource(jobUrl(job, "events"));
  es.onmessage = e => {
    const ev = JSON.parse(e.data); S.job.line = ev.line;
    if (ev.type === "done") {
      es.close(); S.job.status = ev.ok ? "done" : "failed";
      if (S.appId === job.app) loadSummary().then(() => { if (S.view === "model") renderModel(); });
    }
    showJobLine(ev.line);
  };
  es.onerror = () => es.close();
}
function showJobLine(text) {
  let el = $("#jobLine");
  if (!el) { el = html(`<button class="job-line" id="jobLine" title="Show the report"></button>`); document.body.append(el); el.onclick = openJobReport; }
  el.innerHTML = `${icon("compass", S.job?.status === "running" ? "spin" : "")}<span>${esc(text)}</span>`;
}
async function openJobReport() {
  const j = S.job; if (!j) return;
  let full = j; try { full = (await api.get(jobUrl(j))).job; } catch { /* the line is all we have */ }
  const done = !["running", "awaiting_ok"].includes(full.status);
  const m = modal(`${modalHead(full.title, "compass")}<div class="modal-body"><p>${esc(full.line)}</p>
      ${full.report ? `<details><summary>Report</summary><pre class="console">${esc(JSON.stringify(full.report, null, 1))}</pre></details>` : ""}
      ${full.error ? `<div class="err">${esc(full.error)}</div>` : ""}</div>
    <div class="modal-foot">${full.status === "running" ? `<button class="btn ghost danger left" id="jStop">Stop</button>` : ""}
      ${done ? `<button class="btn ghost left" id="jHide">Hide this line</button>` : ""}<button class="btn" data-close-modal>Close</button></div>`);
  const st = $("#jStop", m); if (st) st.onclick = () => { api.post(jobUrl(full, "cancel")).catch(e => toast(e.message, "bad")); closeModal(); };
  const hd = $("#jHide", m); if (hd) hd.onclick = () => { const l = $("#jobLine"); if (l) l.outerHTML = ""; S.job = null; closeModal(); };
}
// A focused plan in a chat (the agent's uiagent-explore block) and an action waiting for approval.
function planHtml(job) {
  return `<div class="plan" data-plan="${esc(job.id)}" data-app="${esc(job.app)}"><div><b>Exploration plan</b>: ${esc(job.goal || "")}</div>
    ${job.skip?.length ? `<div class="sub">Skip: ${job.skip.map(esc).join(", ")}</div>` : ""}<div class="sub">${esc(job.estimate?.text || "")}</div>
    <div class="btn-row"><button class="btn sm primary" data-plan-start>${icon("play")}Start</button><button class="btn sm ghost" data-plan-cancel>Cancel</button></div></div>`;
}
function approvalHtml(r) {
  return `<div class="plan" data-approval="${esc(r.id)}"><div>${icon("hand")}<b>Needs your OK</b>: ${esc(r.text)}</div>
    <div class="btn-row"><button class="btn sm primary" data-approve="1">Approve once</button><button class="btn sm ghost" data-approve="0">Don't</button></div></div>`;
}
function bindAgentWork(root) {
  const hideButtons = el => { const r = el.querySelector(".btn-row"); if (r) r.outerHTML = ""; };
  $$("[data-plan]", root).forEach(el => {
    const job = { id: el.dataset.plan, app: el.dataset.app };
    $("[data-plan-start]", el).onclick = async () => { hideButtons(el); await startJob(job); };
    $("[data-plan-cancel]", el).onclick = async () => { hideButtons(el); await api.post(jobUrl(job, "cancel")).catch(e => toast(e.message, "bad")); };
  });
  $$("[data-approval]", root).forEach(el => $$("[data-approve]", el).forEach(b => b.onclick = async () => {
    const yes = b.dataset.approve === "1";
    try { await api.post(`/api/apps/${S.appId}/approvals/${encodeURIComponent(el.dataset.approval)}`, { chat: S.chatId, approve: yes }); }
    catch (e) { return toast(e.message, "bad"); }
    hideButtons(el);
    // while the turn runs the agent's action waits for this answer (explore/gate.py); after it, say so in a new message
    const t = $("#prompt"); if (t && yes && !S.busy) { t.value = "Approved. Go on."; sendChat(); }
  }));
}

boot();
