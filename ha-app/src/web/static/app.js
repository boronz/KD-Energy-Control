/* KD Energy Control — Nederlandstalige dashboard-logica (vanilla JS, geen CDN). */
"use strict";

const API = "api";
const TZ = "Europe/Amsterdam";
const state = {
  health: null,
  role: "viewer",
  authRequired: false,
  status: null,
  config: null,
  meta: null,
  prices: null,
  plan: null,
  dayTimeline: [],
  dayLedger: null,
  dayIntervals: null,
  batteryHistory: [],
  costs: null,
  costEnergy: null,
  costEnergyChartData: [],
  costEnergyHidden: new Set(),
  costBookings: null,
  costEvIncome: null,
  costEreAttempted: false,
  costMode: "month",
  costAnchor: new Date(),
  costMetric: "total_eur",
  costDetailDay: "",
  planTableCentered: false,
  planExecution: [],
  planChart: { start: null, end: null },
  planBarData: [],
  sessions: [],
  tab: "overzicht",
  deviceView: "laden",
  settingsSection: "algemeen",
  settingsDirty: false,
  settingsDirtySections: new Set(),
  alertDismissed: false,
  pollTimer: null,
  lastRefresh: 0,
  statusPolling: false,
  pollTick: 0,
  energyHouse: null,
  energyHouseLoading: false,
  energyHouseError: "",
  energyHouseStageHeight: 620,
  pending: false,
  setupCompleted: false,
  wizardEditing: false,
  wizardStep: "source",
  wizardSource: "epexprijzen",
  wizardProvider: "energyzero",
  wizardInterval: "15m",
  wizardSourceChosen: false,
  discovery: { devices: [], tokens: {}, messages: {}, scannedAt: null },
  diagnosticsAuto: false,
  vehicleStep: 1,
  vehicleDraft: null,
  vehicleEditingId: "",
  vehicleEntities: [],
  evDirectReturnMode: "smart",
  tasks: {
    loaded: false, loadedAt: 0, enabled: false, items: [], catalog: [], templates: [],
    assets: [], capabilities: {}, status: null, max: 25,
    draft: null, editorNew: false,
    view: { scale: 0.9, x: 30, y: 20, selected: null, selectedEdge: null, fitted: false },
    picker: { mode: "root", source: "", port: "", search: "" },
  },
  ereStep: "connect",
  ereEditing: false,
  compensationStep: "model",
  compensationEditing: false,
  setup: {
    categories: [], plugins: [], models: [], step: "category",
    category: "", categoryLocked: false, plugin: null, model: "", transport: "", values: {}, preview: null,
    pumps: [], devices: [], discovered: null, editingAdapterId: "", appendAdapterId: "", assetNames: {}, requestId: 0, loading: false,
  },
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

// Live-updates mogen nooit het veld waar de gebruiker in bezig is overschrijven.
function setSelectValueIfIdle(select, value) {
  if (!select || document.activeElement === select) return;
  if (select.value !== value) select.value = value;
}
function setCheckboxIfIdle(input, checked) {
  if (!input || document.activeElement === input) return;
  if (input.checked !== checked) input.checked = checked;
}
const nf0 = new Intl.NumberFormat("nl-NL", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("nl-NL", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("nl-NL", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nf3 = new Intl.NumberFormat("nl-NL", { minimumFractionDigits: 3, maximumFractionDigits: 3 });
const euro = (value, digits = 2) =>
  new Intl.NumberFormat("nl-NL", { style: "currency", currency: "EUR", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Number(value || 0));
const timeFmt = new Intl.DateTimeFormat("nl-NL", { hour: "2-digit", minute: "2-digit", timeZone: TZ });
const dayFmt = new Intl.DateTimeFormat("nl-NL", { weekday: "long", day: "numeric", month: "long", timeZone: TZ });
const shortDayFmt = new Intl.DateTimeFormat("nl-NL", { day: "2-digit", month: "2-digit", timeZone: TZ });
const dateTimeFmt = new Intl.DateTimeFormat("nl-NL", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: TZ });
const dateFmt = new Intl.DateTimeFormat("nl-NL", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: TZ });

function clamp(value, min, max) { return Math.max(min, Math.min(max, value)); }
function pct(value, max) { return max > 0 ? clamp((Number(value || 0) / max) * 100, 0, 100) : 0; }
function num(value, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  if (digits === 0) return nf0.format(Number(value));
  if (digits === 1) return nf1.format(Number(value));
  if (digits === 3) return nf3.format(Number(value));
  return nf2.format(Number(value));
}
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function dt(value) { return value ? new Date(value) : null; }
function timeLabel(value) { const d = dt(value); return d ? timeFmt.format(d) : "—"; }
function dateTimeLabel(value) { const d = dt(value); return d ? dateTimeFmt.format(d) : "—"; }
function isoLocalInput(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function toast(message, kind = "ok", timeout = 3600) {
  const stack = $("#toastStack");
  const node = document.createElement("div");
  node.className = `toast ${kind}`;
  node.textContent = message;
  stack.appendChild(node);
  setTimeout(() => { node.style.opacity = "0"; node.style.transform = "translateY(8px)"; setTimeout(() => node.remove(), 220); }, timeout);
}

async function api(path, options = {}) {
  const init = { credentials: "same-origin", ...options, headers: { ...(options.headers || {}) } };
  if (options.body && typeof options.body !== "string") {
    init.body = JSON.stringify(options.body);
    init.headers["Content-Type"] = "application/json";
  }
  const response = await fetch(`${API}/${path.replace(/^\/+/, "")}`, init);
  if (response.status === 401) {
    showLogin();
    throw new Error("Authenticatie vereist");
  }
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!response.ok) {
    const detail = data && (data.detail || data.message) ? (Array.isArray(data.detail) ? data.detail.map((d) => d.msg || JSON.stringify(d)).join("; ") : data.detail) : response.statusText;
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return data;
}

/* ------------------------------------------------------------------ */
/* Thema, navigatie en login                                          */
/* ------------------------------------------------------------------ */
function showLogin() {
  $("#loginModal").classList.remove("hidden");
  $("#loginError")?.classList.add("hidden");
  setTimeout(() => $("#loginToken")?.focus(), 80);
}
function hideLogin() { $("#loginModal").classList.add("hidden"); }

function applyRole() {
  const admin = state.role === "admin";
  document.body.dataset.role = admin ? "admin" : "viewer";
  const chip = $("#roleChip");
  if (chip) {
    chip.textContent = admin ? "Beheerder" : "Alleen lezen";
    chip.className = `role-chip ${admin ? "admin" : "viewer"}`;
  }
  $("#adminLoginBtn")?.classList.toggle("hidden", admin);
  $("#adminLogoutBtn")?.classList.toggle("hidden", !admin);
  $$(".nav-btn[data-tab='instellingen']").forEach((button) => button.classList.toggle("hidden", !admin));
  updateNavGroups();
  if (!admin && state.tab === "instellingen") {
    state.tab = "overzicht";
    if (location.hash === "#instellingen") location.hash = "overzicht";
  }
  const controls = ["#runPlanBtn", "#evDirectBtn", "#evAssistBtn", "#evSwitchPhases", "#modelRollbackBtn", "#taskNewBtn", "#taskImportBtn"];
  controls.forEach((selector) => {
    const button = $(selector);
    if (button) { button.disabled = !admin; button.title = admin ? "" : "Alleen beheerders kunnen dit uitvoeren"; }
  });
  $$("#evModeButtons button").forEach((button) => { button.disabled = !admin; });
  $$("#batteryManualModes button").forEach((button) => { button.disabled = !admin; });
  const vehicleSelect = $("#evVehicleSelect");
  if (vehicleSelect) vehicleSelect.disabled = !admin;
  $$("#diagDeyeActions button").forEach((button) => { button.disabled = !admin; });
  $$("[data-add-device]").forEach((button) => { button.disabled = !admin; button.classList.toggle("hidden", !admin); });
}

function route() {
  const hash = (location.hash || "#overzicht").replace("#", "");
  const allowed = ["overzicht", "planning", "kosten", "apparaten", "laden", "warmtepomp", "taken", "systeem", "instellingen"];
  const requested = allowed.includes(hash) ? hash : "overzicht";
  if (requested === "laden" || requested === "warmtepomp") state.deviceView = requested;
  let tab = requested === "laden" || requested === "warmtepomp" ? "apparaten" : requested;
  if (tab === "apparaten" && state.deviceView === "warmtepomp" && !hasHeatPump()) {
    state.deviceView = "laden";
    if (location.hash === "#warmtepomp") location.hash = "apparaten";
  }
  if (tab === "instellingen" && state.role !== "admin") tab = "overzicht";
  if (state.tab === "instellingen" && tab !== "instellingen" && state.settingsDirty) {
    const leave = window.confirm("Er zijn niet-opgeslagen instellingen. Wil je ze laten vallen?");
    if (!leave) {
      location.hash = "instellingen";
      return;
    }
    resetSettingsDirty();
  }
  state.tab = tab;
  $$(".nav-btn").forEach((btn) => {
    const active = btn.dataset.tab === state.tab && (!btn.dataset.deviceView || btn.dataset.deviceView === state.deviceView);
    btn.classList.toggle("active", active);
    btn.toggleAttribute("aria-current", active ? "page" : false);
  });
  updateNavGroups();
  closeNavGroups();
  $$(".tab-page").forEach((page) => page.classList.toggle("active", page.id === `tab-${state.tab}`));
  renderDeviceView();
  if (state.tab === "kosten") loadCosts();
  if (state.tab === "apparaten") {
    if (state.deviceView === "warmtepomp") loadHeatPump();
    else { loadSessions(); renderEvControl(); }
  }
  if (state.tab === "taken") loadTasks(true);
  if (state.tab === "instellingen") renderSettings();
  if (state.tab === "planning") { renderPlanSummary(); renderPlanTable(); }
  if (state.tab === "systeem") loadSystem();
  if (state.tab === "overzicht") {
    loadEnergyHouse();
    fitEnergyHouseScene();
  }
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function renderDeviceView() {
  const view = state.deviceView === "warmtepomp" && hasHeatPump() ? "warmtepomp" : "laden";
  $$("#tab-apparaten .device-view").forEach((panel) => panel.classList.toggle("active", panel.dataset.deviceView === view));
}

function closeNavGroups() {
  $$(".nav-group").forEach((group) => {
    group.classList.remove("open");
    group.querySelector(".nav-group-toggle")?.setAttribute("aria-expanded", "false");
  });
}

function updateNavGroups() {
  $$(".nav-group").forEach((group) => {
    const active = [...group.querySelectorAll(".nav-btn")].some((btn) => btn.dataset.tab === state.tab);
    group.classList.toggle("active", active);
    group.querySelector(".nav-group-toggle")?.classList.toggle("active", active);
  });
}

function initNav() {
  $$(".nav-btn").forEach((btn) => btn.addEventListener("click", () => { location.hash = btn.dataset.hash || btn.dataset.tab; }));
  $$(".nav-group-toggle").forEach((toggle) => {
    toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      const group = toggle.closest(".nav-group");
      const open = !group.classList.contains("open");
      closeNavGroups();
      group.classList.toggle("open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".nav-group")) closeNavGroups();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeNavGroups();
  });
  $$(".nav-group .nav-btn").forEach((btn) => btn.addEventListener("click", closeNavGroups));
  window.addEventListener("hashchange", route);
  $("#refreshBtn").addEventListener("click", () => refreshAll(true));
  $("#systemRefreshBtn")?.addEventListener("click", loadSystem);
  $("#systemDiagBtn")?.addEventListener("click", () => downloadServerFile("system/diagnostics", "kd-energy-control-diagnostics.json").catch((error) => toast(error.message, "err")));
  $("#systemBackupBtn")?.addEventListener("click", () => downloadServerFile("system/backup", "kd-energy-control-backup.json").catch((error) => toast(error.message, "err")));
  $("#systemFullBackupBtn")?.addEventListener("click", () => downloadServerFile("system/backup/full", "kd-energy-control-full-backup.zip").catch((error) => toast(error.message, "err")));
  $("#systemRestoreBtn")?.addEventListener("click", () => $("#systemRestoreInput")?.click());
  $("#systemRestoreInput")?.addEventListener("change", (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) restoreFullBackup(file).catch((error) => toast(error.message, "err", 6000));
  });
  $("#planWarningsClose")?.addEventListener("click", acknowledgePlanWarnings);
  $("#alertClose").addEventListener("click", () => {
    const text = $("#alertText").textContent || "";
    if (text) localStorage.setItem("hems-dismissed-warning", text);
    state.alertDismissed = true;
    $("#alertBanner").classList.add("hidden");
  });
  $$("#evModeButtons [data-ev-mode]").forEach((button) => button.addEventListener("click", () => setEvMode(button.dataset.evMode)));
  $("#evDirectBtn")?.addEventListener("click", toggleEvDirect);
  $("#evAssistBtn")?.addEventListener("click", toggleEvAssist);
  $("#evSwitchPhases")?.addEventListener("change", toggleEvSwitchPhases);
  $("#adminLoginBtn")?.addEventListener("click", showLogin);
  $("#loginCancel")?.addEventListener("click", hideLogin);
  $("#adminLogoutBtn")?.addEventListener("click", async () => {
    try { await api("auth/logout", { method: "POST" }); } catch (error) { console.error(error); }
    state.role = "viewer";
    applyRole();
    await boot();
  });
  $("#loginForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("auth/login", { method: "POST", body: { token: $("#loginToken").value } });
      state.role = "admin";
      applyRole();
      hideLogin();
      await boot();
    } catch (error) {
      $("#loginError")?.classList.remove("hidden");
    }
  });
}

/* ------------------------------------------------------------------ */
/* Status en overzicht                                                */
/* ------------------------------------------------------------------ */
async function loadHealth() {
  state.health = await api("health");
  $("#appVersion").textContent = state.health.version || "1.0.0";
}
async function loadMeta() { state.meta = await api("meta"); }
async function loadConfig() {
  const data = await api("config");
  state.config = data.config;
  state.restartRequired = data.restart_required;
  state.setupCompleted = Boolean(data.config.setup_completed);
  state.wizardEditing = false;
  state.wizardStep = "source";
  state.wizardSource = data.config.tariffs?.price_source || "epexprijzen";
  state.wizardProvider = data.config.tariffs?.epexprijzen_provider || "energyzero";
  state.wizardInterval = data.config.tariffs?.contract_type === "dynamic_hour" ? "60m" : "15m";
  state.wizardSourceChosen = Boolean(data.config.setup_completed);
  updateStrategyUI();
  updateHeatPumpNav();
}
async function loadStatus() {
  state.status = await api("status");
  renderStatus(state.status);
  renderEvControl();
}
async function loadPrices() {
  state.prices = await api("prices?hours=48");
  renderCurrentPrice();
  try { drawPriceChart(); } catch (error) { console.error("Prijsgrafiek:", error); }
  try { renderTariffBreakdown(); } catch (error) { console.error("Tariefopbouw:", error); }
}
async function loadModelHealth() {
  try {
    state.modelHealth = await api("model-health");
    renderModelHealth();
  } catch (error) {
    console.warn("Modelgezondheid:", error);
  }
}
async function loadControlPlane() {
  try {
    const [plane, audit] = await Promise.all([
      api("control-plane"),
      api("control-plane/audit?limit=10").catch(() => ({ events: [] })),
    ]);
    state.controlPlane = plane;
    state.controlPlaneAudit = audit;
    renderControlPlane();
    renderControlPlaneAudit();
  } catch (error) {
    console.warn("Control-plane:", error);
  }
}

function renderControlPlaneAudit() {
  const body = $("#controlPlaneAuditTable tbody");
  if (!body) return;
  const events = state.controlPlaneAudit?.events || [];
  if (!events.length) {
    body.innerHTML = '<tr><td colspan="5" class="empty">Nog geen auditgebeurtenissen.</td></tr>';
    return;
  }
  body.innerHTML = events.map((event) => {
    let detail = {};
    try { detail = JSON.parse(event.detail_json || "{}"); } catch (_) { detail = {}; }
    const asset = detail.asset_id || "—";
    const stateLabel = detail.state || "—";
    const message = detail.message || "";
    return `<tr><td>${timeLabel(event.ts)}</td><td>${escapeHtml(event.action || "")}</td><td>${escapeHtml(asset)}</td><td>${escapeHtml(stateLabel)}</td><td>${escapeHtml(message)}</td></tr>`;
  }).join("");
}

async function loadForecast() {
  try {
    state.forecast = await api("forecast");
    renderForecastStatus();
  } catch (error) {
    console.warn("Forecaststatus:", error);
  }
}
function renderForecastStatus() {
  const element = $("#forecastStatus");
  if (!element) return;
  const forecast = state.forecast;
  if (!forecast) { element.textContent = "Forecaststatus niet beschikbaar."; return; }
  if (!forecast.enabled) {
    element.textContent = "Forecast staat uit. De planner gebruikt actuele metingen en het geleerde profiel.";
    return;
  }
  if (!forecast.available) {
    element.textContent = forecast.error
      ? `Forecast niet beschikbaar: ${forecast.error}`
      : "Forecast is nog niet opgehaald.";
    return;
  }
  const age = forecast.age_s === null || forecast.age_s === undefined ? "?" : num(forecast.age_s, 0);
  const location = forecast.location
    ? `${num(forecast.location.latitude, 3)}, ${num(forecast.location.longitude, 3)}`
    : "locatie onbekend";
  element.textContent = `${forecast.source} · ${num(forecast.point_count, 0)} uurpunten · ${age} s oud · ${location}${forecast.warnings?.length ? ` · ${forecast.warnings[0]}` : ""}`;
}
function localDayBounds(reference = new Date()) {
  const start = new Date(reference.getFullYear(), reference.getMonth(), reference.getDate());
  const end = new Date(start.getTime());
  end.setDate(end.getDate() + 1);
  return { start, end };
}

async function loadDayData() {
  const { start, end } = localDayBounds();
  const day = isoLocalInput(start);
  try {
    const [ledger, intervals, history] = await Promise.all([
      api(`ledger/day?day=${encodeURIComponent(day)}`).catch(() => null),
      api(`ledger/intervals?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`).catch(() => null),
      api(`battery/history?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`).catch(() => null),
    ]);
    state.dayLedger = ledger;
    state.dayIntervals = intervals;
    state.batteryHistory = history?.samples || [];
  } catch (error) {
    console.warn("Dagdata laden mislukt", error);
    state.dayLedger = null;
    state.dayIntervals = null;
    state.batteryHistory = [];
  }
  state.dayTimeline = buildDayTimeline();
  await loadOverviewEvIncome();
}

async function loadOverviewEvIncome() {
  const { start, end } = localDayBounds();
  try {
    const data = await api("ev/sessions?limit=200");
    const sessions = (data.sessions || []).filter((session) => {
      if (Number(session.energy_kwh || 0) <= 0.001) return false;
      const moment = new Date(session.started_at).getTime();
      return Number.isFinite(moment) && moment >= start.getTime() && moment < end.getTime();
    });
    let compensation = 0;
    let profit = 0;
    let energy = 0;
    for (const session of sessions) {
      compensation += Number(session.compensation_eur || 0);
      profit += Number(session.cost?.profit_eur || 0);
      energy += Number(session.energy_kwh || 0);
    }
    let ere = 0;
    if (state.ereSummary) {
      for (const session of sessions) {
        const estimate = ereEstimate(session);
        if (estimate) ere += Number(estimate.eur || 0);
      }
    }
    state.overviewEvIncome = { compensation, profit, energy, ere, count: sessions.length };
  } catch (error) {
    state.overviewEvIncome = { compensation: 0, profit: 0, energy: 0, ere: 0, count: 0 };
  }
}

function socAt(moment) {
  const target = new Date(moment).getTime();
  let best = null;
  for (const sample of state.batteryHistory || []) {
    const ts = new Date(sample.ts).getTime();
    if (!Number.isFinite(ts) || ts > target + 60_000) continue;
    if (best === null || ts > best.ts) best = { ts, soc: Number(sample.soc_pct) };
  }
  return best && target - best.ts <= 15 * 60_000 ? best.soc : null;
}

function buildDayTimeline() {
  const { start, end } = localDayBounds();
  const now = Date.now();
  const planByStart = new Map((state.plan?.slots || []).map((slot) => [new Date(slot.start).getTime(), slot]));
  const actualByStart = new Map((state.dayIntervals?.intervals || []).map((slot) => [new Date(slot.interval_start).getTime(), slot]));
  const priceSlots = state.prices?.series?.slots || state.prices?.slots || [];
  const priceByStart = new Map(priceSlots.map((slot) => [new Date(slot.start).getTime(), slot]));
  const result = [];
  for (let index = 0; index < 96; index += 1) {
    const slotStart = new Date(start.getTime() + index * 15 * 60 * 1000);
    const slotEnd = new Date(slotStart.getTime() + 15 * 60 * 1000);
    const key = slotStart.getTime();
    const planSlot = planByStart.get(key);
    const actualSlot = actualByStart.get(key);
    const priceSlot = priceByStart.get(key);
    if (slotStart.getTime() < now && actualSlot) {
      const kwhPerW = Number(actualSlot.duration_h || 0.25) / 1000;
      result.push({
        start: slotStart.toISOString(),
        end: slotEnd.toISOString(),
        actual: true,
        grid_import_w: kwhPerW > 0 ? Number(actualSlot.grid_import_kwh || 0) / kwhPerW : 0,
        grid_export_w: kwhPerW > 0 ? Number(actualSlot.grid_export_kwh || 0) / kwhPerW : 0,
        battery_charge_w: kwhPerW > 0 ? Number(actualSlot.battery_charge_kwh || 0) / kwhPerW : 0,
        battery_discharge_w: kwhPerW > 0 ? Number(actualSlot.battery_discharge_kwh || 0) / kwhPerW : 0,
        ev_power_w: kwhPerW > 0 ? Number(actualSlot.ev_kwh || 0) / kwhPerW : 0,
        baseload_w: kwhPerW > 0 ? Number(actualSlot.baseload_kwh || 0) / kwhPerW : 0,
        pv_w: 0,
        hp_power_w: kwhPerW > 0 ? Number(actualSlot.heat_pump_kwh || 0) / kwhPerW : 0,
        soc_pct: socAt(slotEnd),
        price_import_eur_kwh: Number(actualSlot.import_price_eur_kwh || 0),
        price_export_eur_kwh: Number(actualSlot.export_price_eur_kwh || 0),
        cost_eur: Number(actualSlot.cost_eur || 0),
        reason: "actual",
      });
    } else if (planSlot) {
      result.push({ ...planSlot, actual: false });
    } else {
      result.push({
        start: slotStart.toISOString(),
        end: slotEnd.toISOString(),
        actual: false,
        grid_import_w: 0,
        grid_export_w: 0,
        battery_charge_w: 0,
        battery_discharge_w: 0,
        ev_power_w: 0,
        baseload_w: 0,
        pv_w: 0,
        hp_power_w: 0,
        soc_pct: null,
        price_import_eur_kwh: Number(priceSlot?.import_eur_kwh || 0),
        price_export_eur_kwh: Number(priceSlot?.export_eur_kwh || 0),
        cost_eur: 0,
        reason: "idle",
      });
    }
  }
  return result;
}

function dayCostSummary() {
  const now = Date.now();
  const totals = state.dayLedger?.totals || {};
  const actualImport = Number(totals.grid_import_eur || 0);
  const actualExport = Number(totals.grid_export_eur || 0);
  const standing = Number(totals.standing_charges_eur || 0);
  const future = (state.plan?.slots || []).filter((slot) => {
    const start = new Date(slot.start).getTime();
    return start >= now && start < localDayBounds().end.getTime();
  });
  let plannedImport = 0;
  let plannedExport = 0;
  let chargeKwh = 0;
  let dischargeKwh = 0;
  let coverage = 0;
  for (const slot of future) {
    const hours = Number(slot.duration_h || 0.25);
    const importKwh = Math.max(0, Number(slot.grid_import_w || 0)) * hours / 1000;
    const exportKwh = Math.max(0, Number(slot.grid_export_w || 0)) * hours / 1000;
    plannedImport += importKwh * Number(slot.price_import_eur_kwh || 0);
    plannedExport += exportKwh * Number(slot.price_export_eur_kwh || 0);
    chargeKwh += Number(slot.battery_charge_w || 0) * hours / 1000;
    dischargeKwh += Number(slot.battery_discharge_w || 0) * hours / 1000;
    if (Number(slot.price_import_eur_kwh) > 0) coverage += 1;
  }
  const futureSlots = state.dayTimeline.filter((slot) => new Date(slot.start).getTime() >= now).length;
  const actualIntervals = state.dayIntervals?.intervals || [];
  let actualThroughput = 0;
  for (const slot of actualIntervals) {
    actualThroughput += Number(slot.battery_charge_kwh || 0) + Number(slot.battery_discharge_kwh || 0);
  }
  const capacity = Math.max(0.1, Number(state.status?.house?.battery?.capacity_kwh || 10));
  return {
    actualImport,
    actualExport,
    standing,
    plannedImport,
    plannedExport,
    importCost: actualImport + plannedImport,
    exportIncome: actualExport + plannedExport,
    net: actualImport - actualExport + standing + plannedImport - plannedExport,
    cycles: (actualThroughput + chargeKwh + dischargeKwh) / 2 / capacity,
    coverage: futureSlots ? coverage / futureSlots : 0,
  };
}

function slotAction(slot) {
  if (!slot) return "Geen plan";
  if (slot.battery_mode === "self_consumption") return "Lokaal eigen verbruik (0-export)";
  if (slot.battery_mode === "hold") return "Accu Hold";
  const battery = Number(slot.battery_charge_w || 0) - Number(slot.battery_discharge_w || 0);
  const ev = Number(slot.ev_power_w || 0);
  if (battery > 100) return `Batterij laden ${num(battery, 0)} W`;
  if (battery < -100) return `Batterij ontladen ${num(-battery, 0)} W`;
  if (ev > 100) return `EV laden ${num(ev, 0)} W`;
  return "Batterij Hold";
}

function batteryPlanLabel(slot, watts = true) {
  if (!slot) return "—";
  if (slot.battery_mode === "self_consumption") return "Lokaal CT";
  if (slot.battery_mode === "hold") return "Hold";
  if (!watts) return "Setpoint";
  const battery = Number(slot.battery_charge_w || 0) - Number(slot.battery_discharge_w || 0);
  return `${battery >= 0 ? "+" : ""}${num(battery, 0)} W`;
}

function kwText(watts) {
  const value = Number(watts || 0) / 1000;
  const sign = value < -0.049 ? "− " : "";
  return `${sign}${num(Math.abs(value), 1)} kW`;
}

function currentPlanSlot() {
  const now = Date.now();
  return (state.plan?.slots || []).find((slot) => new Date(slot.start).getTime() <= now && now < new Date(slot.end).getTime()) || null;
}

function dayQuarterNumber(moment) {
  const start = localDayBounds().start;
  const index = Math.floor((new Date(moment).getTime() - start.getTime()) / (15 * 60 * 1000));
  return Math.min(96, Math.max(1, index + 1));
}

function assetLabel(kind, fallback) {
  const asset = (state.config?.assets || []).find((item) => item.kind === kind);
  return asset?.name || fallback;
}

function renderNowCard(status = state.status) {
  const meta = $("#nowMeta");
  if (!meta) return;
  const slot = currentPlanSlot();
  const house = status?.house || {};
  meta.textContent = slot ? `kwartier ${dayQuarterNumber(slot.start)} van 96` : "geen actief kwartier";
  const price = state.prices?.current?.import_eur_kwh ?? slot?.price_import_eur_kwh;
  $("#nowPrice").textContent = price !== undefined && price !== null ? `${num(price, 3)} €/kWh` : "EPEX —";

  const battery = Number(slot?.battery_charge_w || 0) - Number(slot?.battery_discharge_w || 0);
  const parts = [];
  if (battery > 50) parts.push(`Accu laadt ${kwText(battery)}`);
  else if (battery < -50) parts.push(`Accu ontlaadt ${kwText(-battery)}`);
  if (Number(slot?.ev_power_w || 0) > 100) parts.push(`EV op ${num(slot.ev_current_a, 1)} A`);
  if (!parts.length) parts.push(slot ? slotAction(slot) : "Wachten op een plan…");
  $("#nowTitle").textContent = parts.join(", ");

  $("#nowSub").textContent = slot
    ? `Uitgevoerd om ${timeLabel(status?.optimizer?.last_run)} · volgende solve ${timeLabel(status?.optimizer?.next_run)} · alleen dit kwartier is uitgevoerd, de rest is plan`
    : "Nog geen geldig plan.";

  const pv = Number(house.pv_power_w ?? slot?.pv_w ?? 0);
  const batteryAsset = (house.assets || []).find((asset) => asset.kind === "battery");
  const batteryPower = house.battery?.power_w !== null && house.battery?.power_w !== undefined
    ? Number(house.battery.power_w)
    : (batteryAsset ? Number(batteryAsset.power_w || 0) : battery);
  const baseload = Number(house.baseload_w ?? slot?.baseload_w ?? 0);
  const hpAssets = (house.assets || []).filter((asset) => asset.kind === "heat_pump");
  const hpAssetPower = hpAssets.reduce((total, asset) => total + Number(asset.power_w || 0), 0);
  const hp = hpAssetPower > 0 ? hpAssetPower : Number(house.thermal?.power_w ?? slot?.hp_power_w ?? 0);
  const net = house.meter
    ? Number(house.meter.net_power_w || 0)
    : Number(slot?.grid_import_w || 0) - Number(slot?.grid_export_w || 0);
  const pvName = assetLabel("pv_inverter", "");
  const batteryName = assetLabel("battery", "");
  const measures = [
    ["Netto net", net],
    [`PV${pvName ? ` ${pvName}` : ""}`, pv],
    [`Accu${batteryName ? ` ${batteryName}` : ""}`, batteryPower],
    ["Woning", baseload],
    ["Warmtepomp", hp],
  ];
  $("#nowMeasures").innerHTML = measures.map(([label, value]) => `<div class="measure"><span class="measure-label">${esc(label)}</span><strong class="measure-value">${kwText(value)}</strong></div>`).join("");

  const currents = status?.safety?.phase_currents_a?.length
    ? status.safety.phase_currents_a
    : (house.meter ? [house.meter.current_l1_a, house.meter.current_l2_a, house.meter.current_l3_a].slice(0, house.meter.phases || 3) : []);
  const limit = Number(status?.safety?.fuse_limit_a || state.config?.grid?.fuse_a || 25);
  $("#nowPhaseLimit").textContent = `grens ${num(limit, 0)} A`;
  $("#nowPhaseBars").innerHTML = currents.length
    ? currents.map((value, index) => {
      const height = Math.max(4, Math.min(100, (Number(value) / limit) * 100));
      const cls = value >= limit ? "danger" : value > limit * 0.85 ? "warn" : "";
      return `<div class="phase-bar"><div class="phase-track"><i class="${cls}" style="height:${height}%"></i></div><span class="phase-name">L${index + 1}</span><span class="phase-value">${num(value, 1)} A</span></div>`;
    }).join("")
    : `<span class="muted small">Geen fasemeting</span>`;

  renderSafetyCard(status, currents, limit);
}

function renderSafetyCard(status = state.status, currents = null, limit = null) {
  const sub = $("#safetySub");
  if (!sub) return;
  const safety = status?.safety || {};
  const watchdog = status?.watchdog || {};
  const phases = currents || safety.phase_currents_a || [];
  const fuse = Number(limit || safety.fuse_limit_a || state.config?.grid?.fuse_a || 25);
  sub.textContent = `P1-fasestromen · dead-man ${num(watchdog.age_s, 0)} s · safe mode ${status?.safe_mode ? "aan" : "uit"}`;
  $("#safetyPhases").innerHTML = phases.length
    ? phases.map((value, index) => {
      const width = Math.max(2, Math.min(100, (Number(value) / fuse) * 100));
      const cls = value >= fuse ? "danger" : value > fuse * 0.85 ? "warn" : "";
      return `<div class="safety-phase"><span class="name">L${index + 1}</span><span class="track"><i class="${cls}" style="width:${width}%"></i></span><span class="val">${num(value, 1)} A</span></div>`;
    }).join("")
    : `<p class="muted small">Geen fasemeting.</p>`;
  const start = Number(safety.dlb_start_a || fuse + 0.5);
  const cutoff = Number(safety.emergency_cutoff_a || fuse + 2);
  $("#safetyHeadroom").textContent = `${num(safety.headroom_a, 1)} A · DLB-grens ${num(start, 1)} A`;
  $("#safetyStart").textContent = `${num(start, 1)} A`;
  $("#safetyCutoff").textContent = `${num(cutoff, 1)} A`;
  const ev = status?.house?.ev;
  const recoveryLabels = { wait: "wacht op afkoeling", loads: "lasten herstellen", ev_min: "EV op minimum", ev_ramp: "EV ramp omhoog", done: "herstel klaar" };
  if (safety.emergency_active) {
    $("#safetyDlb").textContent = `noodafschakeling · ${recoveryLabels[safety.recovery_phase] || "actief"}`;
  } else if (safety.dlb_active) {
    $("#safetyDlb").textContent = `DLB actief${ev ? ` · ${num(ev.current_a, 1)} A` : ""}`;
  } else {
    $("#safetyDlb").textContent = "inactief";
  }
  $("#safetyWatchdog").textContent = `${num(watchdog.age_s, 0)} s · ${watchdog.ok === false ? "verouderd" : "in orde"}`;
  const note = (status?.warnings || [])[0] || safety.last_action || "";
  const noteEl = $("#safetyNote");
  noteEl.textContent = note;
  noteEl.style.display = note ? "" : "none";
}

function renderHourMatrix() {
  const matrix = $("#hourMatrix");
  if (!matrix) return;
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours(), 0, 0, 0);
  const slots = state.plan?.slots || [];
  const bucket = (field, hourStart) => {
    let total = 0;
    for (const slot of slots) {
      const slotStart = new Date(slot.start).getTime();
      const slotEnd = new Date(slot.end).getTime();
      const overlap = Math.min(slotEnd, hourStart + 3_600_000) - Math.max(slotStart, hourStart);
      if (overlap > 0) total += Number(slot[field] || 0) * (overlap / 3_600_000) / 1000;
    }
    return total;
  };
  const rows = [
    { label: "Accu", cells: [] },
    { label: "Auto (EV)", cells: [] },
    { label: "Warmtepomp", cells: [] },
    { label: "PV", cells: [] },
  ];
  const hours = [];
  for (let index = 0; index < 24; index += 1) {
    const hourStart = start.getTime() + index * 3_600_000;
    const hour = new Date(hourStart);
    hours.push(hour);
    const charge = bucket("battery_charge_w", hourStart);
    const discharge = bucket("battery_discharge_w", hourStart);
    const ev = bucket("ev_power_w", hourStart);
    const hp = bucket("hp_power_w", hourStart);
    const pv = bucket("pv_w", hourStart);
    const batteryClass = charge >= discharge && charge > 0.05 ? "is-load" : discharge > 0.05 ? "is-discharge" : "is-idle";
    rows[0].cells.push({ cls: batteryClass, title: `${timeLabel(hour)} · accu ${charge >= discharge ? `laadt ${num(charge, 1)} kWh` : `ontlaadt ${num(discharge, 1)} kWh`}` });
    rows[1].cells.push({ cls: ev > 0.05 ? "is-ev" : "is-idle", title: `${timeLabel(hour)} · EV ${num(ev, 1)} kWh` });
    rows[2].cells.push({ cls: hp > 0.05 ? "is-active" : "is-idle", title: `${timeLabel(hour)} · warmtepomp ${num(hp, 1)} kWh` });
    rows[3].cells.push({ cls: pv > 0.02 ? "is-solar" : "is-idle", title: `${timeLabel(hour)} · zon ${num(pv, 1)} kWh` });
  }
  matrix.innerHTML = rows.map((row) => `<div class="hour-row"><span class="hour-label">${row.label}</span><div class="hour-cells">${row.cells.map((cell) => `<span class="hour-cell ${cell.cls}" title="${esc(cell.title)}"></span>`).join("")}</div></div>`).join("");
  $("#hourAxis").innerHTML = `<span class="hour-label"></span><div class="hour-axis-cells">${hours.map((hour, index) => `<span>${index % 3 === 0 ? `${hour.getHours()}u` : ""}</span>`).join("")}</div>`;
}

function renderLedgerCard() {
  const body = $("#ledgerBody");
  if (!body) return;
  const perAsset = state.dayLedger?.per_asset || [];
  const summary = dayCostSummary();
  const totalKwh = perAsset.reduce((sum, item) => sum + Number(item.kwh || 0), 0);
  const covered = perAsset.reduce((sum, item) => sum + Number(item.solar_kwh || 0) + Number(item.battery_kwh || 0), 0);
  const autarky = totalKwh > 0 ? (covered / totalKwh) * 100 : null;
  const measured = state.dayIntervals?.intervals?.length || 0;
  const elapsed = dayQuarterNumber(new Date());
  $("#ledgerMeta").textContent = `${measured} van ${elapsed} kwartieren · ${num(totalKwh, 1)} kWh${autarky === null ? "" : ` · ${num(autarky, 0)} % autarkie`}`;
  const booked = Number(state.dayLedger?.totals?.total_eur || 0);
  $("#ledgerTotal").textContent = euro(booked);
  if (!perAsset.length) {
    body.innerHTML = `<tr><td colspan="5" class="empty">Nog geen boekingen vandaag.</td></tr>`;
  } else {
    const sum = (field) => perAsset.reduce((total, item) => total + Number(item[field] || 0), 0);
    const rows = perAsset.map((item) => `<tr><td>${esc(item.name)}</td><td class="num">${num(item.grid_kwh, 1)}</td><td class="num">${num(item.solar_kwh, 1)}</td><td class="num">${num(item.battery_kwh, 1)}</td><td class="num">${euro(item.cost_eur)}</td></tr>`);
    const totalRow = `<tr class="ledger-total-row"><td><strong>Totaal</strong></td><td class="num"><strong>${num(sum("grid_kwh"), 1)}</strong></td><td class="num"><strong>${num(sum("solar_kwh"), 1)}</strong></td><td class="num"><strong>${num(sum("battery_kwh"), 1)}</strong></td><td class="num"><strong>${euro(sum("cost_eur"))}</strong></td></tr>`;
    body.innerHTML = rows.join("") + totalRow;
  }
  const forecast = euro(summary.net);
  $("#ledgerNote").textContent = `Verwacht vandaag ${forecast} · net, zon en accu volgens de toewijzing van het grootboek.`;
}

function renderCommands(status = state.status) {
  const list = $("#commandList");
  if (!list) return;
  const history = status?.control_plane?.history || [];
  $("#commandsMeta").textContent = history.length ? `${history.length} recent · auditlog` : "auditlog";
  if (!history.length) {
    list.innerHTML = `<li class="empty">Nog geen commando's.</li>`;
    return;
  }
  const sourceLabels = { optimizer: "planner", safety: "safety", task: "taak", user: "gebruiker", deadman: "dead-man", adapter: "adapter" };
  list.innerHTML = history.slice(-4).reverse().map((command) => {
    const source = command.source || "optimizer";
    return `<li class="command-item"><span class="command-dot ${source}"></span><div class="command-main"><strong>${sourceLabels[source] || source} → ${esc(command.asset_id || "")}</strong><small>${esc(command.action || "")}${command.message ? ` · ${esc(command.message)}` : ""}${command.state ? ` · ${esc(command.state)}` : ""}</small></div><span class="command-time">${timeLabel(command.created_at)}</span></li>`;
  }).join("");
}

function renderWhyCard() {
  const list = $("#whyList");
  if (!list) return;
  const slot = currentPlanSlot();
  if (!slot) {
    $("#whyRange").textContent = "";
    $("#whyRange").style.display = "none";
    $("#whyTitle").textContent = "Nog geen plan";
    list.innerHTML = "";
    ["#whyPlan", "#whyActual", "#whyDelta", "#whyConfidence"].forEach((selector) => { const el = $(selector); if (el) el.textContent = "—"; });
    return;
  }
  $("#whyRange").style.display = "";
  $("#whyRange").textContent = `${timeLabel(slot.start)}–${timeLabel(slot.end)}`;
  const battery = Number(slot.battery_charge_w || 0) - Number(slot.battery_discharge_w || 0);
  const action = battery > 50 ? `Accu laadt ${kwText(battery)}` : battery < -50 ? `Accu ontlaadt ${kwText(-battery)}` : slotAction(slot);
  $("#whyTitle").textContent = Number(slot.ev_power_w || 0) > 100 ? `${action}, EV op ${num(slot.ev_current_a, 1)} A` : action;

  const reasons = [];
  const prices = (state.dayTimeline || []).map((item) => Number(item.price_import_eur_kwh || 0)).filter((value) => value > 0);
  const price = Number(slot.price_import_eur_kwh || 0);
  if (price > 0 && prices.length) {
    const rank = prices.filter((value) => value < price).length + 1;
    reasons.push(`Prijs ${num(price, 3)} €/kWh — ${rank}e van ${prices.length} kwartieren vandaag`);
  }
  const safety = state.status?.safety || {};
  if (safety.dlb_active) reasons.push("DLB actief — EV-stroom teruggeregeld");
  else if (safety.max_current_a !== undefined && safety.max_current_a !== null) {
    reasons.push(`Hoogste fase ${num(safety.max_current_a, 1)} A — ${num(safety.headroom_a, 1)} A ruimte`);
  }
  const tasks = state.status?.tasks;
  if (tasks?.active?.length) reasons.push(`Taak ‘${esc(tasks.active[0].name)}’ is actief`);
  else if (slot.battery_reason) reasons.push(esc(slot.battery_reason));
  list.innerHTML = reasons.map((reason) => `<li>${reason}</li>`).join("");

  const current = (state.dayIntervals?.intervals || []).find((item) => {
    const start = new Date(item.interval_start).getTime();
    return start <= Date.now() && Date.now() < start + 15 * 60 * 1000;
  });
  const actual = current ? (Number(current.battery_charge_kwh || 0) - Number(current.battery_discharge_kwh || 0)) * 4000 : null;
  $("#whyPlan").textContent = `${num(battery / 1000, 1)} kW`;
  $("#whyActual").textContent = actual === null ? "—" : `${num(actual / 1000, 1)} kW`;
  const delta = actual === null ? null : actual - battery;
  $("#whyDelta").textContent = delta === null ? "—" : `${delta >= 0 ? "+" : "−"}${num(Math.abs(delta) / 1000, 1)} kW`;
  const confidence = state.modelHealth?.model?.confidence;
  $("#whyConfidence").textContent = confidence === undefined || confidence === null ? "—" : `${num(Number(confidence) * 100, 0)} %`;
}

function renderOverviewPresets() {
  const list = $("#presetList");
  if (!list) return;
  const summary = dayCostSummary();
  $("#presetToday").textContent = `vandaag · ${euro(summary.net)}`;
  const results = state.presetResults || [];
  if (!results.length) {
    list.innerHTML = `<p class="muted">Nog niet vergeleken.</p>`;
    $("#presetNote").textContent = "Vergelijk de actieve modus met geen slimme sturing over de laatste dag.";
    return;
  }
  list.innerHTML = presetRowsHtml(results);
  const sorted = [...results].sort((a, b) => Number(a.optimized_cost_eur) - Number(b.optimized_cost_eur));
  if (sorted.length > 1) {
    const best = sorted[0];
    const baseline = results.find((row) => row.key === "no_smart_control");
    const baselineCost = baseline ? Number(baseline.optimized_cost_eur || 0) : Number(best.optimized_cost_eur || 0);
    const saving = baselineCost - Number(best.optimized_cost_eur || 0);
    $("#presetNote").textContent = `${best.label} bespaart ${euro(saving)} t.o.v. sturing uit (${euro(baselineCost)}).`;
  } else {
    $("#presetNote").textContent = "Maandlasten op basis van dezelfde historie.";
  }
}

function renderOverviewTasks(status = state.status) {
  const container = $("#overviewTasks");
  if (!container) return;
  const tasks = status?.tasks;
  if (!tasks || !tasks.enabled) {
    container.innerHTML = `<p class="muted">Taken staan uit.</p>`;
    $("#overviewTasksNote").textContent = "Zet taken aan op de Taken-pagina.";
    return;
  }
  const active = tasks.active || [];
  if (!active.length) {
    container.innerHTML = `<p class="muted">Geen actieve taken.</p>`;
    $("#overviewTasksNote").textContent = `${num(tasks.count, 0)} taken · ${num(tasks.valid_count, 0)} geldig`;
    return;
  }
  const traces = tasks.traces || [];
  container.innerHTML = active.slice(0, 2).map((task) => {
    const trace = traces.find((item) => item.task_id === task.task_id);
    return `<div class="overview-task"><strong>${esc(task.name)}</strong><small>${trace ? esc(taskTraceText(trace)) : "actief"}</small></div>`;
  }).join("");
  $("#overviewTasksNote").textContent = "Randvoorwaarde voor de solve, geen setpoint.";
}

function renderOverviewFooter(status = state.status) {
  const el = $("#overviewFoot");
  if (!el) return;
  const optimizer = status?.optimizer || {};
  const confidence = state.modelHealth?.model?.confidence;
  const parts = [];
  if (optimizer.last_run) parts.push(`laatste solve ${timeLabel(optimizer.last_run)}`);
  if (optimizer.next_run) parts.push(`volgende ${timeLabel(optimizer.next_run)}`);
  if (optimizer.last_solve_ms) parts.push(`MILP ${num(optimizer.last_solve_ms / 1000, 1)} s`);
  const modelStatus = state.modelHealth?.model?.status;
  if (confidence !== undefined && confidence !== null && modelStatus && modelStatus !== "insufficient") {
    parts.push(`model ${num(Number(confidence) * 100, 0)} %`);
  }
  el.textContent = parts.join(" · ");
}

function renderKerncijfers() {
  const totals = state.dayLedger?.totals || {};
  const ev = state.overviewEvIncome || {};
  const compensation = Number(ev.compensation || 0);
  const ere = Number(ev.ere || 0);
  const profit = Number(ev.profit || 0);
  const opbrengst = compensation + ere;

  setCardValue("kciKosten", euro(Number(totals.total_eur || 0)));
  setCardValue("kciKostenSub", `afname ${euro(Number(totals.grid_import_eur || 0))} · terug ${euro(Number(totals.grid_export_eur || 0))}`);

  setCardValue("kciLaden", opbrengst > 0 ? `+${euro(opbrengst)}` : euro(0));
  setCardValue("kciLadenSub", `E-Flux ${euro(compensation)}${ere > 0 ? ` · ERE ${euro(ere)}` : ""}`);

  setCardValue("kciWinst", profit !== 0 ? `${profit > 0 ? "+" : ""}${euro(profit)}` : euro(0));
  setCardValue("kciWinstSub", `vergoeding ${euro(compensation)} · kostprijs ${euro(compensation - profit)}`);

  const results = state.presetResults || [];
  const baseline = results.find((row) => row.key === "no_smart_control");
  const best = results
    .filter((row) => row.key !== "no_smart_control")
    .sort((a, b) => Number(a.optimized_cost_eur || 0) - Number(b.optimized_cost_eur || 0))[0];
  if (baseline && best) {
    const saving = Number(baseline.optimized_cost_eur || 0) - Number(best.optimized_cost_eur || 0);
    setCardValue("kciBesparing", euro(saving));
    setCardValue("kciBesparingSub", `beste: ${esc(best.label || "")} t.o.v. sturing uit`);
  } else {
    setCardValue("kciBesparing", "—");
    setCardValue("kciBesparingSub", "nog niet vergeleken");
  }
}

function renderOverviewDay() {
  renderKerncijfers();
  renderNowCard();
  renderHourMatrix();
  renderLedgerCard();
  renderCommands();
  renderWhyCard();
  renderOverviewPresets();
  renderOverviewTasks();
  renderOverviewFooter();
}

function planWindowSlots() {
  const now = Date.now();
  return (state.plan?.slots || []).filter((slot) => new Date(slot.end).getTime() > now);
}

function planCostEur(slots = planWindowSlots()) {
  return slots.reduce((total, slot) => total + Number(slot.cost_eur || 0), 0);
}

function planEnergyKwh(slots, field) {
  return slots.reduce((total, slot) => total + Number(slot[field] || 0) * Number(slot.duration_h || 0.25) / 1000, 0);
}

function horizonLabel(iso) {
  const end = new Date(iso);
  const now = new Date();
  const sameDay = end.toDateString() === now.toDateString();
  return `${sameDay ? "vandaag" : "morgen"} ${timeLabel(iso)}`;
}

function planHiddenSeries() {
  try {
    const raw = JSON.parse(localStorage.getItem("hems-plan-hidden-series") || "[]");
    return new Set(Array.isArray(raw) ? raw : []);
  } catch (error) {
    return new Set();
  }
}

function planChartBounds() {
  const slots = state.plan?.slots || [];
  if (!slots.length) return null;
  return { start: new Date(slots[0].start).getTime(), end: new Date(slots[slots.length - 1].end).getTime() };
}

function planChartRange() {
  const bounds = planChartBounds();
  if (!bounds) return null;
  const selected = state.planChart || {};
  let start = Number.isFinite(selected.start) ? selected.start : bounds.start;
  let end = Number.isFinite(selected.end) ? selected.end : bounds.end;
  start = Math.max(bounds.start, Math.min(start, bounds.end - 3_600_000));
  end = Math.min(bounds.end, Math.max(end, start + 3_600_000));
  return { start, end };
}

function setPlanChartRange(start, end) {
  const bounds = planChartBounds();
  if (!bounds) return;
  const span = Math.min(bounds.end - bounds.start, Math.max(3_600_000, end - start));
  const nextStart = Math.max(bounds.start, Math.min(start, bounds.end - span));
  state.planChart = { start: nextStart, end: nextStart + span };
  renderPlanBars();
}

function resetPlanChart() {
  state.planChart = { start: null, end: null };
  renderPlanBars();
}

function planBarStep() {
  return 900_000;
}

function planPowerLimitKw() {
  const grid = state.config?.grid || {};
  const phases = Number(grid.phases || 3);
  const fuse = Number(state.status?.safety?.fuse_limit_a || grid.fuse_a || 25);
  const voltage = Number(grid.voltage_v || 230);
  const limitW = phases * fuse * voltage;
  return limitW > 0 ? limitW / 1000 : 17;
}

function planBarData() {
  const range = planChartRange();
  const slots = state.plan?.slots || [];
  if (!range || !slots.length) return { range: null, stepMs: 900_000, data: [] };
  const stepMs = planBarStep();
  const start = Math.floor(range.start / stepMs) * stepMs;
  const count = Math.max(1, Math.min(120, Math.ceil((range.end - start) / stepMs)));
  const data = [];
  for (let index = 0; index < count; index += 1) {
    const barStart = start + index * stepMs;
    const barEnd = barStart + stepMs;
    const power = { baseload: 0, hp: 0, ev: 0, charge: 0, discharge: 0, pv: 0 };
    let covered = 0;
    let priceWeight = 0;
    let priceHours = 0;
    let soc = null;
    for (const slot of slots) {
      const slotStart = new Date(slot.start).getTime();
      const slotEnd = new Date(slot.end).getTime();
      const overlap = Math.min(slotEnd, barEnd) - Math.max(slotStart, barStart);
      if (overlap <= 0) continue;
      const hours = overlap / 3_600_000;
      power.baseload += Number(slot.baseload_w || 0) * overlap;
      power.hp += Number(slot.hp_power_w || 0) * overlap;
      power.ev += Number(slot.ev_power_w || 0) * overlap;
      power.charge += Number(slot.battery_charge_w || 0) * overlap;
      power.discharge += Number(slot.battery_discharge_w || 0) * overlap;
      power.pv += Number(slot.pv_w || 0) * overlap;
      priceWeight += Number(slot.price_import_eur_kwh || 0) * hours;
      priceHours += hours;
      covered += overlap;
      if (slot.soc_pct !== null && slot.soc_pct !== undefined) soc = Number(slot.soc_pct);
    }
    const average = (value) => (covered > 0 ? value / covered / 1000 : 0);
    data.push({
      start: barStart,
      end: barEnd,
      baseload: average(power.baseload),
      hp: average(power.hp),
      ev: average(power.ev),
      charge: average(power.charge),
      discharge: average(power.discharge),
      pv: average(power.pv),
      price: priceHours > 0 ? priceWeight / priceHours : null,
      soc,
    });
  }
  return { range, stepMs, data };
}

function renderPlanPriceBackground() {
  const layer = $("#planPriceBg");
  if (!layer) return;
  layer.style.background = `linear-gradient(180deg,
    ${cssVar("--price-very-expensive")} 0%,
    ${cssVar("--price-expensive")} 25%,
    ${cssVar("--price-normal")} 50%,
    ${cssVar("--price-cheap")} 75%,
    ${cssVar("--price-very-cheap")} 100%)`;
}

function renderPlanBarLines(data, hidden) {
  const svg = $("#planLines");
  if (!svg) return;
  const parts = [];
  const x = (index) => ((index + 0.5) / data.length) * 100;
  const prices = data.map((item) => item.price).filter((value) => value !== null);
  const priceAxis = $("#planPriceAxis");
  if (!hidden.has("price") && prices.length > 1) {
    const minimum = Math.min(...prices);
    const maximum = Math.max(...prices);
    const span = Math.max(0.0001, maximum - minimum);
    const points = data
      .map((item, index) => (item.price === null ? null : `${x(index).toFixed(2)},${(95 - ((item.price - minimum) / span) * 90).toFixed(2)}`))
      .filter(Boolean)
      .join(" ");
    parts.push(`<polyline class="plan-line price" points="${points}"></polyline>`);
    if (priceAxis) priceAxis.innerHTML = `<span>${num(maximum * 100, 0)} ct</span><span>${num(minimum * 100, 0)} ct</span>`;
  } else if (priceAxis) {
    priceAxis.innerHTML = "";
  }
  const socs = data.map((item) => item.soc).filter((value) => value !== null);
  if (!hidden.has("soc") && socs.length > 1) {
    const points = data
      .map((item, index) => (item.soc === null ? null : `${x(index).toFixed(2)},${(100 - item.soc).toFixed(2)}`))
      .filter(Boolean)
      .join(" ");
    parts.push(`<polyline class="plan-line soc" points="${points}"></polyline>`);
  }
  svg.innerHTML = parts.join("");
}

function renderPlanBarsAxis(data, stepMs) {
  const axis = $("#planBarsAxis");
  if (!axis) return;
  const every = Math.max(1, Math.round(3_600_000 / stepMs));
  const withMinutes = stepMs < 3_600_000;
  axis.innerHTML = data.map((item, index) => {
    if (index % every !== 0) return "<span></span>";
    const date = new Date(item.start);
    return `<span>${withMinutes ? timeLabel(date) : `${date.getHours()}u`}</span>`;
  }).join("");
}

function renderPlanChartMeta(stepMs = 3_600_000) {
  const sub = $("#planChartSub");
  const range = planChartRange();
  if (sub && range) {
    const hours = Math.max(1, Math.round((range.end - range.start) / 3_600_000));
    sub.textContent = `${hours} uur · per kwartier · schaal ±${num(planPowerLimitKw(), 0)} kW`;
  }
  const solver = $("#planSolverMeta");
  const strategy = state.status?.strategy || state.config?.optimizer?.strategy;
  if (solver) {
    solver.textContent = strategy === "off"
      ? "Planner uit"
      : `MILP ${num(Number(state.optimizer?.last_solve_ms || 0) / 1000, 1)} s`;
  }
  const cost = $("#planForecastCost");
  if (cost) cost.textContent = strategy === "off" ? "geen planning" : `verwacht ${euro(planCostEur())}`;
}

function renderPlanBars() {
  const host = $("#planBars");
  if (!host) return;
  const { data, stepMs } = planBarData();
  state.planBarData = data;
  const hidden = planHiddenSeries();
  const limitKw = planPowerLimitKw();
  const maxPos = Math.max(0.1, limitKw);
  const maxNeg = Math.max(0.001, limitKw);
  host.style.setProperty("--baseline", "50%");
  host.style.gap = data.length > 48 ? "1px" : "4px";
  const seg = (key, value, maximum, label) => (hidden.has(key) || value <= 0.01)
    ? ""
    : `<span class="seg ${key}" style="height:${Math.min(100, (value / maximum) * 100)}%" title="${esc(label)}"></span>`;
  host.innerHTML = data.map((item) => {
    const label = `${timeLabel(new Date(item.start))}–${timeLabel(new Date(item.end))}`;
    const positive = [
      seg("baseload", item.baseload, maxPos, `${label} · baseload ${num(item.baseload, 1)} kW`),
      seg("hp", item.hp, maxPos, `${label} · warmtepomp ${num(item.hp, 1)} kW`),
      seg("ev", item.ev, maxPos, `${label} · EV ${num(item.ev, 1)} kW`),
      seg("battery", item.charge, maxPos, `${label} · accu laadt ${num(item.charge, 1)} kW`),
    ].join("");
    const negative = [
      seg("pv", item.pv, Math.max(0.1, maxNeg), `${label} · zon ${num(item.pv, 1)} kW`),
      seg("battery", item.discharge, Math.max(0.1, maxNeg), `${label} · accu ontlaadt ${num(item.discharge, 1)} kW`),
    ].join("");
    return `<div class="plan-group"><div class="plan-neg">${negative}</div><div class="plan-pos">${positive}</div></div>`;
  }).join("");
  const powerAxis = $("#planPowerAxis");
  if (powerAxis) {
    powerAxis.innerHTML = `<span>+${num(limitKw, 0)} kW</span><span>0</span><span>−${num(limitKw, 0)} kW</span>`;
  }
  renderPlanPriceBackground();
  renderPlanBarLines(data, hidden);
  renderPlanBarsAxis(data, stepMs);
  $$("#planBarsLegend [data-plan-series]").forEach((button) => {
    const off = hidden.has(button.dataset.planSeries);
    button.classList.toggle("off", off);
    button.setAttribute("aria-pressed", String(!off));
  });
  renderPlanChartMeta(stepMs);
}

function showPlanBarTooltip(event) {
  const host = $("#planBars");
  const tooltip = $("#planTooltip");
  const data = state.planBarData || [];
  if (!host || !tooltip || !data.length) return;
  const rect = host.getBoundingClientRect();
  const fraction = Math.min(0.999, Math.max(0, (event.clientX - rect.left) / rect.width));
  const item = data[Math.floor(fraction * data.length)];
  if (!item) return;
  const details = [];
  const push = (label, value) => { if (Math.abs(value) > 0.01) details.push(`${label} ${num(value, 1)} kW`); };
  push("EV", item.ev);
  push("warmtepomp", item.hp);
  push("accu laadt", item.charge);
  push("accu ontlaadt", item.discharge);
  push("zon", item.pv);
  push("baseload", item.baseload);
  const price = item.price === null ? "—" : `${num(item.price * 100, 1)} ct`;
  const soc = item.soc === null ? "—" : `${num(item.soc, 0)}%`;
  tooltip.innerHTML = `<strong>${timeLabel(new Date(item.start))}–${timeLabel(new Date(item.end))}</strong>${details.map((line) => `<span>${line}</span>`).join("")}<span>prijs ${price} · SoC ${soc}</span>`;
  tooltip.classList.remove("hidden");
  const plot = tooltip.parentElement?.getBoundingClientRect();
  const offset = plot ? rect.left - plot.left : 0;
  tooltip.style.left = `${Math.min(offset + rect.width - 70, Math.max(offset + 70, offset + fraction * rect.width))}px`;
}

function hidePlanBarTooltip() {
  $("#planTooltip")?.classList.add("hidden");
}

function activeWindow(slots, field, minimum = 100) {
  const active = slots.filter((slot) => Number(slot[field] || 0) > minimum);
  if (!active.length) return "";
  return `${timeLabel(active[0].start)}–${timeLabel(active[active.length - 1].end)}`;
}

function planAssetReason(kind, slots) {
  if (kind.startsWith("Accu")) {
    const parts = [];
    const charge = activeWindow(slots, "battery_charge_w");
    const discharge = activeWindow(slots, "battery_discharge_w");
    if (charge) parts.push(`laden ${charge}`);
    if (discharge) parts.push(`ontladen ${discharge}`);
    return parts.join(", ") || "geen actie";
  }
  if (kind.startsWith("Auto")) {
    const window = activeWindow(slots, "ev_power_w");
    return window ? `laden ${window}` : "niet gepland";
  }
  if (kind.startsWith("Warmtepomp")) {
    const window = activeWindow(slots, "hp_power_w");
    return window ? `aan ${window}` : "niet gepland";
  }
  if (kind.startsWith("Baseload")) return "vlak, niet verschuifbaar";
  return "levert, prioriteit eigen verbruik";
}

function renderPlanAssets() {
  const body = $("#planAssetsBody");
  if (!body) return;
  const slots = planWindowSlots();
  const batteryName = assetLabel("battery", "");
  const evName = assetLabel("ev_charger", "");
  const hpName = assetLabel("heat_pump", "");
  const pvName = assetLabel("pv_inverter", "");
  const discharge = planEnergyKwh(slots, "battery_discharge_w");
  const evKwh = planEnergyKwh(slots, "ev_power_w");
  const hpKwh = planEnergyKwh(slots, "hp_power_w");
  const baseKwh = planEnergyKwh(slots, "baseload_w");
  const pvKwh = planEnergyKwh(slots, "pv_w");
  const total = discharge + evKwh + hpKwh + baseKwh - pvKwh;
  const cost = planCostEur(slots);
  const positive = Math.max(0.001, discharge + evKwh + hpKwh + baseKwh);
  const meta = $("#planAssetsMeta");
  if (meta) meta.textContent = `${num(Math.abs(total), 1)} kWh · komende 24 uur`;
  if (!slots.length) {
    body.innerHTML = `<tr><td colspan="5" class="empty">Nog geen plan beschikbaar.</td></tr>`;
    return;
  }
  const rows = [
    [`Accu${batteryName ? ` · ${batteryName}` : ""}`, discharge],
    [`Auto${evName ? ` · ${evName}` : ""}`, evKwh],
    [`Warmtepomp${hpName ? ` · ${hpName}` : ""}`, hpKwh],
    ["Baseload woning", baseKwh],
    [`PV${pvName ? ` · ${pvName}` : ""}`, -pvKwh],
  ];
  const maxAbs = Math.max(...rows.map(([, value]) => Math.abs(value)), 0.1);
  const html = rows.map(([label, kwh], index) => {
    const share = Math.min(100, (Math.abs(kwh) / maxAbs) * 100);
    const rowCost = index < 4 ? cost * (Math.max(0, kwh) / positive) : 0;
    return `<tr><td>${esc(label)}</td><td class="share-cell"><span class="share-bar"><i style="width:${share}%"></i></span></td><td class="num">${num(kwh, 1)} kWh</td><td class="num">${euro(rowCost)}</td><td class="asset-reason">${esc(planAssetReason(label, slots))}</td></tr>`;
  }).join("");
  const average = positive > 0 ? cost / positive : 0;
  const totalRow = `<tr class="ledger-total-row"><td><strong>Totaal</strong></td><td class="asset-reason">netto ${num(Math.abs(total), 1)} kWh</td><td class="num"><strong>${num(total, 1)} kWh</strong></td><td class="num"><strong>${euro(cost)}</strong></td><td class="asset-reason">incl. ${num(average, 2)} €/kWh gemiddeld</td></tr>`;
  body.innerHTML = html + totalRow;
}

function executionReason(row) {
  const delta = Number(row.delta_w || 0);
  if (Math.abs(delta) < 200) return "volgens plan";
  const diffs = [
    ["accu", Number(row.actual_battery_w || 0) - Number(row.planned_battery_w || 0)],
    ["EV", Number(row.actual_ev_w || 0) - Number(row.planned_ev_w || 0)],
    ["warmtepomp", Number(row.actual_hp_w || 0) - Number(row.planned_hp_w || 0)],
  ].sort((left, right) => Math.abs(right[1]) - Math.abs(left[1]));
  if (Math.abs(diffs[0][1]) >= 200) {
    return `${diffs[0][0]} wijkt ${num(Math.abs(diffs[0][1]) / 1000, 1)} kW ${diffs[0][1] > 0 ? "hoger" : "lager"} af`;
  }
  return "net wijkt af";
}

function renderPlanExecution() {
  const body = $("#planExecutionBody");
  if (!body) return;
  const rows = state.planExecution || [];
  if (!rows.length) {
    body.innerHTML = `<tr><td colspan="5" class="empty">Nog geen afgesloten kwartieren.</td></tr>`;
    return;
  }
  body.innerHTML = rows.map((row) => {
    const planned = Number(row.planned_w || 0);
    const actual = Number(row.actual_w || 0);
    const delta = Number(row.delta_w || 0);
    const sign = delta > 0 ? "+" : delta < 0 ? "−" : "";
    return `<tr><td>${timeLabel(row.start)}</td><td class="num">${num(planned / 1000, 1)} kW</td><td class="num">${num(actual / 1000, 1)} kW</td><td class="num">${sign}${num(Math.abs(delta) / 1000, 1)} kW</td><td class="asset-reason">${esc(executionReason(row))}</td></tr>`;
  }).join("");
}

function renderNextSolve() {
  const optimizer = state.optimizer || state.status?.optimizer || {};
  const next = optimizer.next_run ? new Date(optimizer.next_run) : null;
  const last = optimizer.last_run ? new Date(optimizer.last_run) : null;
  const interval = Number(state.config?.optimizer?.interval_s || 60);
  const intervalEl = $("#nextSolveInterval");
  if (intervalEl) intervalEl.textContent = `elke ${interval >= 60 ? `${num(interval / 60, 0)} min` : `${num(interval, 0)} s`}`;
  const timeEl = $("#nextSolveTime");
  if (timeEl) {
    timeEl.textContent = next
      ? new Intl.DateTimeFormat("nl-NL", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: TZ }).format(next)
      : "—";
  }
  const remaining = next ? Math.max(0, (next.getTime() - Date.now()) / 1000) : null;
  const planSlots = state.plan?.slots || [];
  const horizonHours = planSlots.length > 1
    ? Math.round((new Date(planSlots[planSlots.length - 1].end).getTime() - new Date(planSlots[0].start).getTime()) / 3_600_000)
    : null;
  const meta = $("#nextSolveMeta");
  if (meta) {
    meta.textContent = `${remaining === null ? "wacht op een solve" : `over ${num(remaining, 0)} s`}${horizonHours ? ` · horizon ${horizonHours} u` : ""}`;
  }
  const fill = $("#nextSolveFill");
  if (fill) {
    const total = last && next ? Math.max(1, next.getTime() - last.getTime()) : 1;
    const done = last ? Math.min(1, Math.max(0, (Date.now() - last.getTime()) / total)) : 0;
    fill.style.width = `${Math.round(done * 100)}%`;
  }
  const slots = $("#nextSolveSlots");
  if (slots) slots.textContent = `${(state.plan?.slots || []).length} van 96`;
  const solver = $("#nextSolveSolver");
  if (solver) solver.textContent = optimizer.solver ? `${optimizer.solver} · ${num(Number(optimizer.last_solve_ms || 0) / 1000, 1)} s` : "—";
  const status = $("#nextSolveStatus");
  if (status) status.textContent = optimizer.feasible ? "zinvol" : "geen plan";
}

function renderPlanRules() {
  const list = $("#planRulesList");
  if (!list) return;
  const safety = state.config?.safety || {};
  const ev = state.config?.ev || {};
  const fuse = Number(state.status?.safety?.fuse_limit_a || state.config?.grid?.fuse_a || 0);
  const rules = [
    ["Veiligheidslus", safety.watchdog_enabled === false ? "uit" : `${num(Number(safety.interval_s || 1), 0)} s`],
    ["Fasegrens", fuse ? `${num(fuse, 0)} A` : "—"],
    ["DLB · EV", ev.min_current_a ? `${num(Number(ev.min_current_a), 1)} A` : "—"],
    ["Dead-man", safety.deadman_timeout_s ? `${num(Number(safety.deadman_timeout_s), 0)} s` : "—"],
  ];
  const count = $("#planRulesCount");
  if (count) count.textContent = `${rules.length} regels`;
  list.innerHTML = rules.map(([label, value]) => `<div class="plan-rule"><span>${label}</span><strong>${value}</strong></div>`).join("");
}

function presetRowsHtml(results) {
  const active = state.status?.strategy || state.config?.optimizer?.strategy;
  const sorted = [...results].sort((left, right) => Number(left.optimized_cost_eur) - Number(right.optimized_cost_eur));
  const chosen = sorted.find((row) => row.key === active);
  const others = sorted.filter((row) => row !== chosen).slice(0, 2);
  // Zonder actieve modus (planner uit) valt er niets te markeren; toon dan
  // alle regels, inclusief de nulmeting, zodat de vergelijking zichtbaar blijft.
  const rows = chosen ? [chosen, ...others] : sorted;
  const baselineCost = Number((results.find((row) => row.key === "no_smart_control") || {}).optimized_cost_eur || 0);
  const max = Math.max(...rows.map((row) => Number(row.optimized_cost_eur || 0)), 0.01);
  return rows.map((row) => {
    const width = Math.max(6, Math.min(100, (Number(row.optimized_cost_eur || 0) / max) * 100));
    const isActive = row.key === active;
    const isBaseline = row.key === "no_smart_control";
    let suffix = isActive ? " · actief" : "";
    if (isBaseline) {
      suffix += " · basis";
    } else {
      const diff = Number(row.optimized_cost_eur || 0) - baselineCost;
      suffix += diff > 0 ? ` · +${euro(diff)}` : diff < 0 ? ` · −${euro(Math.abs(diff))}` : " · gelijk";
    }
    return `<div class="preset-row${isActive ? " active" : ""}${isBaseline ? " baseline" : ""}"><span class="label">${esc(row.label)}${suffix}</span><span class="bar"><i style="width:${width}%"></i></span><span class="amount">${euro(row.optimized_cost_eur)}</span></div>`;
  }).join("");
}

function renderPlanPresets() {
  const host = $("#presetComparison");
  if (!host) return;
  const meta = $("#planPresetMeta");
  const strategy = state.status?.strategy || state.config?.optimizer?.strategy;
  if (meta) meta.textContent = strategy === "off" ? "planner uit" : `plan · ${euro(planCostEur())}`;
  const results = state.presetResults || [];
  if (!results.length) {
    host.innerHTML = `<p class="muted">Nog geen vergelijking.</p>`;
    return;
  }
  host.innerHTML = presetRowsHtml(results);
}

function renderPlanDay() {
  renderPlanBars();
  renderPlanAssets();
  renderPlanExecution();
  renderNextSolve();
  renderPlanRules();
  renderPlanPresets();
  const summary = dayCostSummary();
  $("#planSlotCount").textContent = `${state.dayTimeline.length} kwartieren · ${summary.coverage < 0.98 ? "deels plan" : "plan + werkelijk"}`;
}

async function loadPlanExecution() {
  try {
    const data = await api("plan/execution?slots=4");
    state.planExecution = data.slots || [];
  } catch (error) {
    state.planExecution = [];
  }
}

async function loadPlan() {
  const data = await api("plan");
  state.plan = data.plan;
  state.optimizer = data.optimizer;
  await loadDayData();
  await loadPlanExecution();
  renderPlanSummary();
  renderOverviewDay();
  drawPriceChart();
  drawPlanChart();
  renderPlanTable();
  renderPlannerStatus();
  await loadModelHealth();
}
async function refreshAll(showToast = false) {
  if (state.pending) return;
  state.pending = true;
  try {
    await loadStatus();
    await loadControlPlane();
    await loadPrices();
    await loadForecast();
    await loadPlan();
    if (state.tab === "kosten") await loadCosts();
    if (state.tab === "laden") await loadSessions();
    if (state.tab === "instellingen" && !state.config) await loadConfig();
    if (showToast) toast("Overzicht verversd.", "ok", 1800);
  } catch (error) {
    console.error(error);
    if (showToast) toast(error.message || "Verversen mislukt.", "err");
  } finally {
    state.pending = false;
    state.lastRefresh = Date.now();
  }
}

function setCardValue(id, value) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = value;
}

function renderCurrentPrice() {
  const price = state.prices?.current || null;
  const el = $("#nowPrice");
  if (!price || !el) return;
  const dynamic = String(state.config?.tariffs?.contract_type || "").startsWith("dynamic");
  el.textContent = `${dynamic ? "EPEX " : ""}${num(price.import_eur_kwh, 3)} €/kWh`;
}

function renderPlannerStatus(status = state.status) {
  const control = status?.battery_control;
  const controlEl = $("#batteryControlState");
  if (controlEl) {
    if (!control) {
      controlEl.textContent = "geen Deye-controller";
      controlEl.className = "muted";
    } else if (!control.enabled) {
      controlEl.textContent = "besturing uit";
      controlEl.className = "warn";
    } else if (!control.ready) {
      controlEl.textContent = `niet gereed${control.reason ? ` · ${control.reason}` : ""}`;
      controlEl.className = "neg";
    } else if (control.state && control.state !== "active" && control.state !== "idle") {
      controlEl.textContent = `${control.state}${control.last_error ? ` · ${control.last_error}` : ""}`;
      controlEl.className = "neg";
    } else {
      controlEl.textContent = "gereed";
      controlEl.className = "pos";
    }
  }
  const plan = state.plan?.slots || [];
  const now = Date.now();
  const slot = plan.find((item) => new Date(item.start).getTime() <= now && now < new Date(item.end).getTime());
  const batteryEl = $("#plannerBatteryState");
  if (batteryEl) {
    if (!slot) {
      batteryEl.textContent = "geen plan";
      batteryEl.className = "muted";
    } else {
      const planned = Number(slot.battery_charge_w || 0) - Number(slot.battery_discharge_w || 0);
      const reason = reasonLabel(slot.reason);
      if (planned > 50) {
        batteryEl.textContent = `laden ${num(planned)} W · ${reason}`;
        batteryEl.className = "pos";
      } else if (planned < -50) {
        batteryEl.textContent = `ontladen ${num(-planned)} W · ${reason}`;
        batteryEl.className = "neg";
      } else {
        const localCt = Boolean(
          state.config?.battery?.local_self_consumption
          && control?.enabled
          && control?.ready
          && control?.remote_active === false
        );
        batteryEl.textContent = localCt
          ? `lokaal eigen verbruik · CT-loop`
          : `hold · ${reason}`;
        batteryEl.className = localCt ? "pos" : "muted";
      }
    }
  }
  const evEl = $("#plannerEvState");
  if (evEl) {
    const evMode = state.config?.ev?.mode || "smart";
    if (!state.config?.ev?.enabled) {
      evEl.textContent = "niet geconfigureerd";
      evEl.className = "muted";
    } else if (slot && slot.ev_connected) {
      const label = EV_MODE_LABELS[evMode] || evMode;
      evEl.textContent = `${label} · ${num(slot.ev_power_w)} W`;
      evEl.className = slot.ev_power_w > 50 ? "pos" : "muted";
    } else {
      evEl.textContent = `${EV_MODE_LABELS[evMode] || evMode} · niet aangesloten`;
      evEl.className = "muted";
    }
  }
  const hpEl = $("#plannerHpState");
  if (hpEl) {
    const hpAsset = (state.config?.assets || []).find((asset) => asset.kind === "heat_pump");
    const hpCaps = new Set(hpAsset?.capabilities || []);
    const hpControllable = hpCaps.has("sg_ready") || hpCaps.has("set_on_off");
    if (!state.config?.heat_pump?.enabled) {
      hpEl.textContent = "niet geconfigureerd";
      hpEl.className = "muted";
    } else if (!hpControllable) {
      hpEl.textContent = "alleen meten";
      hpEl.className = "muted";
    } else if (slot && slot.hp_on) {
      hpEl.textContent = `aan ${num(slot.hp_power_w)} W`;
      hpEl.className = "pos";
    } else {
      hpEl.textContent = "uit";
      hpEl.className = "muted";
    }
  }

}

function renderStatus(status) {
  if (!status) return;
  const house = status.house || {};
  const now = new Date();
  $("#todayLabel").textContent = dayFmt.format(now);
  if (state.config?.site?.name) {
    const siteName = $("#siteName");
    if (siteName) siteName.textContent = state.config.site.name;
  }
  const mode = status.mode || "simulation";
  const chip = $("#modeChip");
  chip.className = `mode-chip ${mode === "simulation" ? "simulation" : mode === "dry_run" ? "dry" : "live"}`;
  $("#modeLabel").textContent = mode === "simulation" ? "Demo" : mode === "dry_run" ? "Dry-run" : "Live";
  const meterHealth = status.data_health?.meter;
  $("#lastUpdate").textContent = meterHealth?.available
    ? `${timeLabel(status.now)} · CT ${num(meterHealth.received_age_s, 0)} s`
    : timeLabel(status.now);
  if (meterHealth?.available) {
    $("#lastUpdate").title = `Meetkwaliteit: ${meterHealth.quality} · bron ${num(meterHealth.source_age_s, 1)} s · sequence ${meterHealth.sequence}`;
  }
  $("#solverInfo").textContent = status.optimizer?.solver ? `${status.optimizer.solver} · ${num(status.optimizer.last_solve_ms, 0)} ms` : "nog geen solve";
  $("#planInfo").textContent = status.optimizer?.feasible ? `${euro(status.optimizer.objective_eur)} vooruit` : "geen geldig plan";
  const loopLabel = $("#loopLabel");
  if (loopLabel) loopLabel.textContent = status.safety?.tripped ? "Lus aandacht" : "Lus OK · 1 s";
  $("#loopChip")?.classList.toggle("warn", Boolean(status.safety?.tripped));
  const solveChip = $("#solveChip");
  if (solveChip) {
    solveChip.textContent = status.optimizer?.last_run
      ? `Plan ${timeLabel(status.optimizer.last_run)} · ${num(Number(status.optimizer.last_solve_ms || 0) / 1000, 1)} s`
      : "Plan —";
  }
  updateStrategyUI();
  renderNowCard(status);
  renderCommands(status);
  renderOverviewTasks(status);
  renderOverviewFooter(status);
  renderCurrentPrice();

  const safetyEmergency = Boolean(status.safety?.emergency_active);
  $("#safetyState").textContent = safetyEmergency
    ? "noodafschakeling"
    : status.safety?.dlb_active
      ? "actief grijpt in"
      : "rustig";
  $("#safetyState").className = safetyEmergency ? "neg" : status.safety?.dlb_active ? "warn" : "pos";
  $("#watchdogState").textContent = status.watchdog?.triggered ? "dead-man actief" : status.watchdog?.ok === false ? "verouderd" : "in orde";
  $("#watchdogState").className = status.watchdog?.triggered ? "neg" : "pos";
  const adapters = Object.entries(status.adapters || {});
  const online = adapters.filter(([, value]) => value === "online" || value === "degraded").length;
  $("#adapterState").textContent = adapters.length ? `${online}/${adapters.length} online` : "geen adapters";
  $("#adapterState").className = adapters.length && online === adapters.length ? "pos" : adapters.length ? "neg" : "muted";
  const safeMode = Boolean(status.safe_mode);
  $("#safeModeState").textContent = safeMode ? "veilige modus · alleen lezen" : "normaal";
  $("#safeModeState").className = safeMode ? "warn" : "pos";
  $("#ledgerState").textContent = state.health?.database ? "database actief" : "databasefout";
  $("#ledgerState").className = state.health?.database ? "pos" : "neg";
  renderPlannerStatus(status);
  renderBatteryManual();
  const loopAlert = Boolean(status.safety?.tripped || status.watchdog?.ok === false || status.safe_mode);
  $("#overallStatus").textContent = loopAlert ? "Aandacht" : "OK · 1 s";
  $("#overallStatus").className = `status-pill ${loopAlert ? "warn" : "ok"}`;
  $("#footerDb").textContent = `${adapters.length} adapter(s) · ${state.health?.mode || ""}`;

  const warnings = status.warnings || [];
  const dismissedWarning = localStorage.getItem("hems-dismissed-warning") || "";
  if (dismissedWarning && !warnings.includes(dismissedWarning)) {
    localStorage.removeItem("hems-dismissed-warning");
  }
  const visibleWarnings = warnings.filter((warning) => warning !== dismissedWarning && warning !== localStorage.getItem("hems-dismissed-warning"));
  const warningList = $("#warningList");
  if (warningList && !warningList.contains(document.activeElement)) {
    warningList.innerHTML = warnings.slice(0, 5).map((warning) => `<div class="warning-item">${esc(warning)}</div>`).join("");
  }
  const warningCount = $("#warningCount");
  if (warningCount) warningCount.textContent = String(warnings.length);
  const noDevices = Boolean(state.config?.setup_completed) && !(state.config.assets || []).length;
  [$("#runPlanBtn")].forEach((button) => {
    if (!button) return;
    button.disabled = noDevices;
    button.title = noDevices ? "Voeg eerst een apparaat toe" : "";
  });
  if (noDevices && !state.alertDismissed) {
    $("#alertText").textContent = "Nog geen apparaat gekoppeld. Voeg je HomeWizard P1-meter toe via Instellingen → Apparaten & adapters.";
    $("#alertBanner").classList.remove("hidden");
  } else if (status.setup_required && !state.alertDismissed) {
    $("#alertText").textContent = "De installatie is nog niet afgerond. Kies je prijsbron en leverancier in Instellingen → Contract & tarief.";
    $("#alertBanner").classList.remove("hidden");
  } else if (visibleWarnings.length && !state.alertDismissed) {
    $("#alertText").textContent = visibleWarnings[0];
    $("#alertBanner").classList.remove("hidden");
  } else if (!visibleWarnings.length) {
    $("#alertBanner").classList.add("hidden");
  }
  renderSmartPlugs(status);
  if (state.tab === "planning") renderNextSolve();
}

function renderSmartPlugs(status) {
  const panel = $("#smartPlugPanel");
  if (!panel) return;
  const assets = (status?.house?.assets || []).filter((asset) => asset.kind === "smart_plug");
  panel.classList.toggle("hidden", assets.length === 0);
  if (!assets.length) return;
  const configured = new Map((state.config?.assets || []).map((asset) => [asset.id, asset]));
  $("#smartPlugCount").textContent = `${assets.length} apparaat/apparaten`;
  $("#smartPlugList").innerHTML = assets.map((asset) => {
    const configAsset = configured.get(asset.asset_id);
    const switchOn = asset.extra?.switch_on;
    const controllable = (configAsset?.capabilities || []).includes("set_on_off");
    return `<div class="smart-plug-row">
      <div><strong>${esc(configAsset?.name || asset.asset_id)}</strong><span>${switchOn === true ? "aan" : switchOn === false ? "uit" : "status onbekend"} · ${num(asset.power_w)} W${asset.energy_kwh !== null && asset.energy_kwh !== undefined ? ` · ${num(asset.energy_kwh, 2)} kWh` : ""}</span></div>
      ${controllable && switchOn !== null && switchOn !== undefined ? `<button class="secondary-btn" type="button" data-smart-plug-toggle="${esc(asset.asset_id)}" data-smart-plug-on="${switchOn ? "0" : "1"}">${switchOn ? "Uitzetten" : "Aanzetten"}</button>` : `<span class="status-pill ${asset.online ? "ok" : "warn"}">${asset.online ? "online" : "offline"}</span>`}
    </div>`;
  }).join("");
  if (!panel.dataset.bound) {
    panel.dataset.bound = "1";
    panel.addEventListener("click", async (event) => {
      const button = event.target.closest("[data-smart-plug-toggle]");
      if (!button) return;
      button.disabled = true;
      try {
        await api(`devices/${encodeURIComponent(button.dataset.smartPlugToggle)}/command`, {
          method: "POST",
          body: { action: "set_on_off", value: Number(button.dataset.smartPlugOn) },
        });
        await loadStatus();
        await loadSessions?.();
      } catch (error) {
        toast(error.message, "err", 6000);
      } finally {
        button.disabled = false;
      }
    });
  }
}

/* ------------------------------------------------------------------ */
/* Energiehuis                                                        */
/* ------------------------------------------------------------------ */
const EH_CLOUD_DEFS = [
  { key: "house", text: "house", cloud: "ehCloudHouse", value: "ehHouseValue", sub: "ehHouseSub", icon: "eh-i-house", title: "Huisverbruik", className: "eh-cloud-house", configured: null },
  { key: "solar", text: "solar", cloud: "ehCloudSolar", value: "ehSolarValue", sub: "ehSolarSub", icon: "eh-i-solar", title: "Zonnepanelen", className: "eh-cloud-solar", configured: "solar" },
  { key: "grid", text: "grid", cloud: "ehCloudGrid", value: "ehGridValue", sub: "ehGridSub", icon: "eh-i-grid", title: "Net-aansluiting", className: "eh-cloud-grid", configured: "grid" },
  { key: "battery", text: "battery", cloud: "ehCloudBattery", value: "ehBatteryValue", sub: "ehBatterySub", icon: "eh-i-battery", title: "Thuisbatterij", className: "eh-cloud-battery", configured: "battery" },
  { key: "ev", text: "ev", cloud: "ehCloudEv", value: "ehEvValue", sub: "ehEvSub", icon: "eh-i-ev", title: "Laadpaal", className: "eh-cloud-ev", configured: "ev" },
  { key: "heat_pump", text: "hp", cloud: "ehCloudHeatPump", value: "ehHeatPumpValue", sub: "ehHeatPumpSub", icon: "eh-i-pump", title: "Warmtepomp", className: "eh-cloud-heat-pump", configured: "heat_pump" },
];

function ehSetText(id, text) {
  const element = document.getElementById(id);
  if (element) element.textContent = text;
}

function ehShow(id, visible) {
  const element = typeof id === "string" ? document.getElementById(id) : id;
  if (element) element.classList.toggle("hidden", !visible);
}

function ehKw(watts, signed = false) {
  if (watts === null || watts === undefined || watts === "") return "—";
  const value = Number(watts);
  if (!Number.isFinite(value)) return "—";
  const kw = value / 1000;
  if (signed && kw > 0.0005) return `+${num(kw, 2)} kW`;
  if (signed && kw < -0.0005) return `−${num(Math.abs(kw), 2)} kW`;
  return `${num(kw, 2)} kW`;
}

function ehApplianceIcon(name) {
  const value = String(name || "").toLowerCase();
  if (value.includes("quooker") || value.includes("kraan")) return "eh-i-quooker";
  if (value.includes("vaatwasser") || value.includes("afwas")) return "eh-i-utensils";
  if (value.includes("wasmachine") || value.includes("was ")) return "eh-i-wasmachine";
  if (value.includes("droger") || value.includes("droog")) return "eh-i-dryer";
  if (value.includes("oven") || value.includes("magnetron")) return "eh-i-oven";
  if (value.includes("kookplaat") || value.includes("inductie") || value.includes("fornuis")) return "eh-i-cooktop";
  if (value.includes("server") || value.includes("rack") || value.includes("nas")) return "eh-i-server";
  return "eh-i-plugzap";
}

function ehApplianceRowHtml(appliance) {
  const name = appliance.name || "Apparaat";
  const hasPower = Boolean(appliance.power_available) && appliance.power_w !== null && appliance.power_w !== undefined;
  const hasEnergy = Boolean(appliance.today_kwh_available) && appliance.today_kwh !== null && appliance.today_kwh !== undefined;
  const powerText = hasPower ? ehKw(appliance.power_w) : "—";
  const energyText = hasEnergy ? `${num(appliance.today_kwh, 1)} kWh` : "—";
  const hasAny = hasPower || hasEnergy;
  const meta = hasAny ? `${powerText} | ${energyText}` : "geen meting";
  const hint = hasAny ? "Actueel en vandaag" : "Geen vermogens- of energiemeting beschikbaar";
  return `<div class="eh-app" title="${esc(hint)}">
    <span class="eh-app-icon"><svg viewBox="0 0 24 24"><use href="#${ehApplianceIcon(name)}"></use></svg></span>
    <span class="eh-app-copy"><span class="eh-app-name">${esc(name)}</span><span class="eh-app-meta${hasAny ? "" : " eh-no-measurement"}">${esc(meta)}</span></span>
  </div>`;
}

function ehOverigeTexts(overige) {
  const data = overige || {};
  const powerText = data.power_available && data.power_w !== null && data.power_w !== undefined ? ehKw(data.power_w) : "—";
  const energyText = data.today_kwh_available && data.today_kwh !== null && data.today_kwh !== undefined ? `${num(data.today_kwh, 1)} kWh` : "—";
  const meta = powerText === "—" && energyText === "—" ? "—" : `${powerText} | ${energyText}`;
  return { meta, estimated: Boolean(data.estimated) };
}

function ehEnergyTexts(data) {
  const current = data.current || {};
  const today = data.today || {};
  const hasToday = Boolean(today.until);
  const todayKwh = (value, suffix = "vandaag") => {
    if (!hasToday || value === null || value === undefined) return "—";
    return `${num(value, 1)} kWh ${suffix}`;
  };
  return {
    house: { value: ehKw(current.home_w), sub: hasToday ? `${num(today.home_kwh, 1)} kWh vandaag` : "—" },
    solar: { value: ehKw(current.solar_w), sub: todayKwh(today.solar_kwh) },
    grid: {
      value: ehKw(current.grid_w, true),
      sub: hasToday
        ? `${num(today.grid_export_kwh, 1)} kWh export · ${num(today.grid_import_kwh, 1)} kWh import`
        : "—",
    },
    battery: {
      value: ehKw(current.battery_w, true),
      sub: hasToday
        ? `${num(today.battery_charge_kwh, 1)} kWh geladen · ${num(today.battery_discharge_kwh, 1)} kWh ontladen`
        : "—",
    },
    ev: { value: ehKw(current.ev_w), sub: todayKwh(today.ev_kwh) },
    hp: { value: ehKw(current.heat_pump_w), sub: todayKwh(today.heat_pump_kwh) },
  };
}

function ehCloudSpecs(data) {
  const configured = data.configured || {};
  const current = data.current || {};
  const texts = ehEnergyTexts(data);
  return EH_CLOUD_DEFS.filter((definition) => !definition.configured || configured[definition.configured]).map((definition) => {
    let title = definition.title;
    if (definition.key === "battery" && current.battery_soc_pct !== null && current.battery_soc_pct !== undefined) {
      title += ` <span class="eh-soc-pill">${num(current.battery_soc_pct, 0)}%</span>`;
    }
    return {
      className: definition.className,
      icon: definition.icon,
      title,
      value: texts[definition.text].value,
      sub: texts[definition.text].sub,
    };
  });
}

function ehEnergyHouseLatencyLabel(until) {
  return until ? `Dagtotalen t/m ${timeLabel(until)}` : "Dagtotalen t/m —";
}

function ehPanelShape(height) {
  const h = Math.max(200, Number(height) || 200);
  return `M 16 0 H 340 L 405 38 H 484 Q 500 38 500 54 V ${h - 16} Q 500 ${h} 484 ${h} H 16 Q 0 ${h} 0 ${h - 16} V 16 Q 0 0 16 0 Z`;
}

function ehEnergyHouseLayout(data) {
  const layout = data.layout || {};
  const count = Array.isArray(data.appliances) ? data.appliances.length : 0;
  const rows = clamp(Number(layout.rows) || (count <= 6 ? 3 : count <= 8 ? 4 : 5), 3, 5);
  const rawVisible = layout.visible;
  const visible = rawVisible === null || rawVisible === undefined || rawVisible === ""
    ? Math.min(count, 10)
    : clamp(Number(rawVisible) || 0, 0, 10);
  const hidden = Number.isFinite(Number(layout.hidden)) ? Math.max(0, Number(layout.hidden)) : Math.max(0, count - visible);
  return { rows, visible, hidden };
}

function renderEnergyHouseCompact(data) {
  const container = $("#ehCompact");
  if (!container) return;
  const clouds = ehCloudSpecs(data).map((cloud) => `<div class="eh-cloud ${cloud.className}">
    <span class="eh-cloud-icon"><svg viewBox="0 0 24 24"><use href="#${cloud.icon}"></use></svg></span>
    <span class="eh-cloud-copy"><span class="eh-cloud-title">${cloud.title}</span><span class="eh-cloud-value">${esc(cloud.value)}</span><span class="eh-cloud-sub">${esc(cloud.sub)}</span></span>
  </div>`).join("");
  const layout = ehEnergyHouseLayout(data);
  const appliances = Array.isArray(data.appliances) ? data.appliances : [];
  const visible = appliances.slice(0, layout.visible);
  const rowsHtml = visible.length
    ? visible.map(ehApplianceRowHtml).join("")
    : `<p class="eh-apps-empty">Nog geen slimme apparaten gekoppeld.</p>`;
  const overige = ehOverigeTexts(data.overige);
  const more = layout.hidden > 0 ? `+${layout.hidden} meer` : "";
  const cutoff = ehEnergyHouseLatencyLabel(data.today?.until);
  container.innerHTML = `<div class="eh-compact-grid">${clouds}</div>
    <div class="eh-cpanel">
      <div class="eh-cpanel-head"><strong>Individuele Apparaten</strong><span>${esc(more)}</span></div>
      <div class="eh-cpanel-apps">${rowsHtml}</div>
      <div class="eh-cpanel-overige">
        <span class="eh-app-icon"><svg viewBox="0 0 24 24"><use href="#eh-i-plug"></use></svg></span>
        <span class="eh-app-copy"><span class="eh-overige-name">Overige apparaten ${overige.estimated ? `<span class="eh-overige-badge">geschat</span>` : ""}</span><span class="eh-overige-meta">${esc(overige.meta)}</span></span>
      </div>
    </div>
    <div class="eh-cutoff"><span class="eh-cutoff-dot"></span><span class="eh-cutoff-live">Live</span><span>·</span><span>${esc(cutoff)}</span></div>`;
}

function renderEnergyHouse() {
  const data = state.energyHouse;
  if (!data || !$("#energyHouseCard")) return;
  const configured = data.configured || {};
  const current = data.current || {};
  const today = data.today || {};
  const texts = ehEnergyTexts(data);

  // Lagen: alleen geconfigureerde huisonderdelen.
  ehShow("ehLayerSolar", Boolean(configured.solar));
  ehShow("ehLayerBattery", Boolean(configured.battery));
  ehShow("ehLayerHeatPump", Boolean(configured.heat_pump));
  ehShow("ehLayerEv", Boolean(configured.ev));
  ehShow("ehHems", Boolean(configured.any));

  // Textwolken.
  EH_CLOUD_DEFS.forEach((definition) => {
    const visible = !definition.configured || Boolean(configured[definition.configured]);
    ehShow(definition.cloud, visible);
    if (!visible) return;
    const values = texts[definition.text];
    ehSetText(definition.value, values.value);
    ehSetText(definition.sub, values.sub);
  });
  const soc = current.battery_soc_pct;
  ehShow("ehBatterySoc", configured.battery && soc !== null && soc !== undefined);
  if (soc !== null && soc !== undefined) ehSetText("ehBatterySoc", `${num(soc, 0)}%`);

  // Leidingen: geconfigureerd blijft zichtbaar; bij 0 W dooft de leiding.
  const overige = data.overige || {};
  const pipeState = {
    solar: { visible: Boolean(configured.solar), value: current.solar_w, reverse: false },
    grid: { visible: Boolean(configured.grid), value: current.grid_w, reverse: Number(current.grid_w) > 5 },
    battery: { visible: Boolean(configured.battery), value: current.battery_w, reverse: Number(current.battery_w) < -5 },
    ev: { visible: Boolean(configured.ev), value: current.ev_w, reverse: false },
    hp: { visible: Boolean(configured.heat_pump), value: current.heat_pump_w, reverse: false },
    apps: { visible: Boolean(configured.appliances), value: current.appliance_w, reverse: false },
    overige: { visible: Boolean(configured.any), value: overige.power_w, reverse: false },
  };
  Object.entries(pipeState).forEach(([key, pipe]) => {
    const group = document.querySelector(`.eh-pipe[data-pipe="${key}"]`);
    if (!group) return;
    const numeric = pipe.value === null || pipe.value === undefined ? NaN : Number(pipe.value);
    const active = pipe.visible && Number.isFinite(numeric) && Math.abs(numeric) >= 5;
    group.classList.toggle("is-hidden", !pipe.visible);
    group.classList.toggle("is-idle", pipe.visible && !active);
    group.classList.toggle("is-reverse", pipe.visible && active && Boolean(pipe.reverse));
  });

  // Apparatenpaneel.
  const panel = $("#ehPanel");
  const panelBg = $("#ehPanelBg");
  const panelPath = $("#ehPanelPath");
  const apps = $("#ehApps");
  const layout = ehEnergyHouseLayout(data);
  const allAppliances = Array.isArray(data.appliances) ? data.appliances : [];
  const visibleAppliances = allAppliances.slice(0, layout.visible);
  if (panel && panelBg && panelPath && apps) {
    panel.classList.remove("hidden");
    const panelHeight = 200 + (layout.rows - 3) * 42;
    const stageHeight = Math.max(620, 396 + panelHeight + 24);
    state.energyHouseStageHeight = stageHeight;
    panel.style.height = `${panelHeight}px`;
    panelBg.style.height = `${panelHeight}px`;
    panelBg.setAttribute("viewBox", `0 0 500 ${panelHeight}`);
    panelPath.setAttribute("d", ehPanelShape(panelHeight));
    apps.style.gridTemplateRows = `repeat(${layout.rows}, 42px)`;
    apps.innerHTML = visibleAppliances.length
      ? visibleAppliances.map(ehApplianceRowHtml).join("")
      : `<p class="eh-apps-empty">Nog geen slimme apparaten gekoppeld.</p>`;
    const more = $("#ehMore");
    if (more) {
      more.textContent = layout.hidden > 0 ? `+${layout.hidden} meer` : "";
      more.classList.toggle("hidden", layout.hidden <= 0);
    }
    const stage = $("#ehStage");
    if (stage) stage.style.height = `${stageHeight}px`;
  }
  const overigeTexts = ehOverigeTexts(overige);
  ehSetText("ehOverigeMeta", overigeTexts.meta);
  const badge = $("#ehOverigeBadge");
  if (badge) {
    badge.classList.toggle("hidden", !overigeTexts.estimated);
    badge.title = overigeTexts.estimated ? "Geschat: niet alle lasten zijn direct gemeten." : "";
  }

  // Dagtotalen-cutoff.
  ehSetText("ehCutoffLive", "Live");
  ehSetText("ehCutoffText", ehEnergyHouseLatencyLabel(today.until));
  $("#ehCutoff")?.classList.remove("is-error");

  renderEnergyHouseCompact(data);
  fitEnergyHouseScene();
}

async function loadEnergyHouse() {
  if (state.energyHouseLoading) return;
  state.energyHouseLoading = true;
  try {
    const data = await api("energy-house");
    state.energyHouse = data;
    state.energyHouseError = "";
    renderEnergyHouse();
  } catch (error) {
    state.energyHouseError = error?.message || "onbekend";
    $$(".eh-cutoff-live").forEach((element) => { element.textContent = "Geen live data"; });
    $$(".eh-cutoff").forEach((element) => element.classList.add("is-error"));
  } finally {
    state.energyHouseLoading = false;
  }
}

function fitEnergyHouseScene() {
  const card = $("#energyHouseCard");
  const wrap = $("#ehStageWrap");
  const stage = $("#ehStage");
  const compact = $("#ehCompact");
  if (!card || !wrap || !stage || !compact) return;
  const cardWidth = card.clientWidth;
  if (!cardWidth) return;
  // Op smalle schermen pas naar de compacte lijst zodra er data is; anders
  // blijft de huisillustratie zichtbaar in plaats van een lege kaart.
  const compactMode = cardWidth < 820 && Boolean(state.energyHouse);
  card.classList.toggle("is-compact", compactMode);
  compact.classList.toggle("hidden", !compactMode);
  wrap.classList.toggle("hidden", compactMode);
  if (compactMode) return;
  const width = wrap.clientWidth || cardWidth;
  const scale = Math.min(1.15, width / 1000);
  stage.style.transform = `scale(${scale})`;
  wrap.style.height = `${Math.round(state.energyHouseStageHeight * scale)}px`;
}

/* ------------------------------------------------------------------ */
/* EV-laadmodus                                                      */
/* ------------------------------------------------------------------ */
const EV_MODE_LABELS = { off: "Uit", pv: "PV", min_pv: "PV + min", smart: "Slim", fast: "Snel" };
const PRICE_LEVEL_LABELS = {
  very_cheap: "Zeer goedkoop",
  cheap: "Goedkoop",
  normal: "Normaal",
  expensive: "Duur",
  very_expensive: "Zeer duur",
};

function nextEvChargeBlock() {
  const slots = (state.plan?.slots || []).filter((slot) => Number(slot.ev_current_a || 0) > 0.01);
  if (!slots.length) return null;
  const now = Date.now();
  const upcoming = slots.filter((slot) => new Date(slot.end).getTime() > now);
  if (!upcoming.length) return null;
  let first = upcoming[0];
  let last = first;
  for (const slot of upcoming.slice(1)) {
    if (new Date(slot.start).getTime() === new Date(last.end).getTime()) {
      last = slot;
    } else {
      break;
    }
  }
  return { start: first.start, end: last.end };
}

function renderEvControl() {
  const assistBtn = $("#evAssistBtn");
  if (assistBtn) {
    const assist = Boolean(state.status?.ev_assist);
    assistBtn.textContent = assist ? "Accu-ondersteuning uit" : "Accu gebruiken voor deze sessie";
    assistBtn.classList.toggle("active", assist);
    assistBtn.title = "Alleen bij handmatige EV-boost (Snel/Direct laden).";
  }
  const switchBox = $("#evSwitchPhases");
  if (switchBox) setCheckboxIfIdle(switchBox, Boolean(state.config?.ev?.switch_phases));
  const buttons = $$("#evModeButtons [data-ev-mode]");
  if (!buttons.length) return;
  const ev = state.status?.house?.ev;
  const mode = state.config?.ev?.mode || ev?.mode || "smart";
  assistBtn?.classList.toggle("hidden", mode !== "fast");
  buttons.forEach((button) => button.classList.toggle("active", button.dataset.evMode === mode));
  const status = $("#evControlStatus");
  if (status) {
    status.textContent = EV_MODE_LABELS[mode] || mode;
    status.className = `status-pill ${ev?.connected ? "ok" : "warn"}`;
  }
  $("#evCurrent").textContent = ev ? `${num(ev.current_a, 1)} A` : "—";
  $("#evPower").textContent = ev ? `${num(ev.power_w, 0)} W` : "—";
  $("#evSoc").textContent = ev?.soc_pct !== null && ev?.soc_pct !== undefined ? `${num(ev.soc_pct, 0)}%` : "—";
  $("#evTarget").textContent = ev ? `${num(ev.target_soc_pct, 0)}%` : "—";
  $("#evRange").textContent = ev?.range_km !== null && ev?.range_km !== undefined ? `${num(ev.range_km, 0)} km` : "—";
  $("#evControlReason").textContent = !ev
    ? "Geen laadpaal geconfigureerd."
    : !ev.connected
      ? "Auto niet aangesloten."
      : (ev.status_reason || (mode === "smart" ? "De planner bepaalt het laadvenster." : "—"));
  const planInfo = $("#evPlanInfo");
  if (planInfo) {
    const block = mode === "smart" ? nextEvChargeBlock() : null;
    if (block) {
      const needed = ev?.energy_needed_kwh;
      planInfo.textContent = `Volgend laadblok: ${timeLabel(block.start)}–${timeLabel(block.end)}${needed ? ` · ${num(needed, 1)} kWh nodig` : ""}.`;
    } else {
      planInfo.textContent = mode === "smart" ? "De planner heeft nog geen laadblok voor vandaag." : "";
    }
    planInfo.classList.toggle("hidden", !planInfo.textContent);
  }
  const priority = state.config?.ev?.pv_priority === "battery_first" ? "Accu eerst" : "EV eerst";
  const priorityInfo = $("#evPriorityInfo");
  if (priorityInfo) {
    let text = `Energieprioriteit: ${priority}.`;
    if (priority === "Accu eerst") {
      text += " De planner geeft de accu voorrang en schroeft de EV terug binnen de zekering.";
    } else {
      text += " De EV houdt voorrang; de accu gebruikt de resterende ruimte.";
    }
    priorityInfo.textContent = text;
  }
  const socSource = ev?.soc_source === "home_assistant" ? "Home Assistant" : ev?.soc_source === "charger" ? "laadpaal" : "onbekend";
  const socAge = ev?.soc_updated_at ? ` · bijgewerkt ${timeLabel(ev.soc_updated_at)}` : "";
  const socError = state.status?.vehicle_soc?.error;
  $("#evSocInfo").textContent = ev
    ? (ev.soc_pct !== null && ev.soc_pct !== undefined
        ? `Auto-SoC ${num(ev.soc_pct, 0)}% via ${socSource}${socAge}${ev.soc_stale ? " · verouderd" : ""}.${socError ? ` ${socError}` : ""}`
        : `Nog geen auto-SoC via ${socSource}.${socError ? ` ${socError}` : ""}`)
    : "—";
  renderEvVehicleSelect();
  const direct = $("#evDirectBtn");
  if (direct) {
    const isDirect = mode === "fast";
    direct.textContent = isDirect ? "Stop direct laden" : "Direct laden";
    direct.className = isDirect ? "danger-btn" : "primary-btn";
  }
}

function renderEvVehicleSelect() {
  const select = $("#evVehicleSelect");
  if (!select || document.activeElement === select) return;
  const vehicles = state.config?.ev?.vehicles || [];
  const active = state.status?.active_vehicle || state.config?.ev?.active_vehicle || vehicles[0]?.id || "";
  const signature = `${vehicles.map((vehicle) => `${vehicle.id}:${vehicle.name}`).join("|")}#${active}`;
  if (select.dataset.signature === signature) return;
  select.dataset.signature = signature;
  select.innerHTML = vehicles.map((vehicle) => `<option value="${esc(vehicle.id)}" ${vehicle.id === active ? "selected" : ""}>${esc(vehicle.name)}</option>`).join("");
  select.onchange = () => { if (select.value) activateVehicle(select.value); };
}

async function toggleEvAssist() {
  const enabled = Boolean(state.status?.ev_assist);
  try {
    await api("ev/assist", { method: "PUT", body: { enabled: !enabled } });
    toast(!enabled ? "Accu-ondersteuning voor deze EV-sessie aan." : "Accu-ondersteuning uit; batterij Hold.", "ok");
    await loadStatus();
  } catch (error) {
    toast(error.message, "err");
  }
}

async function toggleEvDirect() {
  const mode = state.config?.ev?.mode || state.status?.house?.ev?.mode || "smart";
  if (mode === "fast") {
    await setEvMode(state.evDirectReturnMode || "smart");
  } else {
    state.evDirectReturnMode = mode;
    await setEvMode("fast");
  }
}

async function toggleEvSwitchPhases(event) {
  const enabled = Boolean(event.target.checked);
  try {
    await api("ev/switch-phases", { method: "PUT", body: { enabled } });
    if (state.config?.ev) state.config.ev.switch_phases = enabled;
    toast(enabled ? "Fasewisselen aan: HEMS wisselt op minimumstroom." : "Fasewisselen uit.", "ok");
    await loadStatus();
  } catch (error) {
    event.target.checked = !enabled;
    toast(`Fasewisselen wijzigen mislukt: ${error.message}`, "neg");
  }
}

async function setEvMode(mode) {
  try {
    await api("ev/mode", { method: "PUT", body: { mode } });
    if (state.config?.ev) state.config.ev.mode = mode;
    toast(`Laadmodus: ${EV_MODE_LABELS[mode] || mode}`, "ok");
    if (mode === "smart") {
      await api("plan/run", { method: "POST" });
      await loadPlan();
    }
    await loadStatus();
    } catch (error) {
    toast(`Laadmodus wijzigen mislukt: ${error.message}`, "neg");
  }
}

/* ------------------------------------------------------------------ */
/* Warmtepomp                                                        */
/* ------------------------------------------------------------------ */
function hasHeatPump() {
  return Boolean((state.config?.assets || []).some((asset) => asset.kind === "heat_pump"));
}

function updateHeatPumpNav() {
  const present = hasHeatPump();
  if (!present && state.deviceView === "warmtepomp") {
    state.deviceView = "laden";
    if (state.tab === "apparaten") renderDeviceView();
  }
}

async function loadHeatPump() {
  try {
    state.heatpump = await api("heatpump");
  } catch (error) {
    console.warn("Warmtepomp:", error);
    state.heatpump = null;
  }
  renderHeatPump();
  try { drawHeatPumpChart(); } catch (error) { console.error("Warmtepompgrafiek:", error); }
  if (state.status) renderStatus(state.status);
}

function renderHeatPump() {
  const data = state.heatpump;
  if (!data) return;
  const extra = data.extra || {};
  const current = data.state || {};
  const today = data.today || {};
  const season = data.season || {};

  const pill = $("#hpStatusPill");
  if (pill) {
    pill.textContent = extra.state || "onbekend";
    const healthy = data.health === "online" || data.health === "degraded";
    pill.className = `status-pill ${healthy ? "ok" : "warn"}`;
  }
  const updated = $("#hpUpdated");
  if (updated) {
    if (extra.measured_at) {
      const age = extra.age_s === undefined || extra.age_s === null ? null : Math.round(Number(extra.age_s));
      updated.textContent = `meting ${timeLabel(extra.measured_at)}${age !== null ? ` · ${age} s oud` : ""}`;
    } else {
      updated.textContent = data.health === "online" ? "wacht op eerste meting" : "geen meting";
    }
  }

  setCardValue("hpLiveMode", extra.state || "onbekend");
  const liveTemps = [extra.water_out_c, extra.water_in_c].filter((value) => value !== undefined && value !== null);
  setCardValue("hpLiveTemps", liveTemps.length === 2 ? `${num(liveTemps[0], 1)} / ${num(liveTemps[1], 1)} °C` : "—");
  setCardValue("hpLiveOutdoor", extra.outdoor_temp_c !== undefined && extra.outdoor_temp_c !== null ? `${num(extra.outdoor_temp_c, 1)} °C` : "—");
  setCardValue("hpLiveCompressor", extra.compressor_pct !== undefined && extra.compressor_pct !== null ? `${num(extra.compressor_pct, 0)} %` : "—");
  setCardValue("hpLiveFlow", extra.ch_flow_m3h !== undefined && extra.ch_flow_m3h !== null ? `${num(extra.ch_flow_m3h, 2)} m³/h` : "—");
  setCardValue("hpElectric", `${num(current.power_w)} W`);
  setCardValue("hpHeat", `${num(extra.power_out_w)} W`);
  setCardValue("hpCop", num(extra.cop, 1));
  setCardValue("hpSeasonCop", num(season.cop ?? extra.cop_seasonal, 2));
  setCardValue("hpCost", euro(today.cost_eur || 0));

  const rows = [
    ["Aanvoer", extra.water_out_c, "°C"],
    ["Retour", extra.water_in_c, "°C"],
    ["Huis-in (CV)", extra.water_house_in_c, "°C"],
    ["Buiten", extra.outdoor_temp_c, "°C"],
    ["Kamer", extra.indoor_temp_c, "°C"],
    ["Kamer-setpoint", extra.setpoint_c, "°C"],
    ["Tapwater boven", extra.dhw_top_c, "°C"],
    ["Tapwater onder", extra.dhw_bottom_c, "°C"],
    ["Tapwater-setpoint", extra.dhw_setpoint_c, "°C"],
    ["CV-flow", extra.ch_flow_m3h, "m³/h"],
    ["Tapwaterflow", extra.dhw_flow_m3h, "m³/h"],
  ].filter(([, value]) => value !== undefined && value !== null);
  const tempBody = $("#hpTempTable tbody");
  if (tempBody) {
    tempBody.innerHTML = rows.length
      ? rows.map(([label, value, unit]) => `<tr><td>${esc(label)}</td><td><strong>${num(value, 1)}</strong> ${esc(unit)}</td></tr>`).join("")
      : `<tr><td colspan="2" class="empty">Nog geen temperaturen.</td></tr>`;
  }

  setCardValue("hpTodayKwh", `${num(today.electric_kwh, 2)} kWh`);
  setCardValue("hpTodayHeat", `${num(today.heat_kwh, 1)} kWh`);
  setCardValue("hpTodayCop", num(today.cop, 2));
  setCardValue("hpTodayCost", euro(today.cost_eur || 0));
  const modeNote = $("#hpModeNote");
  if (modeNote) {
    const parts = [];
    if (season.electric_kwh !== undefined && season.electric_kwh !== null) {
      parts.push(`levenslang ${num(season.electric_kwh, 1)} kWh elektrisch en ${num(season.heat_kwh, 1)} kWh warmte`);
    }
    if (extra.gas_boiler) parts.push("gasboiler actief; gasverbruik wordt niet gemeten");
    modeNote.textContent = parts.join(" · ");
  }

  const tech = [
    ["Status", extra.state || "—"],
    ["Compressor", extra.compressor_pct !== undefined && extra.compressor_pct !== null ? `${num(extra.compressor_pct, 0)} %` : "—"],
    ["Toerental", extra.rpm !== undefined && extra.rpm !== null ? `${num(extra.rpm)} rpm` : "—"],
    ["CV-flow", extra.ch_flow_m3h !== undefined && extra.ch_flow_m3h !== null ? `${num(extra.ch_flow_m3h, 2)} m³/h` : "—"],
    ["Model", extra.model || data.asset?.model || "—"],
    ["Serienummer", extra.serial || "—"],
    ["Firmware", extra.firmware || "—"],
    ["Laatste meting", extra.measured_at ? timeLabel(extra.measured_at) : "—"],
  ];
  const techList = $("#hpTechList");
  if (techList) techList.innerHTML = tech.map(([label, value]) => `<li><span>${esc(label)}</span><strong>${esc(value)}</strong></li>`).join("");

  const warnBox = $("#hpWarnings");
  if (warnBox) {
    const warnings = data.warnings || [];
    warnBox.innerHTML = warnings.map((warning) => `<div class="warning-item">${esc(warning)}</div>`).join("");
  }
}

function drawHeatPumpChart() {
  const host = $("#hpBars");
  if (!host) return;
  const allSeries = state.heatpump?.series || { ts: [], power_w: [], cop: [] };
  const ts = allSeries.ts || [];
  if (!ts.length) {
    host.innerHTML = "";
    $("#hpLines").innerHTML = "";
    $("#hpPowerAxis").innerHTML = "";
    $("#hpCopAxis").innerHTML = "";
    $("#hpBarsAxis").innerHTML = "";
    $("#hpChartSub").textContent = "Nog geen metingen in de laatste 24 uur.";
    return;
  }
  const data = ts.map((value, index) => {
    const electric = Number(allSeries.power_w?.[index] || 0) / 1000;
    const copValue = allSeries.cop?.[index];
    const cop = copValue === null || copValue === undefined ? null : Number(copValue);
    const heat = cop !== null && cop > 0 ? electric * cop : 0;
    return { start: value, electric, heat, cop };
  });
  state.hpChartData = data;
  const maxSide = Math.max(0.1, ...data.map((item) => Math.max(item.electric, item.heat))) * 1.08;
  host.style.setProperty("--baseline", "50%");
  host.style.gap = data.length > 48 ? "1px" : "3px";
  const seg = (value, cls, label) => value <= 0.0001 ? "" : `<span class="seg ${cls}" style="height:${Math.min(100, (value / maxSide) * 100)}%" title="${esc(label)}"></span>`;
  host.innerHTML = data.map((item) => {
    const label = timeLabel(new Date(item.start));
    return `<div class="plan-group"><div class="plan-neg">${seg(item.electric, "electric", `${label} · elektrisch ${num(item.electric, 2)} kW`)}</div><div class="plan-pos">${seg(item.heat, "heat", `${label} · warmte ${num(item.heat, 2)} kW`)}</div></div>`;
  }).join("");
  const copValues = data.map((item) => item.cop).filter((value) => value !== null && Number.isFinite(value));
  const copMax = Math.max(2, ...copValues);
  if (copValues.length > 1) {
    const points = data.map((item, index) => item.cop === null ? null : `${(((index + 0.5) / data.length) * 100).toFixed(2)},${(95 - (Math.max(0, item.cop) / copMax) * 90).toFixed(2)}`).filter(Boolean).join(" ");
    $("#hpLines").innerHTML = `<polyline class="plan-line cop" points="${points}"></polyline>`;
    $("#hpCopAxis").innerHTML = `<span>COP ${num(copMax, 1)}</span><span>0</span>`;
  } else {
    $("#hpLines").innerHTML = "";
    $("#hpCopAxis").innerHTML = "";
  }
  $("#hpPowerAxis").innerHTML = `<span>+${num(maxSide, 1)} kW</span><span>0</span><span>−${num(maxSide, 1)} kW</span>`;
  const axis = $("#hpBarsAxis");
  const every = Math.max(1, Math.ceil(data.length / 8));
  axis.innerHTML = data.map((item, index) => index % every ? "<span></span>" : `<span>${esc(timeLabel(new Date(item.start)))}</span>`).join("");
  const first = new Date(data[0].start), last = new Date(data[data.length - 1].start);
  $("#hpChartSub").textContent = `${data.length} ${data.length === 1 ? "meting" : "metingen"} · ${timeLabel(first)}–${timeLabel(last)}`;
  if (!host.dataset.hpBound) {
    host.dataset.hpBound = "1";
    host.addEventListener("mousemove", (event) => {
      const points = state.hpChartData || [];
      const tooltip = $("#hpTooltip");
      if (!points.length || !tooltip) return;
      const rect = host.getBoundingClientRect();
      const fraction = Math.min(0.999, Math.max(0, (event.clientX - rect.left) / rect.width));
      const item = points[Math.floor(fraction * points.length)];
      if (!item) return;
      tooltip.innerHTML = `<strong>${timeLabel(new Date(item.start))}</strong><br>` +
        `warmte ${num(item.heat, 2)} kW · elektrisch ${num(item.electric, 2)} kW<br>` +
        `COP ${item.cop === null ? "—" : num(item.cop, 2)}`;
      tooltip.style.left = `${clamp(event.clientX - rect.left, 80, rect.width - 80)}px`;
      tooltip.style.top = `${clamp(event.clientY - rect.top - 74, 4, rect.height - 84)}px`;
      tooltip.classList.remove("hidden");
    });
    host.addEventListener("mouseleave", () => $("#hpTooltip")?.classList.add("hidden"));
  }
}

/* ------------------------------------------------------------------ */
/* Grafieken                                                          */
/* ------------------------------------------------------------------ */
function cssVar(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
function setupCanvas(canvas) {
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  if (rect.width < 10) return null;
  if (!canvas.dataset.baseHeight) canvas.dataset.baseHeight = String(Number(canvas.getAttribute("height") || 260));
  const height = Number(canvas.dataset.baseHeight);
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(rect.width * dpr);
  canvas.height = Math.floor(height * dpr);
  canvas.style.height = `${height}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, width: rect.width, height, dpr };
}
function roundedRect(ctx, x, y, w, h, r) {
  const radius = Math.min(r, w / 2, Math.abs(h) / 2);
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, radius);
}
function drawEmpty(ctx, width, height, text = "Nog geen gegevens") {
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = cssVar("--muted-2");
  ctx.font = "12px " + cssVar("--font");
  ctx.textAlign = "center";
  ctx.fillText(text, width / 2, height / 2);
}
function drawGrid(ctx, width, height, pad, yMin, yMax, steps = 4) {
  ctx.strokeStyle = cssVar("--line");
  ctx.lineWidth = 1;
  ctx.fillStyle = cssVar("--muted-2");
  ctx.font = "10px " + cssVar("--font");
  ctx.textAlign = "right";
  for (let i = 0; i <= steps; i += 1) {
    const value = yMin + ((yMax - yMin) * i) / steps;
    const y = pad.top + (height - pad.top - pad.bottom) * (1 - i / steps);
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(width - pad.right, y);
    ctx.stroke();
    ctx.fillText(num(value, Math.abs(yMax) < 20 ? 1 : 0), pad.left - 7, y + 3);
  }
}

function priceSlotsForChart() {
  const slots = state.prices?.series?.slots || [];
  const now = Date.now();
  const future = slots.filter((slot) => new Date(slot.end).getTime() > now - 15 * 60 * 1000);
  const source = (slot) => String(slot.source || "").toLowerCase();
  const lastKnown = future.reduce((last, slot, index) => (source(slot) !== "fallback" ? index : last), -1);
  if (lastKnown >= 0) return future.slice(0, lastKnown + 1);
  return future.length ? future : slots;
}

function priceChartThresholds(values) {
  const known = values.filter((value) => Number.isFinite(value));
  const min = known.length ? Math.min(...known) : 0;
  const max = known.length ? Math.max(...known) : 0;
  return { min, max, span: Math.max(0, max - min) };
}

function priceChartLevel(value, thresholds) {
  if (!Number.isFinite(value)) return "normal";
  if (value < 0) return "negative";
  const { min, max, span } = thresholds;
  const flatSpanCt = 3.0;
  if (span <= 0 || span < flatSpanCt) return "normal";
  const position = (value - min) / (max - min);
  if (position <= 0.20) return "very_cheap";
  if (position <= 0.40) return "cheap";
  if (position <= 0.60) return "normal";
  if (position <= 0.80) return "expensive";
  return "very_expensive";
}

function priceChartLevelLabel(level) {
  if (level === "negative") return "Negatief";
  if (level === "fallback") return "Terugval";
  return PRICE_LEVEL_LABELS[level] || "Normaal";
}

function priceChartColor(level) {
  if (level === "very_cheap") return cssVar("--price-very-cheap");
  if (level === "cheap") return cssVar("--price-cheap");
  if (level === "normal") return cssVar("--price-normal");
  if (level === "expensive") return cssVar("--price-expensive");
  if (level === "very_expensive") return cssVar("--price-very-expensive");
  if (level === "negative") return cssVar("--purple");
  return cssVar("--muted-2");
}

function drawPriceChart() {
  const canvas = $("#priceChart");
  const setup = setupCanvas(canvas);
  if (!setup) return;
  const { ctx, width, height } = setup;
  const allSlots = priceSlotsForChart();
  canvas.dataset.points = String(allSlots.length);
  installChartZoom(canvas, "priceChart", drawPriceChart);
  const slots = chartSlice("priceChart", allSlots);
  if (!slots.length) { drawEmpty(ctx, width, height); return; }

  const pad = { left: 42, right: 16, top: 22, bottom: 28 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const values = slots.map((slot) => Number(slot.import_eur_kwh) * 100);
  const allKnownValues = allSlots
    .filter((slot) => String(slot.source || "").toLowerCase() !== "fallback")
    .map((slot) => Number(slot.import_eur_kwh) * 100)
    .filter((value) => Number.isFinite(value));
  const thresholds = priceChartThresholds(
    allKnownValues.length ? allKnownValues : allSlots.map((slot) => Number(slot.import_eur_kwh) * 100)
  );
  const priceBounds = planPriceBounds(values);
  const min = priceBounds.min;
  const max = priceBounds.max;
  const range = max - min || 1;
  const y = (value) => pad.top + plotH * (1 - (value - min) / range);
  const barStep = plotW / slots.length;
  const barW = Math.max(2, barStep - Math.min(3, Math.max(1, barStep * 0.18)));

  drawGrid(ctx, width, height, pad, min, max, 4);

  // Prijsniveaus als zachte horizontale banden, zodat de vijf klassen ook
  // zonder de legenda direct zichtbaar zijn.
  const bands = [
    ["very_cheap", thresholds.min, thresholds.min + thresholds.span * 0.20],
    ["cheap", thresholds.min + thresholds.span * 0.20, thresholds.min + thresholds.span * 0.40],
    ["normal", thresholds.min + thresholds.span * 0.40, thresholds.min + thresholds.span * 0.60],
    ["expensive", thresholds.min + thresholds.span * 0.60, thresholds.min + thresholds.span * 0.80],
    ["very_expensive", thresholds.min + thresholds.span * 0.80, thresholds.max],
  ];
  if (thresholds.span > 0) {
    bands.forEach(([level, low, high]) => {
      const top = y(Math.min(max, high));
      const bottom = y(Math.max(min, low));
      if (bottom <= top) return;
      ctx.fillStyle = priceChartColor(level);
      ctx.globalAlpha = 0.055;
      ctx.fillRect(pad.left, top, plotW, bottom - top);
      ctx.globalAlpha = 1;
    });
  }

  const planSlots = state.plan?.slots || [];
  const planByStart = new Map(planSlots.map((slot) => [new Date(slot.start).getTime(), slot]));
  let hasPlannedCharge = false;
  let hasPlannedDischarge = false;

  // Compacte planningsstrip boven de grafiek: blauw = laden, amber = ontladen.
  const stripY = pad.top - 10;
  slots.forEach((slot, index) => {
    const planSlot = planByStart.get(new Date(slot.start).getTime());
    if (!planSlot) return;
    const charge = Number(planSlot.battery_charge_w || 0);
    const discharge = Number(planSlot.battery_discharge_w || 0);
    if (charge <= 50 && discharge <= 50) return;
    ctx.fillStyle = charge > 50 ? cssVar("--blue") : cssVar("--amber");
    ctx.globalAlpha = 0.85;
    ctx.fillRect(pad.left + index * barStep, stripY, Math.max(2, barStep - 0.5), 4);
    ctx.globalAlpha = 1;
    if (charge > 50) hasPlannedCharge = true;
    if (discharge > 50) hasPlannedDischarge = true;
  });

  const zero = y(0);
  const pointY = [];
  slots.forEach((slot, index) => {
    const value = values[index];
    const x = pad.left + index * barStep;
    const level = String(slot.source || "").toLowerCase() === "fallback"
      ? "fallback"
      : priceChartLevel(value, thresholds);
    const top = y(Math.max(value, 0));
    const bottom = y(Math.min(value, 0));
    ctx.fillStyle = priceChartColor(level);
    ctx.globalAlpha = level === "fallback" ? 0.55 : 0.95;
    roundedRect(ctx, x + Math.max(0.5, (barStep - barW) / 2), top, barW, Math.max(2, bottom - top), Math.min(2.5, barW / 2));
    ctx.fill();
    ctx.globalAlpha = 1;
    pointY.push({ x: x + barStep / 2, y: y(value) });
  });

  // Dunne trendlijn over de bar-toppen.
  if (pointY.length > 1) {
    ctx.beginPath();
    pointY.forEach((point, index) => {
      if (index === 0) ctx.moveTo(point.x, point.y);
      else ctx.lineTo(point.x, point.y);
    });
    ctx.strokeStyle = cssVar("--text");
    ctx.lineWidth = 1;
    ctx.globalAlpha = 0.28;
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  // Huidig kwartier markeren.
  const now = Date.now();
  const currentIndex = slots.findIndex((slot) => {
    const start = new Date(slot.start).getTime();
    const end = new Date(slot.end).getTime();
    return start <= now && now < end;
  });
  if (currentIndex >= 0) {
    const x = pad.left + currentIndex * barStep;
    ctx.fillStyle = cssVar("--text");
    ctx.globalAlpha = 0.055;
    ctx.fillRect(x, pad.top, Math.max(2, barStep), plotH);
    ctx.globalAlpha = 1;
    ctx.strokeStyle = cssVar("--text");
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 4]);
    ctx.beginPath();
    ctx.moveTo(x + barStep / 2, pad.top);
    ctx.lineTo(x + barStep / 2, height - pad.bottom);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = cssVar("--text");
    ctx.font = "9px " + cssVar("--font");
    ctx.textAlign = "center";
    ctx.fillText("nu", x + barStep / 2, pad.top - 5);
  }

  // x-as
  ctx.fillStyle = cssVar("--muted-2");
  ctx.font = "10px " + cssVar("--font");
  ctx.textAlign = "center";
  const labelStep = Math.max(1, Math.ceil(slots.length / 7));
  slots.forEach((slot, index) => {
    if (index % labelStep !== 0 && index !== slots.length - 1) return;
    const x = pad.left + (index + 0.5) * barStep;
    ctx.fillText(timeLabel(slot.start), x, height - 8);
  });

  const current = currentIndex >= 0 ? slots[currentIndex] : null;
  const minSlot = slots.reduce((best, slot) => Number(slot.import_eur_kwh) < Number(best.import_eur_kwh) ? slot : best, slots[0]);
  const maxSlot = slots.reduce((best, slot) => Number(slot.import_eur_kwh) > Number(best.import_eur_kwh) ? slot : best, slots[0]);
  const currentLevel = current ? priceChartLevel(Number(current.import_eur_kwh) * 100, thresholds) : null;
  const currentLabel = currentLevel ? ` · nu ${priceChartLevelLabel(currentLevel).toLowerCase()}` : "";
  const fallback = slots.some((slot) => String(slot.source || "").toLowerCase() === "fallback")
    ? " · grijs = terugvalprijs"
    : "";
  const planNote = hasPlannedCharge || hasPlannedDischarge ? " · strip: laden/ontladen" : "";
  $("#priceChartSub").textContent = `${slots.length} kwartieren · ${timeLabel(slots[0].start)}–${timeLabel(slots[slots.length - 1].end)} · laag ${num(Number(minSlot.import_eur_kwh) * 100, 1)} ct om ${timeLabel(minSlot.start)} · hoog ${num(Number(maxSlot.import_eur_kwh) * 100, 1)} ct om ${timeLabel(maxSlot.start)}${currentLabel}${fallback}${planNote}`;

  if (!canvas.dataset.priceBound) {
    canvas.dataset.priceBound = "1";
    canvas.addEventListener("mousemove", (event) => {
      const rect = canvas.getBoundingClientRect();
      const currentSlots = chartSlice("priceChart", priceSlotsForChart());
      if (!currentSlots.length) return;
      const index = clamp(Math.floor((event.clientX - rect.left - pad.left) / plotW * currentSlots.length), 0, currentSlots.length - 1);
      const slot = currentSlots[index];
      if (!slot) return;
      const tooltip = $("#priceTooltip");
      const level = String(slot.source || "").toLowerCase() === "fallback"
        ? "fallback"
        : priceChartLevel(Number(slot.import_eur_kwh) * 100, thresholds);
      const planSlot = (state.plan?.slots || []).find((item) => new Date(item.start).getTime() === new Date(slot.start).getTime());
      let planText = "";
      if (planSlot) {
        const battery = Number(planSlot.battery_charge_w || 0) - Number(planSlot.battery_discharge_w || 0);
        const label = battery > 50 ? `laden ${num(battery)} W` : battery < -50 ? `ontladen ${num(-battery)} W` : "hold";
        planText = `<br>plan: ${label} · SOC ${num(planSlot.soc_pct, 0)}%`;
      }
      const fallbackText = String(slot.source || "").toLowerCase() === "fallback" ? " · terugvalprijs" : "";
      tooltip.innerHTML = `<strong>${timeLabel(slot.start)}–${timeLabel(slot.end)}</strong><br>` +
        `<span style="color:${priceChartColor(level)}">● ${priceChartLevelLabel(level)}</span> · inkoop ${num(slot.import_eur_kwh * 100, 1)} ct<br>` +
        `verkoop ${num(slot.export_eur_kwh * 100, 1)} ct${fallbackText}${planText}`;
      tooltip.style.left = `${clamp(event.clientX - rect.left + 10, 8, rect.width - 205)}px`;
      tooltip.style.top = `${clamp(event.clientY - rect.top - 74, 4, rect.height - 90)}px`;
      tooltip.classList.remove("hidden");
    });
    canvas.addEventListener("mouseleave", () => $("#priceTooltip").classList.add("hidden"));
  }
}

const chartWindows = {};

function chartWindow(key, length) {
  if (length <= 0) return { start: 0, end: 0, length: 0 };
  const existing = chartWindows[key];
  if (!existing || existing.length !== length) {
    chartWindows[key] = { start: 0, end: length, length };
  }
  const window = chartWindows[key];
  window.start = clamp(window.start, 0, Math.max(0, length - 4));
  window.end = clamp(window.end, window.start + 4, length);
  return window;
}

function chartSlice(key, values) {
  const window = chartWindow(key, values.length);
  return values.slice(window.start, window.end);
}

function chartReset(key) {
  delete chartWindows[key];
}

function installChartZoom(canvas, key, redraw) {
  if (!canvas || canvas.dataset.chartZoomBound) return;
  canvas.dataset.chartZoomBound = "1";
  const wrap = canvas.closest(".chart-wrap");
  if (!wrap) return;
  wrap.classList.add("chart-zoomable");
  const controls = document.createElement("div");
  controls.className = "chart-zoom-controls";
  controls.innerHTML = '<button type="button" data-zoom="in" title="Inzoomen">+</button><button type="button" data-zoom="out" title="Uitzoomen">−</button><button type="button" data-zoom="reset" title="Volledige grafiek">⟲</button>';
  wrap.appendChild(controls);
  const zoom = (factor, anchor = 0.5) => {
    const length = Number(canvas.dataset.points || 0);
    if (length < 4) return;
    const window = chartWindow(key, length);
    const span = Math.max(4, Math.round((window.end - window.start) * factor));
    const center = window.start + (window.end - window.start) * anchor;
    const start = Math.round(center - span * anchor);
    window.start = clamp(start, 0, Math.max(0, length - 4));
    window.end = clamp(window.start + span, window.start + 4, length);
    redraw();
  };
  controls.querySelector('[data-zoom="in"]').addEventListener("click", (event) => { event.stopPropagation(); zoom(0.5); });
  controls.querySelector('[data-zoom="out"]').addEventListener("click", (event) => { event.stopPropagation(); zoom(2); });
  controls.querySelector('[data-zoom="reset"]').addEventListener("click", (event) => { event.stopPropagation(); chartReset(key); redraw(); });
  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const anchor = clamp((event.clientX - rect.left) / rect.width, 0, 1);
    zoom(event.deltaY < 0 ? 0.7 : 1.4, anchor);
  }, { passive: false });
  let dragging = false;
  let dragX = 0;
  canvas.addEventListener("pointerdown", (event) => {
    dragging = true;
    dragX = event.clientX;
    canvas.setPointerCapture?.(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!dragging) return;
    const length = Number(canvas.dataset.points || 0);
    const window = chartWindow(key, length);
    const span = window.end - window.start;
    const delta = Math.round((dragX - event.clientX) / Math.max(1, canvas.clientWidth) * span);
    if (!delta) return;
    dragX = event.clientX;
    window.start = clamp(window.start + delta, 0, Math.max(0, length - 4));
    window.end = clamp(window.end + delta, window.start + 4, length);
    redraw();
  });
  const endDrag = () => { dragging = false; };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  canvas.addEventListener("dblclick", () => { chartReset(key); redraw(); });
}

function bindPlanTooltip(canvas, tooltipId, slotsGetter, pad, plotW) {
  if (!canvas || canvas.dataset.planTooltipBound) return;
  canvas.dataset.planTooltipBound = "1";
  canvas.addEventListener("mousemove", (event) => {
    const tooltip = $(tooltipId);
    const slots = slotsGetter();
    if (!tooltip || !slots.length) return;
    const rect = canvas.getBoundingClientRect();
    const ratio = (event.clientX - rect.left - pad.left) / Math.max(1, plotW);
    const index = clamp(Math.floor(ratio * slots.length), 0, slots.length - 1);
    const slot = slots[index];
    if (!slot) return;
    const net = Number(slot.grid_import_w || 0) - Number(slot.grid_export_w || 0);
    const battery = Number(slot.battery_charge_w || 0) - Number(slot.battery_discharge_w || 0);
    const batteryLabel = slot.battery_mode === "self_consumption"
      ? "lokaal CT (0-export)"
      : slot.battery_mode === "hold"
        ? "hold"
        : battery > 50 ? `laden ${num(battery)} W` : battery < -50 ? `ontladen ${num(-battery)} W` : "stand-by";
    const netLabel = net >= 0 ? `afname ${num(net)} W` : `teruglevering ${num(-net)} W`;
    tooltip.innerHTML = `<strong>${timeLabel(slot.start)}–${timeLabel(slot.end)}</strong><br>` +
      `inkoop ${num(Number(slot.price_import_eur_kwh || 0) * 100, 1)} ct · verkoop ${num(Number(slot.price_export_eur_kwh || 0) * 100, 1)} ct<br>` +
      `net: ${netLabel} · batterij: ${batteryLabel}<br>` +
      `EV ${num(slot.ev_power_w)} W · warmtepomp ${num(slot.hp_power_w)} W<br>` +
      `zon ${num(slot.pv_w)} W · baseload ${num(slot.baseload_w)} W<br>` +
      `SOC ${num(slot.soc_pct, 1)}% · ${esc(reasonLabel(slot.reason))}`;
    tooltip.style.left = `${clamp(event.clientX - rect.left + 12, 8, rect.width - 290)}px`;
    tooltip.style.top = `${clamp(event.clientY - rect.top - 90, 4, rect.height - 140)}px`;
    tooltip.classList.remove("hidden");
  });
  canvas.addEventListener("mouseleave", () => $(tooltipId)?.classList.add("hidden"));
}

const CHART_HIDDEN_KEY = "hems-hidden-chart-series";

function chartHiddenMap() {
  try {
    const raw = JSON.parse(localStorage.getItem(CHART_HIDDEN_KEY) || "{}");
    return raw && typeof raw === "object" ? raw : {};
  } catch {
    return {};
  }
}

function chartSeriesHidden(chart, series) {
  return (chartHiddenMap()[chart] || []).includes(series);
}

function updateChartLegendStates() {
  $$(".chart-legend [data-series]").forEach((button) => {
    const chart = button.closest(".chart-legend")?.dataset.chart;
    const hidden = chart ? chartSeriesHidden(chart, button.dataset.series) : false;
    const label = button.textContent.trim();
    button.classList.toggle("off", hidden);
    button.setAttribute("aria-pressed", String(!hidden));
    button.title = hidden ? `${label} weer tonen` : `${label} verbergen`;
  });
}

function initChartLegends() {
  $$(".chart-legend [data-series]").forEach((button) => {
    button.addEventListener("click", () => {
      const chart = button.closest(".chart-legend")?.dataset.chart;
      if (!chart) return;
      const hidden = chartHiddenMap();
      const values = new Set(hidden[chart] || []);
      if (values.has(button.dataset.series)) values.delete(button.dataset.series);
      else values.add(button.dataset.series);
      hidden[chart] = [...values];
      try { localStorage.setItem(CHART_HIDDEN_KEY, JSON.stringify(hidden)); } catch { /* private mode */ }
      updateChartLegendStates();
      if (chart === "planChart") drawPlanChart();
    });
  });
  updateChartLegendStates();
}

function planPowerBounds(series) {
  const values = series.flat();
  const maxAbs = Math.max(0, ...values.map((value) => Math.abs(Number(value) || 0)));
  const bound = Math.max(17, Math.ceil(maxAbs));
  return { min: -bound, max: bound };
}

function planPriceBounds(prices) {
  const values = prices.map((value) => Number(value) || 0);
  return {
    min: Math.min(0, ...values),
    max: Math.max(50, Math.ceil(Math.max(0, ...values))),
  };
}

function drawPlanChart() {
  const canvas = $("#planChart");
  const setup = setupCanvas(canvas);
  if (!setup) return;
  const { ctx, width, height } = setup;
  const allSlots = state.plan?.slots || [];
  canvas.dataset.points = String(allSlots.length);
  installChartZoom(canvas, "planChart", drawPlanChart);
  const slots = chartSlice("planChart", allSlots);
  if (!slots.length) { drawEmpty(ctx, width, height); return; }
  const pad = { left: 46, right: 48, top: 16, bottom: 24 };
  const series = {
    net: slots.map((slot) => (Number(slot.grid_import_w) - Number(slot.grid_export_w)) / 1000),
    ev: slots.map((slot) => Number(slot.ev_power_w) / 1000),
    battery: slots.map((slot) => (Number(slot.battery_charge_w) - Number(slot.battery_discharge_w)) / 1000),
    pv: slots.map((slot) => Number(slot.pv_w || 0) / 1000),
    soc: slots.map((slot) => Number(slot.soc_pct || 0)),
    price: slots.map((slot) => Number(slot.price_import_eur_kwh || 0) * 100),
  };
  const powerSeries = ["net", "ev", "battery", "pv"]
    .filter((name) => !chartSeriesHidden("planChart", name))
    .map((name) => series[name]);
  const bounds = planPowerBounds(powerSeries.length ? powerSeries : [[]]);
  const min = bounds.min;
  const max = bounds.max;
  const range = max - min || 1;
  const priceBounds = planPriceBounds(series.price);
  const priceMin = priceBounds.min;
  const priceMax = priceBounds.max;
  const priceRange = priceMax - priceMin || 1;
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const y = (value) => pad.top + plotH * (1 - (value - min) / range);
  const ySoc = (value) => pad.top + plotH * (1 - value / 100);
  const yPrice = (value) => pad.top + plotH * (1 - (value - priceMin) / priceRange);
  drawGrid(ctx, width, height, pad, min, max, 4);
  ctx.strokeStyle = cssVar("--line-strong");
  ctx.beginPath(); ctx.moveTo(pad.left, y(0)); ctx.lineTo(width - pad.right, y(0)); ctx.stroke();

  const drawLine = (values, color, widthPx = 1.8, scale = y) => {
    ctx.beginPath();
    values.forEach((value, index) => {
      const x = pad.left + (plotW * index) / (values.length - 1 || 1);
      const yy = scale(value);
      if (index === 0) ctx.moveTo(x, yy); else ctx.lineTo(x, yy);
    });
    ctx.strokeStyle = color; ctx.lineWidth = widthPx; ctx.globalAlpha = 0.92; ctx.stroke(); ctx.globalAlpha = 1;
  };
  if (!chartSeriesHidden("planChart", "soc")) drawLine(series.soc, cssVar("--purple"), 1.4, ySoc);
  if (!chartSeriesHidden("planChart", "pv")) drawLine(series.pv, cssVar("--solar"), 1.8);
  if (!chartSeriesHidden("planChart", "battery")) drawLine(series.battery, cssVar("--amber"), 2);
  if (!chartSeriesHidden("planChart", "ev")) drawLine(series.ev, cssVar("--accent"), 2);
  if (!chartSeriesHidden("planChart", "net")) drawLine(series.net, cssVar("--blue"), 2.2);
  if (!chartSeriesHidden("planChart", "price")) {
    ctx.save();
    ctx.setLineDash([4, 3]); ctx.strokeStyle = cssVar("--muted-2"); ctx.lineWidth = 1.2; ctx.globalAlpha = 0.8;
    ctx.beginPath();
    series.price.forEach((value, index) => {
      const x = pad.left + (plotW * index) / (series.price.length - 1 || 1);
      if (index === 0) ctx.moveTo(x, yPrice(value)); else ctx.lineTo(x, yPrice(value));
    });
    ctx.stroke(); ctx.restore();
    ctx.fillStyle = cssVar("--muted-2"); ctx.font = "9px " + cssVar("--font"); ctx.textAlign = "right";
    ctx.fillText(`${Math.round(priceMax)} ct`, width - 4, pad.top + 4);
    ctx.fillText(`${Math.round(priceMin)} ct`, width - 4, pad.top + plotH);
  }
  if (!chartSeriesHidden("planChart", "soc")) {
    ctx.textAlign = "left"; ctx.fillStyle = cssVar("--purple");
    ctx.fillText(`SoC ${Math.round(series.soc[0])}%`, pad.left + 3, Math.max(pad.top + 9, ySoc(series.soc[0]) - 4));
    ctx.fillText(`SoC ${Math.round(series.soc[series.soc.length - 1])}%`, pad.left + 3, Math.min(pad.top + plotH - 4, ySoc(series.soc[series.soc.length - 1]) + 12));
  }

  ctx.fillStyle = cssVar("--muted-2"); ctx.font = "10px " + cssVar("--font"); ctx.textAlign = "center";
  const step = Math.ceil(slots.length / 8);
  slots.forEach((slot, index) => {
    if (index % step) return;
    ctx.fillText(timeLabel(slot.start), pad.left + (plotW * index) / (slots.length - 1 || 1), height - 8);
  });
  ctx.textAlign = "left";
  ctx.fillText("kW", 8, pad.top + 6);
  bindPlanTooltip(canvas, "#planTooltip", () => chartSlice("planChart", state.plan?.slots || []), pad, plotW);
}

function drawCostOverview() {
  const canvas = $("#costOverviewChart");
  const setup = setupCanvas(canvas);
  if (!setup || !state.costs?.series) return;
  const { ctx, width, height } = setup;
  const allSeries = state.costs.series;
  if (!allSeries.length) { drawEmpty(ctx, width, height); return; }
  canvas.dataset.points = String(allSeries.length);
  installChartZoom(canvas, "costOverviewChart", drawCostOverview);
  const series = chartSlice("costOverviewChart", allSeries);
  const metric = state.costMetric || "total_eur";
  const values = series.map((item) => Number(item[metric] || 0));
  const previous = (state.costs.previous_series || []).map((item) => Number(item[metric] || 0));
  const all = [...values, ...previous, 0];
  const min = Math.min(...all), max = Math.max(...all), range = max - min || 1;
  const pad = { left: 48, right: 14, top: 18, bottom: 28 };
  const plotW = width - pad.left - pad.right, plotH = height - pad.top - pad.bottom;
  const y = (value) => pad.top + plotH * (1 - (value - min) / range);
  drawGrid(ctx, width, height, pad, min, max, 4);
  const barW = Math.max(3, plotW / series.length - 3);
  series.forEach((item, index) => {
    const value = values[index];
    const x = pad.left + (plotW * index) / series.length + 1.5;
    const top = y(Math.max(value, 0));
    const bottom = y(Math.min(value, 0));
    ctx.fillStyle = value < 0 ? cssVar("--accent") : cssVar("--blue");
    ctx.globalAlpha = 0.82;
    roundedRect(ctx, x, top, barW, Math.max(2, bottom - top), 3); ctx.fill();
    ctx.globalAlpha = 1;
  });
  if (previous.length) {
    ctx.beginPath();
    previous.forEach((value, index) => {
      const x = pad.left + (plotW * (index + 0.5)) / previous.length;
      const yy = y(value);
      if (index === 0) ctx.moveTo(x, yy); else ctx.lineTo(x, yy);
    });
    ctx.strokeStyle = cssVar("--muted-2"); ctx.lineWidth = 1.4; ctx.setLineDash([4, 3]);
    ctx.globalAlpha = 0.9; ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1;
  }
  ctx.fillStyle = cssVar("--muted-2"); ctx.font = "10px " + cssVar("--font"); ctx.textAlign = "center";
  const step = Math.max(1, Math.ceil(series.length / 9));
  series.forEach((item, index) => {
    if (index % step) return;
    ctx.fillText(item.label, pad.left + (plotW * (index + 0.5)) / series.length, height - 8);
  });
  ctx.textAlign = "left"; ctx.fillText("€", 8, pad.top + 6);
  if (!canvas.dataset.costBound) {
    canvas.dataset.costBound = "1";
    canvas.addEventListener("mousemove", (event) => {
      const current = state.costs;
      if (!current?.series?.length) return;
      const rect = canvas.getBoundingClientRect();
      const index = clamp(Math.floor(((event.clientX - rect.left - pad.left) / plotW) * current.series.length), 0, current.series.length - 1);
      const item = current.series[index];
      const tooltip = $("#costChartTooltip");
      if (!item || !tooltip) return;
      tooltip.innerHTML = `<strong>${esc(item.label)}</strong><br>netto ${euro(item.total_eur)} · energie ${euro(item.net_eur)}<br>import ${num(item.import_kwh, 1)} kWh · export ${num(item.export_kwh, 1)} kWh`;
      tooltip.style.left = `${clamp(event.clientX - rect.left + 12, 8, rect.width - 220)}px`;
      tooltip.style.top = `${clamp(event.clientY - rect.top - 56, 4, rect.height - 70)}px`;
      tooltip.classList.remove("hidden");
    });
    canvas.addEventListener("mouseleave", () => $("#costChartTooltip")?.classList.add("hidden"));
    canvas.addEventListener("click", (event) => {
      const current = state.costs;
      if (!current?.series?.length) return;
      const rect = canvas.getBoundingClientRect();
      const index = clamp(Math.floor(((event.clientX - rect.left - pad.left) / plotW) * current.series.length), 0, current.series.length - 1);
      costDrill(index);
    });
  }
}

function redrawCharts() {
  drawPriceChart(); drawPlanChart();
  drawCostOverview();
  drawCostEnergyChart();
  if (state.heatpump) drawHeatPumpChart();
}

/* ------------------------------------------------------------------ */
/* Planning                                                           */
/* ------------------------------------------------------------------ */
function reasonLabel(reason) {
  return { price: "prijs", self_consumption: "eigen zon", peak: "piek", comfort: "comfort", reserve: "reserve", idle: "rust", curtail: "curtail", grid_charge: "netladen", actual: "werkelijk" }[reason] || reason || "—";
}
function dismissedPlanWarnings() {
  try { return JSON.parse(localStorage.getItem("hems-dismissed-plan-warnings") || "[]"); }
  catch { return []; }
}

function renderPlanWarnings() {
  const box = $("#planWarnings");
  const items = $("#planWarningsItems");
  if (!box || !items) return;
  const warnings = state.plan?.warnings || [];
  if (!warnings.length) localStorage.removeItem("hems-dismissed-plan-warnings");
  const dismissed = new Set(dismissedPlanWarnings());
  const visible = warnings.filter((warning) => !dismissed.has(warning));
  items.innerHTML = visible.map((warning) => `<div class="warning-item">${esc(warning)}</div>`).join("");
  box.classList.toggle("hidden", !visible.length);
  const empty = $("#planWarningEmpty");
  if (empty) empty.classList.toggle("hidden", visible.length > 0);
}

function acknowledgePlanWarnings() {
  const warnings = state.plan?.warnings || [];
  const dismissed = new Set(dismissedPlanWarnings());
  warnings.forEach((warning) => dismissed.add(warning));
  localStorage.setItem("hems-dismissed-plan-warnings", JSON.stringify([...dismissed]));
  renderPlanWarnings();
}

function renderBatteryManual() {
  const mode = state.status?.battery_manual || "auto";
  $$("#batteryManualModes [data-battery-manual]").forEach((button) => {
    button.classList.toggle("active", button.dataset.batteryManual === mode);
  });
  const label = { auto: "planner leidend", charge: "laden op max. vermogen", discharge: "ontladen op max. vermogen" }[mode] || mode;
  const status = $("#batteryManualStatus");
  if (status) {
    status.textContent = mode === "auto" ? label : `${label} · actief`;
    status.className = mode === "auto" ? "muted" : "warn";
  }
}

function renderModelHealth() {
  const health = state.modelHealth;
  const model = health?.model;
  const evaluation = health?.evaluation;
  const status = model?.status || "geen model";
  const statusLabel = { ready: "gereed", preliminary: "voorlopig", insufficient: "onvoldoende data", "geen model": "geen model" }[status] || status;
  $("#modelHealthStatus").textContent = statusLabel;
  $("#modelHealthConfidence").textContent = model ? `${num(Number(model.confidence || 0) * 100, 0)}%` : "—";
  $("#modelHealthMae").textContent = model?.mae_w !== null && model?.mae_w !== undefined ? `${num(model.mae_w, 0)} W` : "—";
  $("#planEvaluationCoverage").textContent = evaluation ? `${num(evaluation.coverage_pct, 0)}%` : "—";
  const delta = Number(evaluation?.cost_delta_eur || 0);
  const deltaEl = $("#planEvaluationDelta");
  if (evaluation) {
    deltaEl.textContent = `${delta > 0 ? "+" : ""}${euro(delta)}`;
    deltaEl.className = delta > 0 ? "neg" : delta < 0 ? "pos" : "";
  } else {
    deltaEl.textContent = "—";
    deltaEl.className = "";
  }
  const notes = [];
  if (model) {
    notes.push(`${num(model.sample_days, 0)} dagen · ${num(Number(model.coverage || 0) * 100, 0)}% bins · ${num(model.sample_intervals, 0)} kwartieren.`);
    if (model.notes?.length) notes.push(...model.notes.slice(0, 2));
  } else {
    notes.push("Nog geen per-woning model; de planner gebruikt het vaste of 14-daagse profiel.");
  }
  if (evaluation) {
    notes.push(`${num(evaluation.evaluated_slots, 0)}/${num(evaluation.total_slots, 0)} kwartieren geëvalueerd · import-MAE ${num(evaluation.import_mae_kwh, 3)} kWh.`);
  } else {
    notes.push("Nog geen afgesloten plan om te evalueren.");
  }
  $("#modelHealthNotes").textContent = notes.join(" ");
  const rollback = $("#modelRollbackBtn");
  if (rollback) rollback.disabled = !(state.role === "admin" && health?.previous_available);
}

function renderControlPlane() {
  const data = state.controlPlane;
  if (!data) return;
  const authorities = Object.entries(data.authorities || {}).filter(([, item]) => item.active);
  const history = (data.history || []).slice().reverse().slice(0, 10);
  $("#controlPlaneAuthorities").textContent = String(authorities.length);
  $("#controlPlaneObserved").textContent = String(data.observed || 0);
  $("#controlPlaneIncidents").textContent = String((data.incidents || []).length);
  $("#controlPlaneFeature").textContent = data.feature_enabled ? "aan" : "uit";
  const labels = { proposed: "voorgesteld", validated: "gevalideerd", dispatched: "verstuurd", acknowledged: "bevestigd", observed: "geobserveerd", failed: "mislukt", blocked: "geblokkeerd", superseded: "vervangen", expired: "verlopen" };
  const body = $("#controlPlaneTable tbody");
  if (!history.length) {
    body.innerHTML = '<tr><td colspan="6" class="empty">Nog geen commando\'s.</td></tr>';
  } else {
    body.innerHTML = history.map((item) => `<tr><td>${timeLabel(item.created_at)}</td><td>${escapeHtml(item.asset_id)}</td><td>${escapeHtml(item.action)}</td><td>${escapeHtml(item.source)}</td><td>${escapeHtml(labels[item.state] || item.state)}</td><td>${escapeHtml(item.message || "")}</td></tr>`).join("");
  }
  const notes = [];
  if (authorities.length) {
    notes.push(...authorities.map(([asset, item]) => `${asset}: ${item.source} tot ${timeLabel(item.expires_at)}`));
  } else {
    notes.push("Geen actieve autoriteit.");
  }
  const incidents = data.incidents || [];
  if (incidents.length) notes.push(`Laatste incident: ${incidents[incidents.length - 1].asset_id} — ${incidents[incidents.length - 1].state}.`);
  $("#controlPlaneNotes").textContent = notes.join(" ");
}

async function loadSystem() {
  try {
    const client = window.HEMSApiV1;
    const [diagnostics, plane, audit] = await Promise.all([
      client.diagnostics(),
      client.controlPlane(),
      client.audit(10).catch(() => ({ events: [] })),
    ]);
    state.systemDiagnostics = diagnostics;
    state.systemControlPlane = plane;
    state.systemAudit = audit;
    renderSystem();
  } catch (error) {
    console.warn("Systeemstatus:", error);
    toast(`Systeemstatus: ${error.message}`, "err", 5000);
  }
}

function renderSystem() {
  const data = state.systemDiagnostics;
  if (!data) return;
  const warnings = data.warnings || [];
  $("#systemHealth").textContent = warnings.length ? "aandacht" : "ok";
  $("#systemHealth").className = warnings.length ? "neg" : "pos";
  $("#systemUptime").textContent = data.uptime_s === undefined ? "—" : `${num(data.uptime_s, 0)} s`;
  $("#systemMode").textContent = data.mode || "—";
  const adapters = Object.entries(data.adapters || {});
  $("#systemAdapterCount").textContent = `${adapters.filter(([, value]) => value === "online").length}/${adapters.length} online`;
  $("#systemAdapterTable tbody").innerHTML = adapters.length
    ? adapters.map(([name, status]) => `<tr><td>${esc(name)}</td><td class="${status === "online" ? "pos" : "neg"}">${esc(status)}</td></tr>`).join("")
    : '<tr><td colspan="2" class="empty">Geen adapters.</td></tr>';
  $("#systemWarnings").textContent = warnings.length ? warnings.join(" · ") : "Geen waarschuwingen.";
  const meter = data.data_health?.meter || {};
  $("#systemMeterQuality").textContent = meter.available ? meter.quality : "—";
  $("#systemMeterReceivedAge").textContent = meter.received_age_s === undefined ? "—" : `${num(meter.received_age_s, 1)} s`;
  $("#systemMeterSourceAge").textContent = meter.source_age_s === undefined ? "—" : `${num(meter.source_age_s, 1)} s`;
  $("#systemMeterSequence").textContent = meter.sequence === undefined ? "—" : String(meter.sequence);

  const plane = state.systemControlPlane || {};
  const authorities = Object.entries(plane.authorities || {}).filter(([, item]) => item.active);
  $("#systemControlTable tbody").innerHTML = authorities.length
    ? authorities.map(([asset, item]) => `<tr><td>${esc(asset)}</td><td>${esc(item.source)}</td><td>${num(item.priority, 0)}</td><td>${timeLabel(item.expires_at)}</td></tr>`).join("")
    : '<tr><td colspan="4" class="empty">Geen actieve eigenaren.</td></tr>';
  const incidents = plane.incidents || [];
  $("#systemControlNotes").textContent = incidents.length
    ? `Laatste incident: ${incidents[incidents.length - 1].asset_id} — ${incidents[incidents.length - 1].state}.`
    : "Geen open incidenten.";
  const events = state.systemAudit?.events || [];
  $("#systemAuditTable tbody").innerHTML = events.length
    ? events.map((event) => {
        let detail = {};
        try { detail = JSON.parse(event.detail_json || "{}"); } catch (_) { detail = {}; }
        return `<tr><td>${timeLabel(event.ts)}</td><td>${esc(event.action || "")}</td><td>${esc(detail.asset_id || "—")}</td><td>${esc(detail.state || "—")}</td><td>${esc(detail.message || "")}</td></tr>`;
      }).join("")
    : '<tr><td colspan="5" class="empty">Nog geen auditgebeurtenissen.</td></tr>';
}

async function downloadServerFile(path, filename) {
  const response = await fetch(`${API}/${path}`, { credentials: "same-origin" });
  if (response.status === 401) { showLogin(); throw new Error("Authenticatie vereist"); }
  if (!response.ok) {
    let detail = response.statusText;
    try { const payload = await response.json(); detail = payload.detail || detail; } catch (_) { /* leeg */ }
    throw new Error(detail || `HTTP ${response.status}`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function restoreFullBackup(file) {
  if (!confirm("Deze back-up vervangt na herstart de configuratie en database. Doorgaan?")) return;
  const response = await fetch(`${API}/system/restore`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/zip" },
    body: await file.arrayBuffer(),
  });
  if (response.status === 401) { showLogin(); throw new Error("Authenticatie vereist"); }
  let payload = {};
  try { payload = await response.json(); } catch (_) { payload = {}; }
  if (!response.ok) throw new Error(payload.detail || `HTTP ${response.status}`);
  toast("Back-up gestaged. Herstart de add-on om hem toe te passen.", "ok", 12000);
}

async function comparePresets() {
  const button = $("#comparePresetsBtn");
  const container = $("#presetComparison");
  if (!button || !container) return;
  button.disabled = true;
  container.innerHTML = `<p class="muted">Alle presets doorrekenen op dezelfde historie…</p>`;
  try {
    const data = await api("plan/presets?days=1");
    const results = data.results || [];
    if (!results.length) {
      container.innerHTML = `<p class="muted">Geen afgesloten kwartieren om te vergelijken.</p>`;
      return;
    }
    state.presetResults = results;
    renderOverviewPresets();
    renderPlanPresets();
  } catch (error) {
    container.innerHTML = `<p class="muted">${esc(error.message)}</p>`;
  } finally {
    button.disabled = false;
  }
}

function renderPlanSummary() {
  const plan = state.plan;
  const strategy = state.status?.strategy || state.config?.optimizer?.strategy || "cost_minimization";
  setSelectValueIfIdle($("#planStrategySelect"), strategy);
  renderPlanDay();
  renderPlanWarnings();
  renderBatteryManual();
}

function renderPlanTable() {
  const body = $("#planTable tbody");
  const slots = state.dayTimeline;
  if (!slots.length) { body.innerHTML = `<tr><td colspan="11" class="empty">Nog geen dagplan beschikbaar.</td></tr>`; return; }
  const now = Date.now();
  body.innerHTML = slots.map((slot) => {
    const net = Number(slot.grid_import_w) - Number(slot.grid_export_w);
    const battery = Number(slot.battery_charge_w) - Number(slot.battery_discharge_w);
    const current = new Date(slot.start).getTime() <= now && now < new Date(slot.end).getTime();
    return `<tr class="${current ? "current-plan-row" : ""}">
      <td>${timeLabel(slot.start)} ${current ? '<span class="badge now-badge">nu</span>' : ""} ${slot.actual ? '<span class="badge">werkelijk</span>' : ""}</td>
      <td>${num(slot.price_import_eur_kwh * 100, 1)} ct</td>
      <td>${num(slot.price_export_eur_kwh * 100, 1)} ct</td>
      <td>${num(slot.pv_w)} W</td>
      <td>${num(slot.baseload_w)} W</td>
      <td>${num(slot.ev_power_w)} W</td>
      <td>${num(slot.hp_power_w)} W</td>
      <td class="${battery >= 0 ? "pos" : "neg"}">${batteryPlanLabel(slot)}</td>
      <td class="${net <= 0 ? "pos" : ""}">${net > 0 ? "+" : ""}${num(net)} W</td>
      <td>${slot.soc_pct === null || slot.soc_pct === undefined ? "—" : `${num(slot.soc_pct, 0)}%`}</td>
      <td><span class="badge">${esc(reasonLabel(slot.reason))}</span>${slot.battery_reason ? ` <small class="muted">${esc(slot.battery_reason)}</small>` : ""}</td>
    </tr>`;
  }).join("");
  centerPlanTableOnCurrent();
}

function centerPlanTableOnCurrent() {
  if (state.planTableCentered) return;
  const wrap = document.querySelector("#planTable")?.closest(".table-wrap");
  const row = wrap?.querySelector("tr.current-plan-row");
  if (!wrap || !row || wrap.clientHeight === 0) return;
  requestAnimationFrame(() => {
    const rowRect = row.getBoundingClientRect();
    const wrapRect = wrap.getBoundingClientRect();
    const target = wrap.scrollTop + rowRect.top - wrapRect.top - (wrap.clientHeight - rowRect.height) / 2;
    wrap.scrollTop = Math.max(0, target);
    state.planTableCentered = true;
  });
}

let strategyBusy = false;
async function changeStrategy(strategy) {
  if (strategyBusy) return;
  strategyBusy = true;
  try {
    await api("strategy", { method: "PUT", body: { strategy } });
    state.status.strategy = strategy;
    if (state.config) state.config.optimizer.strategy = strategy;
    updateStrategyUI();
    updateBatteryTargetVisibility();
    if (strategy === "off") {
      // De planner levert geen plan meer; een oud plan mag niet blijven staan.
      state.plan = null;
      toast("Planner staat uit. De veiligheidslus blijft actief.", "ok");
      await refreshAll();
      return;
    }
    toast("Strategie gewijzigd. Nieuwe planning wordt berekend…", "ok");
    // De strategiewijziging alleen opslaan is niet genoeg: het bestaande
    // plan blijft anders van de oude strategie. Forceer daarom een nieuwe
    // optimalisatie voordat we het plan opnieuw laden.
    await api("plan/run", { method: "POST" });
    await refreshAll();
  } catch (error) { toast(error.message, "err"); }
  finally { strategyBusy = false; }
}
function updateStrategyUI() {
  const strategy = state.config?.optimizer?.strategy || state.status?.strategy || "cost_minimization";
  setSelectValueIfIdle($("#planStrategySelect"), strategy);
}
function initPlanning() {
  $("#planStrategySelect")?.addEventListener("change", (event) => changeStrategy(event.target.value));
  const run = async () => {
    const button = $("#runPlanBtn");
    button.disabled = true;
    try { await api("plan/run", { method: "POST" }); toast("Nieuwe planning berekend.", "ok"); await loadPlan(); }
    catch (error) { toast(error.message, "err"); }
    finally { button.disabled = false; }
  };
  $("#runPlanBtn").addEventListener("click", run);
  $("#comparePresetsBtn")?.addEventListener("click", comparePresets);
  $("#planBarsLegend")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-plan-series]");
    if (!button) return;
    const hidden = planHiddenSeries();
    const key = button.dataset.planSeries;
    if (hidden.has(key)) hidden.delete(key); else hidden.add(key);
    localStorage.setItem("hems-plan-hidden-series", JSON.stringify([...hidden]));
    renderPlanBars();
  });
  let planDrag = null;
  const planBarEl = $("#planBars");
  if (planBarEl) {
    planBarEl.addEventListener("mousemove", (event) => { if (!planDrag) showPlanBarTooltip(event); });
    planBarEl.addEventListener("mouseleave", hidePlanBarTooltip);
    planBarEl.addEventListener("wheel", (event) => {
      const range = planChartRange();
      const bounds = planChartBounds();
      if (!range || !bounds) return;
      event.preventDefault();
      const rect = planBarEl.getBoundingClientRect();
      const fraction = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
      const span = range.end - range.start;
      const next = Math.min(bounds.end - bounds.start, Math.max(3_600_000, span * (event.deltaY < 0 ? 0.8 : 1.25)));
      const anchor = range.start + fraction * span;
      setPlanChartRange(anchor - fraction * next, anchor + (1 - fraction) * next);
    }, { passive: false });
    planBarEl.addEventListener("pointerdown", (event) => {
      const range = planChartRange();
      if (!range || event.button !== 0) return;
      planDrag = { x: event.clientX, start: range.start, end: range.end };
      planBarEl.setPointerCapture?.(event.pointerId);
      planBarEl.classList.add("dragging");
      hidePlanBarTooltip();
    });
    planBarEl.addEventListener("pointermove", (event) => {
      if (!planDrag) return;
      const rect = planBarEl.getBoundingClientRect();
      const span = planDrag.end - planDrag.start;
      const shift = ((event.clientX - planDrag.x) / rect.width) * span;
      setPlanChartRange(planDrag.start - shift, planDrag.end - shift);
    });
    const stopDrag = () => { planDrag = null; planBarEl.classList.remove("dragging"); };
    planBarEl.addEventListener("pointerup", stopDrag);
    planBarEl.addEventListener("pointercancel", stopDrag);
  }
  $("#planZoomIn")?.addEventListener("click", () => {
    const range = planChartRange();
    if (!range) return;
    const span = range.end - range.start;
    const next = Math.max(3_600_000, span * 0.65);
    const center = (range.start + range.end) / 2;
    setPlanChartRange(center - next / 2, center + next / 2);
  });
  $("#planZoomOut")?.addEventListener("click", () => {
    const range = planChartRange();
    if (!range) return;
    const span = range.end - range.start;
    const next = span * 1.5;
    const center = (range.start + range.end) / 2;
    setPlanChartRange(center - next / 2, center + next / 2);
  });
  $("#planZoomReset")?.addEventListener("click", resetPlanChart);
  $("#overviewPresetBtn")?.addEventListener("click", comparePresets);
  $("#controlPlaneRefreshBtn")?.addEventListener("click", loadControlPlane);
  $("#modelRollbackBtn").addEventListener("click", async () => {
    if (!confirm("Vorige modelversie terugzetten? De planner gebruikt daarna het vorige baseload-/PV-model.")) return;
    try {
      await api("model/rollback", { method: "POST" });
      toast("Vorige modelversie teruggezet.", "ok");
      await loadModelHealth();
      await loadPlan();
    } catch (error) {
      toast(error.message, "err");
    }
  });
  $$("#batteryManualModes [data-battery-manual]").forEach((button) => {
    button.addEventListener("click", async () => {
      const mode = button.dataset.batteryManual;
      if (mode !== "auto" && !confirm(mode === "charge" ? "Accu geforceerd laden op maximaal vermogen? De planner wordt tijdelijk genegeerd." : "Accu geforceerd ontladen op maximaal vermogen? De planner wordt tijdelijk genegeerd.")) return;
      try {
        await api("battery/manual", { method: "POST", body: { mode } });
        toast(mode === "auto" ? "Handmatige batterijmodus uit." : `Handmatige modus: ${mode === "charge" ? "laden" : "ontladen"}.`, "ok");
        await loadStatus();
        await loadPlan();
      } catch (error) { toast(error.message, "err"); }
    });
  });
}

/* ------------------------------------------------------------------ */
/* Kosten                                                             */
/* ------------------------------------------------------------------ */
function costRange() {
  const base = state.costAnchor || new Date();
  const year = base.getFullYear(), month = base.getMonth(), day = base.getDate();
  let start, end;
  if (state.costMode === "day") {
    start = new Date(year, month, day);
    end = new Date(year, month, day + 1);
  } else if (state.costMode === "week") {
    const weekday = (base.getDay() + 6) % 7;
    start = new Date(year, month, day - weekday);
    end = new Date(year, month, day - weekday + 7);
  } else if (state.costMode === "year") {
    start = new Date(year, 0, 1);
    end = new Date(year + 1, 0, 1);
  } else {
    start = new Date(year, month, 1);
    end = new Date(year, month + 1, 1);
  }
  return { start, end };
}

function costGroup() {
  return state.costMode === "day" ? "hour" : state.costMode === "year" ? "month" : "day";
}

function costPeriodLabel() {
  const { start, end } = costRange();
  if (state.costMode === "day") return dayFmt.format(start);
  if (state.costMode === "week") return `Week van ${shortDayFmt.format(start)} – ${shortDayFmt.format(new Date(end.getTime() - 86400000))}`;
  if (state.costMode === "year") return String(start.getFullYear());
  return new Intl.DateTimeFormat("nl-NL", { month: "long", year: "numeric" }).format(start);
}

function updateCostControls() {
  $("#costPeriodLabel").textContent = costPeriodLabel();
  $("#costDate").value = `${state.costAnchor.getFullYear()}-${String(state.costAnchor.getMonth() + 1).padStart(2, "0")}-${String(state.costAnchor.getDate()).padStart(2, "0")}`;
  $$("#costModes [data-cost-mode]").forEach((button) => button.classList.toggle("active", button.dataset.costMode === state.costMode));
  $$("#costMetrics [data-cost-metric]").forEach((button) => button.classList.toggle("active", button.dataset.costMetric === (state.costMetric || "total_eur")));
}

async function loadCosts() {
  const { start, end } = costRange();
  updateCostControls();
  const compare = Boolean($("#costCompare")?.checked);
  try {
    state.costs = await api(`ledger/overview?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}&group=${costGroup()}&compare=${compare}`);
    renderCosts();
    await Promise.all([loadCostEnergySeries(start, end), loadCostBookings(start, end), loadCostEvIncome(start, end)]);
  } catch (error) {
    toast(error.message, "err");
  }
}

async function loadCostEnergySeries(start, end) {
  try {
    state.costEnergy = await api(`ledger/energy?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`);
  } catch (error) {
    console.warn("Energieverloop laden mislukt", error);
    state.costEnergy = null;
  }
  drawCostEnergyChart();
}

function costEnergyTickLabel(value, bucketS) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "";
  if (bucketS >= 86400) return new Intl.DateTimeFormat("nl-NL", { day: "2-digit", month: "short" }).format(date);
  if (bucketS >= 21600) return new Intl.DateTimeFormat("nl-NL", { day: "2-digit", month: "short", hour: "2-digit" }).format(date);
  if (bucketS >= 3600) return `${new Intl.DateTimeFormat("nl-NL", { hour: "2-digit" }).format(date)}u`;
  return timeLabel(value);
}

function costEnergyBucketLabel(bucketS) {
  if (bucketS >= 86400) return "per dag";
  if (bucketS >= 21600) return "per 6 uur";
  if (bucketS >= 3600) return "per uur";
  return "per kwartier";
}

function renderCostEnergyChart() {
  const host = $("#costEnergyBars");
  if (!host) return;
  const all = state.costEnergy?.series || [];
  const bucketS = Number(state.costEnergy?.bucket_s || 900);
  if (!all.length) {
    host.innerHTML = "";
    $("#costEnergyPowerAxis").innerHTML = "";
    $("#costEnergyPriceAxis").innerHTML = "";
    $("#costEnergyLines").innerHTML = "";
    $("#costEnergyBarsAxis").innerHTML = "";
    $("#costEnergySub").textContent = "Nog geen energie-intervallen in deze periode.";
    return;
  }
  const kwh = (value) => Number(value || 0) * bucketS / 3600 / 1000;
  const data = all.map((item) => {
    const gridImport = kwh(item.grid_import_w);
    const gridExport = kwh(item.grid_export_w);
    const solar = kwh(item.solar_w);
    const batteryCharge = kwh(item.battery_charge_w);
    const batteryDischarge = kwh(item.battery_discharge_w);
    const ev = kwh(item.ev_w);
    const hp = kwh(item.heat_pump_w);
    const house = Math.max(0, gridImport + solar + batteryDischarge - gridExport - ev - hp - batteryCharge);
    return {
      start: item.start,
      end: new Date(new Date(item.start).getTime() + bucketS * 1000).toISOString(),
      gridImport, gridExport, solar, batteryCharge, batteryDischarge, ev, hp, house,
      price: Number(item.price_import_eur_kwh || 0),
      soc: item.soc_pct === null || item.soc_pct === undefined ? null : Number(item.soc_pct),
    };
  });
  state.costEnergyChartData = data;
  const hidden = state.costEnergyHidden || new Set();
  const destinations = data.map((item) => item.house + item.ev + item.hp + item.batteryCharge + item.gridExport);
  const sources = data.map((item) => item.gridImport + item.solar + item.batteryDischarge);
  const maxSide = Math.max(0.01, ...sources, ...destinations) * 1.04;
  host.style.setProperty("--baseline", "50%");
  host.style.gap = data.length > 48 ? "1px" : "4px";
  const seg = (key, value, cls, label) => {
    if (hidden.has(key) || value <= 0.001) return "";
    return `<span class="seg ${cls}" style="height:${Math.min(100, (value / maxSide) * 100)}%" title="${esc(label)}"></span>`;
  };
  host.innerHTML = data.map((item) => {
    const label = `${costEnergyTickLabel(item.start, bucketS)}`;
    const positive = [
      seg("house", item.house, "house", `${label} · huis ${num(item.house, 1)} kWh`),
      seg("ev", item.ev, "ev", `${label} · EV ${num(item.ev, 1)} kWh`),
      seg("hp", item.hp, "hp", `${label} · warmtepomp ${num(item.hp, 1)} kWh`),
      seg("battery_charge", item.batteryCharge, "battery-charge", `${label} · accu laadt ${num(item.batteryCharge, 1)} kWh`),
      seg("export", item.gridExport, "export", `${label} · teruglevering ${num(item.gridExport, 1)} kWh`),
    ].join("");
    const negative = [
      seg("grid_import", item.gridImport, "grid", `${label} · net import ${num(item.gridImport, 1)} kWh`),
      seg("solar", item.solar, "solar", `${label} · zon ${num(item.solar, 1)} kWh`),
      seg("battery_discharge", item.batteryDischarge, "battery-discharge", `${label} · accu ontlaadt ${num(item.batteryDischarge, 1)} kWh`),
    ].join("");
    return `<div class="plan-group"><div class="plan-neg">${negative}</div><div class="plan-pos">${positive}</div></div>`;
  }).join("");
  const bg = $("#costEnergyPriceBg");
  if (bg) bg.style.background = `linear-gradient(180deg, ${cssVar("--price-very-expensive")} 0%, ${cssVar("--price-expensive")} 25%, ${cssVar("--price-normal")} 50%, ${cssVar("--price-cheap")} 75%, ${cssVar("--price-very-cheap")} 100%)`;
  const svg = $("#costEnergyLines");
  const parts = [];
  const x = (index) => ((index + 0.5) / data.length) * 100;
  const prices = data.map((item) => item.price).filter((value) => value > 0);
  if (!hidden.has("price") && prices.length > 1) {
    const min = Math.min(...prices), max = Math.max(...prices), span = Math.max(1e-6, max - min);
    const points = data.map((item, index) => item.price > 0 ? `${x(index).toFixed(2)},${(95 - ((item.price - min) / span) * 90).toFixed(2)}` : null).filter(Boolean).join(" ");
    parts.push(`<polyline class="plan-line price" points="${points}"></polyline>`);
    const axis = $("#costEnergyPriceAxis");
    if (axis) axis.innerHTML = `<span>${num(max * 100, 0)} ct</span><span>${num(min * 100, 0)} ct</span>`;
  } else {
    const axis = $("#costEnergyPriceAxis"); if (axis) axis.innerHTML = "";
  }
  const socs = data.map((item) => item.soc).filter((value) => value !== null);
  if (!hidden.has("soc") && socs.length > 1) {
    const points = data.map((item, index) => item.soc === null ? null : `${x(index).toFixed(2)},${(100 - item.soc).toFixed(2)}`).filter(Boolean).join(" ");
    parts.push(`<polyline class="plan-line soc" points="${points}"></polyline>`);
  }
  if (svg) svg.innerHTML = parts.join("");
  const powerAxis = $("#costEnergyPowerAxis");
  if (powerAxis) powerAxis.innerHTML = `<span>+${num(maxSide, 1)} kWh</span><span>0</span><span>−${num(maxSide, 1)} kWh</span>`;
  const axis = $("#costEnergyBarsAxis");
  if (axis) {
    const every = Math.max(1, Math.ceil(data.length / 8));
    axis.innerHTML = data.map((item, index) => index % every ? "<span></span>" : `<span>${esc(costEnergyTickLabel(item.start, bucketS))}</span>`).join("");
  }
  $("#costEnergySub").textContent = `${costPeriodLabel()} · ${costEnergyBucketLabel(bucketS)} · bestemming boven, bron onder`;
  $$("#costEnergyLegend [data-cost-series]").forEach((button) => {
    const off = hidden.has(button.dataset.costSeries);
    button.classList.toggle("off", off);
    button.setAttribute("aria-pressed", String(!off));
  });
  if (!host.dataset.costEnergyBound) {
    host.dataset.costEnergyBound = "1";
    host.addEventListener("mousemove", (event) => {
      const points = state.costEnergyChartData || [];
      const tooltip = $("#costEnergyTooltip");
      if (!points.length || !tooltip) return;
      const rect = host.getBoundingClientRect();
      const fraction = Math.min(0.999, Math.max(0, (event.clientX - rect.left) / rect.width));
      const item = points[Math.floor(fraction * points.length)];
      if (!item) return;
      tooltip.innerHTML = `<strong>${costEnergyTickLabel(item.start, Number(state.costEnergy?.bucket_s || 900))}</strong><br>` +
        `bestemming: huis ${num(item.house, 2)} · EV ${num(item.ev, 2)} · warmtepomp ${num(item.hp, 2)}<br>` +
        `accu laden ${num(item.batteryCharge, 2)} · teruglevering ${num(item.gridExport, 2)} kWh<br>` +
        `bron: net ${num(item.gridImport, 2)} · zon ${num(item.solar, 2)} · accu ${num(item.batteryDischarge, 2)} kWh<br>` +
        `prijs ${num(item.price * 100, 1)} ct` + (item.soc === null ? "" : ` · SoC ${num(item.soc, 0)}%`);
      tooltip.style.left = `${clamp(event.clientX - rect.left, 80, rect.width - 80)}px`;
      tooltip.style.top = `${clamp(event.clientY - rect.top - 96, 4, rect.height - 106)}px`;
      tooltip.classList.remove("hidden");
    });
    host.addEventListener("mouseleave", () => $("#costEnergyTooltip")?.classList.add("hidden"));
  }
}

function drawCostEnergyChart() {
  renderCostEnergyChart();
}

function costBookingSource(allocation) {
  const grid = Number(allocation.grid_kwh || 0);
  const solar = Number(allocation.solar_kwh || 0);
  const battery = Number(allocation.battery_kwh || 0);
  if (solar >= grid && solar >= battery && solar > 0) return "Eigen zon";
  if (battery >= grid && battery > 0) return "Accu";
  return "Net";
}

function costBookingRows() {
  const names = new Map((state.config?.assets || []).map((asset) => [asset.id, asset.name]));
  const rows = [];
  if (state.costBookings?.allocations) {
    const intervals = new Map((state.costBookings.intervals || []).map((item) => [item.interval_start, item]));
    for (const allocation of state.costBookings.allocations) {
      const interval = intervals.get(allocation.interval_start);
      if (!interval) continue;
      const source = costBookingSource(allocation);
      rows.push({
        time: allocation.interval_start,
        description: `${names.get(allocation.asset_id) || allocation.asset_id} · ${source.toLowerCase()}`,
        counterparty: source,
        direction: "in",
        energy: Number(allocation.total_kwh || 0),
        cost: Number(allocation.cost_eur || 0),
        assetId: allocation.asset_id,
        status: "Verwerkt",
      });
    }
    for (const interval of state.costBookings.intervals || []) {
      const exported = Number(interval.export_kwh || 0);
      if (exported <= 0.001) continue;
      rows.push({
        time: interval.interval_start,
        description: "Teruglevering aan net",
        counterparty: "Netbeheerder",
        direction: "out",
        energy: exported,
        cost: Number(interval.export_eur || 0),
        assetId: "",
        status: "Opbrengst",
        revenue: true,
      });
    }
    const income = state.costEvIncome || {};
    for (const session of income.sessions || []) {
      const compensation = Number(session.compensation_eur || 0);
      if (compensation > 0.001) {
        rows.push({
          time: session.started_at,
          description: `Laadvergoeding · ${session.vehicle || "EV"}`,
          counterparty: "E-Flux",
          direction: "in",
          energy: Number(session.energy_kwh || 0),
          cost: compensation,
          assetId: "",
          status: "Vergoeding",
          revenue: true,
        });
      }
    }
    if (Number(income.ere || 0) > 0.001) {
      const times = (income.sessions || []).map((session) => session.ended_at || session.started_at).filter(Boolean).sort();
      rows.push({
        time: times[times.length - 1] || new Date().toISOString(),
        description: "ERE-certificaten (geschat)",
        counterparty: "Joulo",
        direction: "in",
        energy: 0,
        cost: Number(income.ere),
        assetId: "",
        status: "Schatting",
        revenue: true,
      });
    }
  } else if (state.costs?.series) {
    for (const item of state.costs.series) {
      rows.push({
        time: item.start,
        description: `Periodeoverzicht · ${item.label}`,
        counterparty: "Net",
        direction: Number(item.net_eur || 0) >= 0 ? "in" : "out",
        energy: Number(item.import_kwh || 0) + Number(item.export_kwh || 0),
        cost: Number(item.total_eur || 0),
        assetId: "",
        status: "Samengevat",
      });
    }
  }
  return rows.sort((a, b) => new Date(b.time) - new Date(a.time) || Math.abs(b.cost) - Math.abs(a.cost));
}

function renderCostBookings() {
  const body = $("#costBookingsTable tbody");
  if (!body) return;
  const all = costBookingRows();
  const assetFilter = $("#costBookingAsset")?.value || "";
  const search = ($("#costBookingSearch")?.value || "").toLowerCase().trim();
  const filtered = all.filter((row) => (!assetFilter || row.assetId === assetFilter) && (!search || `${row.description} ${row.counterparty}`.toLowerCase().includes(search)));
  const shown = filtered.slice(0, 15);
  body.innerHTML = shown.length ? shown.map((row) => {
    const direction = row.direction === "out" ? "out" : "in";
    const cost = row.revenue ? `+${euro(row.cost)}` : euro(row.cost);
    const rowDate = new Date(row.time);
    const timeText = state.costMode === "day" ? timeLabel(rowDate) : `${new Intl.DateTimeFormat("nl-NL", { day: "2-digit", month: "short" }).format(rowDate)} ${timeLabel(rowDate)}`;
    return `<tr><td>${timeText}</td><td><strong>${esc(row.description)}</strong></td><td>${esc(row.counterparty)}</td><td><span class="ledger-dir ${direction}">${direction === "in" ? "in" : "uit"}</span></td><td class="num">${num(row.energy, 2)} kWh</td><td class="num ${row.revenue ? "pos" : ""}">${cost}</td><td><span class="status-pill ${row.status === "Opbrengst" ? "ok" : ""}">${esc(row.status)}</span></td></tr>`;
  }).join("") : `<tr><td colspan="7" class="empty">Geen boekingen gevonden voor deze filters.</td></tr>`;
  $("#costBookingsCount").textContent = `${filtered.length} ${filtered.length === 1 ? "boeking" : "boekingen"}`;
  $("#costBookingsMeta").textContent = filtered.length > shown.length ? `Laatste ${shown.length} van ${filtered.length}` : `${filtered.length} resultaten`;
  $("#costBookingsNote").textContent = filtered.length > shown.length
    ? `Laatste ${shown.length} van ${filtered.length} boekingen in deze periode. Gebruik de filters of Export CSV voor het volledige overzicht.`
    : "Boekingen worden per kwartier verwerkt. De toerekening per apparaat kan afwijken van de meterrekening.";
  const select = $("#costBookingAsset");
  if (select && select.options.length <= 1) {
    const assets = [...new Map(all.filter((row) => row.assetId).map((row) => [row.assetId, row.description.split(" · ")[0]])).entries()];
    select.innerHTML = '<option value="">Alle apparaten</option>' + assets.map(([id, name]) => `<option value="${esc(id)}">${esc(name)}</option>`).join("");
  }
}

function renderCostSummaryAndChecks() {
  const data = state.costs;
  if (!data) return;
  const totals = data.totals || {};
  const evIncome = state.costEvIncome || {};
  const compensation = Number(evIncome.compensation || 0);
  const ereIncome = Number(evIncome.ere || 0);
  const evTotal = compensation + ereIncome;
  const netAfterEv = Number(totals.total_eur || 0) - evTotal;
  const summary = $("#costSummaryBody");
  const systemEur = Number(totals.system_eur || 0);
  if (summary) {
    summary.innerHTML = `
      <div class="cost-summary-row"><span>Afname net</span><strong>${num(totals.import_kwh, 1)} kWh</strong><small>${euro(totals.import_eur)}</small></div>
      <div class="cost-summary-row"><span>Teruglevering</span><strong>${num(totals.export_kwh, 1)} kWh</strong><small class="pos">−${euro(totals.export_eur)}</small></div>
      <div class="cost-summary-row"><span>Systeem &amp; accu</span><strong class="${systemEur <= 0 ? "pos" : ""}">${systemEur <= 0 ? `−${euro(-systemEur)}` : euro(systemEur)}</strong><small>accu-inkoop en -voordeel</small></div>
      <div class="cost-summary-row"><span>Vaste kosten</span><strong>${euro(totals.standing_eur)}</strong><small>netbeheer</small></div>
      <div class="cost-summary-row"><span>EV-laadvergoeding</span><strong class="pos">${compensation > 0 ? `−${euro(compensation)}` : "—"}</strong><small>${num(evIncome.energy_kwh, 1)} kWh</small></div>
      <div class="cost-summary-row"><span>ERE (geschat)</span><strong class="${ereIncome > 0 ? "pos" : ""}">${ereIncome > 0 ? `−${euro(ereIncome)}` : "—"}</strong><small>jaarverrekening</small></div>
      <div class="cost-summary-total"><span>Netto na EV</span><strong>${euro(netAfterEv)}</strong></div>
      <p class="form-note">Meterkosten minus EV-opbrengst. Accu-energie telt als vermeden kosten; het systeemsaldo sluit de toerekening op de meter. ERE is een schatting op basis van het Joulo-jaartotaal en wordt jaarlijks verrekend.</p>`;
  }
  const totalEl = $("#costKpiTotal");
  if (totalEl) totalEl.textContent = euro(netAfterEv);
  const totalSub = $("#costKpiTotalSub");
  if (totalSub) totalSub.textContent = `meter ${euro(totals.total_eur)}${evTotal > 0 ? ` · EV ${euro(evTotal)}` : ""}`;
  $("#costSummaryPeriod").textContent = `${costPeriodLabel()} · ${data.data_quality?.intervals || 0} kwartieren`;
  const quality = data.data_quality || {};
  const allocated = (totals.per_asset || []).reduce((sum, item) => sum + Number(item.cost_eur || 0), 0);
  const diff = allocated - Number(totals.energy_eur || 0);
  const systemSaldo = totals.system_eur === undefined ? -diff : Number(totals.system_eur || 0);
  const checks = $("#costChecks");
  if (checks) {
    checks.innerHTML = [
      `<div class="cost-check-row"><span>Kwartieren</span><strong>${quality.intervals || 0} / ${quality.expected_intervals ?? "—"}</strong></div>`,
      `<div class="cost-check-row"><span>Datakwaliteit</span><strong class="${quality.complete ? "pos" : "neg"}">${quality.complete ? "Compleet" : "Onvolledig"}</strong></div>`,
      `<div class="cost-check-row"><span>Systeem &amp; accu (saldo)</span><strong class="${systemSaldo <= 0 ? "pos" : ""}">${systemSaldo <= 0 ? `−${euro(-systemSaldo)}` : euro(systemSaldo)}</strong></div>`,
      `<div class="cost-check-row"><span>Boekingen</span><strong>${(state.costBookings?.allocations || []).length || "—"}</strong></div>`,
      `<div class="cost-check-row"><span>EV-sessies</span><strong>${evIncome.count || 0}</strong></div>`,
    ].join("");
  }
  const insights = data.insights || {};
  $("#costInsights").innerHTML = [
    insights.most_expensive ? `<div><span>Duurste periode</span><strong>${esc(insights.most_expensive.label)} · ${euro(insights.most_expensive.total_eur)}</strong></div>` : "",
    insights.cheapest ? `<div><span>Goedkoopste periode</span><strong>${esc(insights.cheapest.label)} · ${euro(insights.cheapest.total_eur)}</strong></div>` : "",
    insights.biggest_asset ? `<div><span>Grootste kostenpost</span><strong>${esc(insights.biggest_asset.name)} · ${euro(insights.biggest_asset.cost_eur)}</strong></div>` : "",
  ].filter(Boolean).join("");
}

async function loadCostEvIncome(start, end) {
  try {
    if (!state.ereSummary && !state.costEreAttempted && state.config?.ere?.api_token_set) {
      state.costEreAttempted = true;
      await loadEreSummary();
    }
    const data = await api("ev/sessions?limit=200");
    const sessions = (data.sessions || []).filter((session) => {
      if (session.status === "active" || Number(session.energy_kwh || 0) <= 0.001) return false;
      const moment = new Date(session.started_at).getTime();
      return Number.isFinite(moment) && moment >= start.getTime() && moment < end.getTime();
    });
    let compensation = 0;
    let energy = 0;
    let ere = 0;
    for (const session of sessions) {
      compensation += Number(session.compensation_eur || 0);
      energy += Number(session.energy_kwh || 0);
      const estimate = ereEstimate(session);
      if (estimate) ere += Number(estimate.eur || 0);
    }
    state.costEvIncome = { sessions, compensation, energy_kwh: energy, ere, count: sessions.length };
  } catch (error) {
    console.warn("EV-verrekening laden mislukt", error);
    state.costEvIncome = { sessions: [], compensation: 0, energy_kwh: 0, ere: 0, count: 0 };
  }
  renderCostSummaryAndChecks();
  renderCostBookings();
  renderCostAssets();
}

async function loadCostBookings(start, end) {
  const days = (end - start) / 86400000;
  try {
    state.costBookings = days <= 40
      ? await api(`ledger/intervals?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`)
      : null;
  } catch (error) {
    console.warn("Boekingen laden mislukt", error);
    state.costBookings = null;
  }
  renderCostBookings();
  renderCostSummaryAndChecks();
}

function exportCostCsv() {
  const rows = costBookingRows();
  const header = ["Tijd", "Omschrijving", "Tegenpartij", "Richting", "Energie_kWh", "Kosten_EUR", "Status"];
  const lines = [header.join(";")].concat(rows.map((row) => [
    row.time, row.description, row.counterparty, row.direction === "out" ? "uit" : "in",
    Number(row.energy || 0).toFixed(3).replace(".", ","), Number(row.cost || 0).toFixed(3).replace(".", ","), row.status,
  ].map((value) => `"${String(value).replaceAll('"', '""')}"`).join(";")));
  const blob = new Blob([lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `kd-grootboek-${costPeriodLabel().replaceAll(/[^a-zA-Z0-9]+/g, "-")}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
}

function renderCosts() {
  const data = state.costs;
  if (!data) return;
  const totals = data.totals || {};
  $("#costKpiTotal").textContent = euro(totals.total_eur);
  $("#costKpiTotalSub").textContent = `${num(totals.import_kwh, 1)} kWh import · ${num(totals.export_kwh, 1)} kWh export`;
  $("#costKpiEnergy").textContent = euro(totals.energy_eur);
  $("#costKpiEnergySub").textContent = `import ${euro(totals.import_eur)} · export ${euro(totals.export_eur)}`;
  $("#costKpiStanding").textContent = euro(totals.standing_eur);
  $("#costKpiSolar").textContent = totals.self_consumption_pct !== null && totals.self_consumption_pct !== undefined ? `${num(totals.self_consumption_pct, 0)}%` : "—";
  $("#costKpiSolarSub").textContent = `${num(totals.solar_kwh, 1)} kWh eigen zon`;
  if (data.delta) {
    const delta = Number(data.delta.total_eur || 0);
    $("#costKpiDelta").textContent = `${delta > 0 ? "+" : ""}${euro(delta)}`;
    $("#costKpiDelta").className = delta > 0 ? "neg" : delta < 0 ? "pos" : "";
    $("#costKpiDeltaSub").textContent = data.delta.pct === null || data.delta.pct === undefined ? "vorige periode" : `${data.delta.pct > 0 ? "+" : ""}${num(data.delta.pct, 1)}%`;
  } else {
    $("#costKpiDelta").textContent = "—";
    $("#costKpiDelta").className = "";
    $("#costKpiDeltaSub").textContent = "geen vergelijking";
  }
  $("#costChartSub").textContent = `${costPeriodLabel()} · ${({ total_eur: "netto", import_eur: "importkosten", export_eur: "exportopbrengst" })[state.costMetric] || state.costMetric}`;
  $("#costPeriodMeta").textContent = `${data.series?.length || 0} periode(n)`;
  const quality = data.data_quality || {};
  $("#costDataQuality").textContent = quality.complete
    ? `${quality.intervals} kwartieren verwerkt.`
    : `Let op: ${quality.intervals} van ${quality.expected_intervals} kwartieren aanwezig; bedragen kunnen onvolledig zijn.`;
  renderCostAssets();
  renderCostTable();
  renderCostSummaryAndChecks();
  renderCostBookings();
  drawCostOverview();
}

function renderCostAssets() {
  const totals = state.costs?.totals || {};
  const assets = totals.per_asset || [];
  const items = [
    { name: "Netimport", cost: Number(totals.import_eur || 0), kwh: Number(totals.import_kwh || 0), cls: "blue" },
    { name: "Teruglevering", cost: -Number(totals.export_eur || 0), kwh: -Number(totals.export_kwh || 0), cls: "purple" },
    ...assets.map((item) => ({ name: item.name, cost: Number(item.cost_eur || 0), kwh: Number(item.kwh || 0), cls: "green" })),
    ...(Number(totals.system_eur || 0) ? [{ name: "Systeem & accu", cost: Number(totals.system_eur || 0), kwh: 0, cls: "amber" }] : []),
    ...(Number(state.costEvIncome?.compensation || 0) ? [{ name: "EV-laadvergoeding", cost: -Number(state.costEvIncome.compensation), kwh: Number(state.costEvIncome.energy_kwh || 0), cls: "green" }] : []),
    ...(Number(state.costEvIncome?.ere || 0) ? [{ name: "ERE (geschat)", cost: -Number(state.costEvIncome.ere), kwh: 0, cls: "green" }] : []),
    ...(Number(totals.standing_eur || 0) ? [{ name: "Vaste kosten", cost: Number(totals.standing_eur || 0), kwh: 0, cls: "amber" }] : []),
  ].filter((item) => Math.abs(item.cost) > 0.001 || Math.abs(item.kwh) > 0.001);
  const max = Math.max(0.01, ...items.map((item) => Math.abs(item.cost)));
  const box = $("#costAssetBars");
  if (!box) return;
  box.innerHTML = items.length
    ? items.map((item) => `<div class="cost-bar-row cost-category-row"><span>${esc(item.name)}</span><div class="cost-bar-track"><i class="${item.cls}" style="width:${Math.min(100, Math.abs(item.cost) / max * 100)}%"></i></div><strong>${item.cost < 0 ? "+" : ""}${euro(Math.abs(item.cost))}</strong><small>${num(item.kwh, 1)} kWh</small></div>`).join("")
    : `<p class="muted">Nog geen toerekening.</p>`;
}

function renderCostTable() {
  const data = state.costs;
  const body = $("#costPeriodTable tbody");
  if (!data?.series?.length) {
    body.innerHTML = `<tr><td colspan="8" class="empty">Nog geen data voor deze periode.</td></tr>`;
    return;
  }
  const previous = data.previous_series || [];
  body.innerHTML = data.series.map((item, index) => {
    const prev = previous[index] ? Number(previous[index].total_eur || 0) : null;
    const delta = prev === null ? null : Number(item.total_eur || 0) - prev;
    const deltaText = delta === null ? "—" : `${delta > 0 ? "+" : ""}${euro(delta)}`;
    const deltaClass = delta === null ? "muted" : delta > 0 ? "neg" : delta < 0 ? "pos" : "";
    return `<tr data-cost-index="${index}"><td><strong>${esc(item.label)}</strong></td><td class="num">${num(item.import_kwh, 1)}</td><td class="num">${num(item.export_kwh, 1)}</td><td class="num">${euro(item.import_eur)}</td><td class="num">${euro(item.export_eur)}</td><td class="num">${euro(item.standing_eur)}</td><td class="num">${euro(item.total_eur)}</td><td class="num ${deltaClass}">${deltaText}</td></tr>`;
  }).join("");
}

async function costDrill(index) {
  const item = state.costs?.series?.[index];
  if (!item) return;
  const start = new Date(item.start);
  if (state.costMode === "day") {
    await loadCostDetail(String(item.key || item.start).slice(0, 10));
    return;
  }
  state.costAnchor = start;
  state.costMode = "day";
  await loadCosts();
}

async function loadCostDetail(day) {
  try {
    const data = await api(`ledger/day?day=${encodeURIComponent(day)}`);
    state.costDetailDay = day;
    const totals = data.totals || {};
    const intervals = data.intervals || [];
    const assets = data.per_asset || [];
    $("#costDetailTitle").textContent = `Dagdetail · ${dayFmt.format(new Date(`${day}T12:00:00`))}`;
    const detailSystem = Number(totals.system_eur || 0);
    $("#costDetailBody").innerHTML = `
      <div class="metric-row five">
        <div class="metric"><span>Totaal</span><strong>${euro(totals.total_eur)}</strong></div>
        <div class="metric"><span>Import</span><strong>${euro(totals.grid_import_eur)}</strong></div>
        <div class="metric"><span>Export</span><strong>${euro(totals.grid_export_eur)}</strong></div>
        <div class="metric"><span>Systeem &amp; accu</span><strong class="${detailSystem <= 0 ? "pos" : ""}">${detailSystem <= 0 ? `−${euro(-detailSystem)}` : euro(detailSystem)}</strong></div>
        <div class="metric"><span>Vast</span><strong>${euro(totals.standing_charges_eur)}</strong></div>
      </div>
      <div class="split-grid">
        <div><h3>Duurste kwartieren</h3><div class="table-wrap"><table class="data-table compact"><thead><tr><th>Tijd</th><th class="num">Import</th><th class="num">Export</th><th class="num">Kosten</th></tr></thead><tbody>${intervals.map((item) => `<tr><td>${timeLabel(item.start)}</td><td class="num">${num(item.import_kwh, 1)} kWh</td><td class="num">${num(item.export_kwh, 1)} kWh</td><td class="num">${euro(Number(item.import_eur) - Number(item.export_eur))}</td></tr>`).join("")}</tbody></table></div></div>
        <div><h3>Per apparaat</h3><div class="table-wrap"><table class="data-table compact"><thead><tr><th>Apparaat</th><th class="num">kWh</th><th class="num">Kosten</th></tr></thead><tbody>${assets.map((item) => `<tr><td>${esc(item.name)}</td><td class="num">${num(item.kwh, 1)}</td><td class="num">${euro(item.cost_eur)}</td></tr>`).join("")}</tbody></table></div></div>
      </div>`;
    $("#costDetailPanel").classList.remove("hidden");
    $("#costDetailPanel").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) { toast(error.message, "err"); }
}

function initCosts() {
  $("#costPrev")?.addEventListener("click", () => {
    const mode = state.costMode;
    const d = new Date(state.costAnchor);
    if (mode === "day") d.setDate(d.getDate() - 1);
    else if (mode === "week") d.setDate(d.getDate() - 7);
    else if (mode === "year") d.setFullYear(d.getFullYear() - 1);
    else d.setMonth(d.getMonth() - 1, 1);
    state.costAnchor = d;
    loadCosts();
  });
  $("#costNext")?.addEventListener("click", () => {
    const mode = state.costMode;
    const d = new Date(state.costAnchor);
    if (mode === "day") d.setDate(d.getDate() + 1);
    else if (mode === "week") d.setDate(d.getDate() + 7);
    else if (mode === "year") d.setFullYear(d.getFullYear() + 1);
    else d.setMonth(d.getMonth() + 1, 1);
    state.costAnchor = d;
    loadCosts();
  });
  $("#costToday")?.addEventListener("click", () => { state.costAnchor = new Date(); loadCosts(); });
  $("#costDate")?.addEventListener("change", (event) => {
    if (!event.target.value) return;
    state.costAnchor = new Date(`${event.target.value}T12:00:00`);
    loadCosts();
  });
  $$("#costModes [data-cost-mode]").forEach((button) => button.addEventListener("click", () => {
    state.costMode = button.dataset.costMode;
    loadCosts();
  }));
  $$("#costMetrics [data-cost-metric]").forEach((button) => button.addEventListener("click", () => {
    state.costMetric = button.dataset.costMetric;
    updateCostControls();
    drawCostOverview();
    $("#costChartSub").textContent = `${costPeriodLabel()} · ${({ total_eur: "netto", import_eur: "importkosten", export_eur: "exportopbrengst" })[state.costMetric] || state.costMetric}`;
  }));
  $("#costCompare")?.addEventListener("change", loadCosts);
  $("#costPeriodTable tbody")?.addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-cost-index]");
    if (row) costDrill(Number(row.dataset.costIndex));
  });
  $("#costDetailClose")?.addEventListener("click", () => $("#costDetailPanel").classList.add("hidden"));
  $("#costBookingAsset")?.addEventListener("change", renderCostBookings);
  $("#costBookingSearch")?.addEventListener("input", renderCostBookings);
  $("#costExportCsv")?.addEventListener("click", exportCostCsv);
  $$("#costEnergyLegend [data-cost-series]").forEach((button) => {
    button.addEventListener("click", () => {
      const key = button.dataset.costSeries;
      if (state.costEnergyHidden.has(key)) state.costEnergyHidden.delete(key);
      else state.costEnergyHidden.add(key);
      renderCostEnergyChart();
    });
  });
  $("#backtestBtn")?.addEventListener("click", runBacktest);
}

function renderTariffBreakdown() {
  const price = state.prices?.current;
  const container = $("#tariffBreakdown");
  if (!price) { container.innerHTML = `<span class="muted">Nog geen prijsinformatie.</span>`; return; }
  $("#tariffTime").textContent = `${timeLabel(price.start)}–${timeLabel(price.end)} · ${price.source}`;
  const labels = {
    market: "markt",
    supplier_markup: "opslag",
    purchase_fee: "inkoopkosten",
    energy_tax: "energiebelasting",
    vat: "btw",
    export_fee: "terugleververgoeding",
    teruglever_kosten: "terugleverkosten",
    saldering: "saldering",
    all_in: "all-in",
  };
  const chips = Object.entries(price.components || {}).filter(([, value]) => abs(value) > 0.000001).map(([key, value]) => `<div class="tariff-chip"><span>${esc(labels[key] || key)}</span><strong>${num(value * 100, 2)} ct</strong></div>`);
  chips.push(`<div class="tariff-chip"><span>inkoop totaal</span><strong>${num(price.import_eur_kwh * 100, 2)} ct</strong></div>`);
  chips.push(`<div class="tariff-chip"><span>verkoop netto</span><strong>${num(price.export_eur_kwh * 100, 2)} ct</strong></div>`);
  container.innerHTML = chips.join("");
}
function abs(value) { return Math.abs(Number(value || 0)); }
async function runBacktest() {
  $("#backtestStatus").textContent = "Bezig…"; $("#backtestStatus").className = "status-pill work";
  $("#backtestBtn").disabled = true;
  try {
    const result = await api("backtest?days=7");
    $("#backtestStatus").textContent = "Klaar"; $("#backtestStatus").className = "status-pill ok";
    $("#backtestBody").innerHTML = `
      <div class="metric-row">
        <div class="metric"><span>Werkelijke kosten</span><strong>${euro(result.actual_cost_eur)}</strong></div>
        <div class="metric"><span>Optimaal met voorkennis</span><strong>${euro(result.optimized_cost_eur)}</strong></div>
        <div class="metric"><span>Mogelijke besparing</span><strong>${euro(result.savings_eur)} (${num(result.savings_pct, 1)}%)</strong></div>
        <div class="metric"><span>Kwartieren</span><strong>${num(result.slots)}</strong></div>
      </div>
      <p class="form-note">${(result.notes || []).map(esc).join(" ")}</p>`;
  } catch (error) {
    $("#backtestStatus").textContent = "Mislukt"; $("#backtestStatus").className = "status-pill warn";
    $("#backtestBody").textContent = error.message;
  } finally { $("#backtestBtn").disabled = false; }
}
/* ------------------------------------------------------------------ */
/* EV en declaratie                                                   */
/* ------------------------------------------------------------------ */
async function loadSessions() {
  try {
    const data = await api("ev/sessions?limit=50");
    state.sessions = data.sessions || [];
    await loadEreSummary();
    renderSessions();
  } catch (error) { toast(error.message, "err"); }
}

function ereEstimate(session) {
  const data = state.ereSummary;
  const energy = data?.energy || {};
  const totalKwh = Number(energy.total_kwh_all || energy.total_kwh || 0);
  const sessionKwh = Number(session?.energy_kwh || 0);
  if (!data?.position || totalKwh <= 0 || sessionKwh <= 0) return null;
  const totalEre = Number(energy.total_ere_credits || data.position.year_ere || 0);
  const expected = Number(data.position.total_expected_eur ?? data.position.ytd_expected_eur ?? 0);
  const price = Number(data.price?.current?.mid_eur || 0);
  const erePerKwh = totalEre > 0 ? totalEre / totalKwh : 0;
  let eurPerKwh = expected > 0 ? expected / totalKwh : 0;
  if (eurPerKwh <= 0 && price > 0 && erePerKwh > 0) eurPerKwh = erePerKwh * price;
  if (eurPerKwh <= 0) return null;
  return { eur: sessionKwh * eurPerKwh, ere: sessionKwh * erePerKwh, price, eurPerKwh };
}

function evStatusLabel(status) {
  return status === "active" ? "Bezig" : status === "completed" ? "Afgerond" : status || "—";
}

function renderSessions() {
  const body = $("#sessionTable tbody");
  const sessions = state.sessions || [];
  $("#sessionCount").textContent = `${sessions.length} sessie(s)`;
  const active = sessions.find((session) => session.status === "active") || sessions[0] || null;
  const sessionLabel = $("#evSessionLabel");
  if (sessionLabel) sessionLabel.textContent = active ? (active.status === "active" ? "Bezig" : "Afgerond") : "Geen sessie";
  $("#evSessionEnergy").textContent = active ? `${num(active.energy_kwh, 1)} kWh` : "—";
  $("#evSessionCost").textContent = active ? euro(active.cost?.total_eur) : "—";
  $("#evSessionComp").textContent = active ? euro(active.compensation_eur) : "—";
  $("#evSessionNet").textContent = active ? euro(active.cost?.net_eur) : "—";

  const completed = sessions.filter((session) => session.status !== "active");
  const totalKwh = completed.reduce((sum, session) => sum + Number(session.energy_kwh || 0), 0);
  const totalCost = completed.reduce((sum, session) => sum + Number(session.cost?.total_eur || 0), 0);
  const totalComp = completed.reduce((sum, session) => sum + Number(session.compensation_eur || 0), 0);
  const totalEre = completed.reduce((sum, session) => sum + (ereEstimate(session)?.eur || 0), 0);
  const totalProfit = totalComp - totalCost;
  $("#sessionTotals").textContent = completed.length
    ? `Recent: ${completed.length} afgeronde sessie(s) · ${num(totalKwh, 1)} kWh · ${euro(totalCost)} kosten · ${euro(totalComp)} E-Flux · ${euro(totalEre)} ERE* · ${totalProfit >= 0 ? "+" : ""}${euro(totalProfit)} winst. ERE* is een schatting op basis van het Joulo-jaartotaal.`
    : "Nog geen afgeronde sessies.";
  $("#evKpiSessions").textContent = `${completed.length}`;
  $("#evKpiEnergy").textContent = `${num(totalKwh, 1)} kWh`;
  $("#evKpiNet").textContent = euro(totalCost - totalComp);
  $("#evKpiComp").textContent = euro(totalComp);
  $("#evKpiActive").textContent = active ? (active.status === "active" ? "Bezig" : "Recent") : "Geen";
  $("#evKpiActiveSub").textContent = active ? `${num(active.energy_kwh, 1)} kWh · ${euro(active.cost?.total_eur)}` : "—";

  if (!sessions.length) {
    body.innerHTML = `<tr><td colspan="8" class="empty">Nog geen laadsessies.</td></tr>`;
    return;
  }
  body.innerHTML = sessions.map((session) => `<tr class="clickable" data-session="${esc(session.session_id)}">
    <td>${dateTimeLabel(session.started_at)}</td>
    <td>${esc(session.vehicle || "—")}</td>
    <td>${num(session.energy_kwh, 1)}</td>
    <td>${euro(session.cost?.total_eur)}</td>
    <td>${euro(session.compensation_eur)}</td>
    <td>${(() => { const estimate = ereEstimate(session); return estimate ? `${euro(estimate.eur)}<span class="muted">*</span>` : "—"; })()}</td>
    <td>${(() => { const profit = Number(session.cost?.profit_eur || 0); return profit > 0 ? `+${euro(profit)}` : euro(profit); })()}</td>
    <td><span class="badge">${esc(evStatusLabel(session.status))}</span></td>
  </tr>`).join("");
  $$("#sessionTable tbody tr[data-session]").forEach((row) => row.addEventListener("click", () => loadSessionDetail(row.dataset.session)));
}

function buildSessionPhases(rows, session) {
  const points = (rows || [])
    .map((row) => ({ ...row, ts_value: new Date(row.ts).getTime(), power: Number(row.power_w || 0), soc: row.soc_pct === null || row.soc_pct === undefined ? null : Number(row.soc_pct), meter: Number(row.meter_kwh || 0) }))
    .filter((row) => Number.isFinite(row.ts_value))
    .sort((a, b) => a.ts_value - b.ts_value);
  if (!points.length) return [];
  const phases = [];
  let current = null;
  points.forEach((point) => {
    if (!current) {
      current = { start: point.ts_value, end: point.ts_value, powerSum: 0, count: 0, peak: 0, meterStart: point.meter, meterEnd: point.meter, socStart: point.soc, socEnd: point.soc, reason: "start" };
    } else {
      const previous = current._last;
      const gap = (point.ts_value - previous.ts_value) / 1000;
      const powerChanged = Math.abs(point.power - previous.power) > 1000;
      if (gap > 300 || powerChanged) {
        current.end = point.ts_value;
        phases.push(current);
        current = {
          start: point.ts_value, end: point.ts_value, powerSum: 0, count: 0, peak: 0,
          meterStart: point.meter, meterEnd: point.meter, socStart: point.soc, socEnd: point.soc,
          reason: gap > 300 ? "gat" : point.power > 50 ? "laden" : "pauze",
        };
      }
    }
    current.end = point.ts_value;
    current.powerSum += point.power;
    current.count += 1;
    current.peak = Math.max(current.peak, point.power);
    current.meterEnd = point.meter;
    current.socEnd = point.soc ?? current.socEnd;
    current._last = point;
  });
  if (current) phases.push(current);
  return phases.map((phase) => {
    const durationH = Math.max(0, (phase.end - phase.start) / 3600000);
    const energy = phase.meterEnd >= phase.meterStart ? Math.max(0, phase.meterEnd - phase.meterStart) : (phase.powerSum / Math.max(1, phase.count)) * durationH / 1000;
    return {
      start: phase.start,
      end: phase.end,
      durationH,
      power: phase.count ? phase.powerSum / phase.count : 0,
      peak: phase.peak,
      energy,
      socStart: phase.socStart,
      socEnd: phase.socEnd,
      reason: phase.reason,
    };
  });
}

function drawSessionChart(rows) {
  const canvas = $("#sessionChart");
  const setup = setupCanvas(canvas);
  if (!setup) return;
  const { ctx, width, height } = setup;
  const points = (rows || [])
    .map((row) => ({ ts: new Date(row.ts).getTime(), power: Number(row.power_w || 0) / 1000, soc: row.soc_pct === null || row.soc_pct === undefined ? NaN : Number(row.soc_pct) }))
    .filter((row) => Number.isFinite(row.ts) && Number.isFinite(row.power))
    .sort((a, b) => a.ts - b.ts);
  if (!points.length) { drawEmpty(ctx, width, height, "Geen metingen"); return; }
  const pad = { left: 42, right: 38, top: 16, bottom: 24 };
  const minPower = Math.min(0, ...points.map((point) => point.power));
  const maxPower = Math.max(0.5, ...points.map((point) => point.power));
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const minTs = points[0].ts, maxTs = points[points.length - 1].ts || points[0].ts + 1;
  const x = (ts) => pad.left + plotW * (ts - minTs) / Math.max(1, maxTs - minTs);
  const yPower = (value) => pad.top + plotH * (1 - (value - minPower) / Math.max(0.1, maxPower - minPower));
  const ySoc = (value) => pad.top + plotH * (1 - Math.max(0, Math.min(100, value)) / 100);
  drawGrid(ctx, width, height, pad, minPower, maxPower, 4);
  ctx.beginPath();
  points.forEach((point, index) => { if (index === 0) ctx.moveTo(x(point.ts), yPower(point.power)); else ctx.lineTo(x(point.ts), yPower(point.power)); });
  ctx.strokeStyle = cssVar("--blue"); ctx.lineWidth = 2; ctx.stroke();
  const socPoints = points.filter((point) => Number.isFinite(point.soc));
  if (socPoints.length) {
    ctx.beginPath();
    socPoints.forEach((point, index) => { if (index === 0) ctx.moveTo(x(point.ts), ySoc(point.soc)); else ctx.lineTo(x(point.ts), ySoc(point.soc)); });
    ctx.strokeStyle = cssVar("--purple"); ctx.lineWidth = 1.5; ctx.stroke();
  }
  ctx.fillStyle = cssVar("--muted-2"); ctx.font = "10px " + cssVar("--font"); ctx.textAlign = "left";
  ctx.fillText("kW", 8, pad.top + 6); ctx.textAlign = "right"; ctx.fillText("SoC %", width - 4, pad.top + 6);
  ctx.textAlign = "center";
  const count = Math.min(6, points.length);
  for (let index = 0; index < count; index += 1) {
    const point = points[Math.floor(index * (points.length - 1) / Math.max(1, count - 1))];
    ctx.fillText(timeLabel(point.ts), x(point.ts), height - 8);
  }
}

async function loadSessionDetail(sessionId) {
  try {
    const data = await api(`ev/sessions/${encodeURIComponent(sessionId)}`);
    const session = data.session;
    const rows = data.meter_values || [];
    const cost = session.cost || {};
    const ere = ereEstimate(session);
    const phases = buildSessionPhases(rows, session);
    const start = new Date(session.started_at);
    const end = session.ended_at ? new Date(session.ended_at) : null;
    const durationMin = end ? Math.max(0, (end - start) / 60000) : null;
    const peak = rows.reduce((max, row) => Math.max(max, Number(row.power_w || 0)), 0);
    const socRows = rows.filter((row) => row.soc_pct !== null && row.soc_pct !== undefined);
    const socStart = socRows.length ? Number(socRows[0].soc_pct) : null;
    const socEnd = socRows.length ? Number(socRows[socRows.length - 1].soc_pct) : null;
    const avgPower = rows.length ? rows.reduce((sum, row) => sum + Number(row.power_w || 0), 0) / rows.length : 0;
    $("#sessionDetailTitle").textContent = `${session.vehicle || "Laadsessie"} · ${shortDayFmt.format(start)}`;
    $("#sessionDetailSub").textContent = `${timeLabel(session.started_at)}–${end ? timeLabel(session.ended_at) : "nu"} · ${evStatusLabel(session.status)}`;
    $("#sessionDetail").classList.add("session-detail-expanded");
    $("#sessionDetailBody").innerHTML = `
      <div class="session-summary">
        <div><span>Periode</span><strong>${timeLabel(session.started_at)}–${end ? timeLabel(session.ended_at) : "nu"}</strong></div>
        <div><span>Duur</span><strong>${durationMin === null ? "—" : `${num(durationMin, 0)} min`}</strong></div>
        <div><span>Energie</span><strong>${num(session.energy_kwh, 2)} kWh</strong></div>
        <div><span>Gem. vermogen</span><strong>${num(avgPower)} W</strong></div>
        <div><span>Piekvermogen</span><strong>${num(peak)} W</strong></div>
        <div><span>SoC</span><strong>${socStart === null ? "—" : `${num(socStart, 0)}% → ${num(socEnd, 0)}%`}</strong></div>
        <div><span>Kosten</span><strong>${euro(cost.total_eur)}</strong></div>
        <div><span>Netto</span><strong>${euro(cost.net_eur)}</strong></div>
        <div><span>Winst</span><strong>${cost.profit_eur > 0 ? `+${euro(cost.profit_eur)}` : euro(cost.profit_eur || 0)}</strong></div>
      </div>
      <div class="legend" style="justify-content:flex-start;margin-bottom:4px;"><span class="legend-dot blue"></span>vermogen <span class="legend-dot purple"></span>SoC</div>
      <div class="chart-wrap session-chart-wrap"><canvas id="sessionChart" height="230"></canvas></div>
      <h3>Sessieverloop</h3>
      <div class="table-wrap session-phases"><table class="data-table compact"><thead><tr><th>Periode</th><th>Duur</th><th>Vermogen</th><th>Energie</th><th>SoC</th><th>Bijzonderheid</th></tr></thead><tbody>
        ${phases.length ? phases.map((phase) => `<tr><td>${timeLabel(phase.start)}–${timeLabel(phase.end)}</td><td>${num(phase.durationH * 60, 0)} min</td><td>${num(phase.power)} W</td><td>${num(phase.energy, 2)} kWh</td><td>${phase.socStart === null ? "—" : `${num(phase.socStart, 0)}% → ${num(phase.socEnd, 0)}%`}</td><td>${esc({ start: "start", laden: "laden", pauze: "pauze", gat: "meting ontbreekt" }[phase.reason] || phase.reason)}</td></tr>`).join("") : `<tr><td colspan="6" class="empty">Geen fasegegevens.</td></tr>`}
      </tbody></table></div>
      <p class="form-note">Herkomst: net ${num(cost.grid_kwh, 2)} kWh · zon ${num(cost.solar_kwh, 2)} kWh · batterij ${num(cost.battery_kwh || 0, 2)} kWh. Effectieve prijs ${num(cost.effective_price_eur_kwh * 100, 2)} ct/kWh.</p>
      <p class="form-note">ERE* is een schatting: ${ere ? `${num(ere.ere, 2)} ERE × ${euro(ere.price)}/ERE` : "Joulo-ERE-data niet beschikbaar"}. ERE wordt jaarlijks verrekend.</p>
      <details class="session-raw"><summary>Ruwe metingen tonen (${rows.length})</summary><div class="table-wrap"><table class="data-table compact"><thead><tr><th>Tijd</th><th>Meterstand</th><th>Vermogen</th><th>SoC</th></tr></thead><tbody>${rows.map((row) => `<tr><td>${dateTimeLabel(row.ts)}</td><td>${num(row.meter_kwh, 3)} kWh</td><td>${num(row.power_w)} W</td><td>${num(row.soc_pct, 0)}%</td></tr>`).join("")}</tbody></table></div></details>
      <div class="form-actions"><button class="secondary-btn" type="button" id="sessionRecalcBtn">Kosten en vergoeding herberekenen</button></div>`;
    drawSessionChart(rows);
    $("#sessionRecalcBtn")?.addEventListener("click", () => recalcSession(sessionId));
    $("#sessionDetail").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) { toast(error.message, "err"); }
}

async function recalcSession(sessionId) {
  try {
    await api(`ev/sessions/${encodeURIComponent(sessionId)}/finalize`, { method: "POST" });
    toast("Sessie herberekend.", "ok");
    await loadSessionDetail(sessionId);
    await loadSessions();
  } catch (error) {
    toast(`Herberekenen mislukt: ${error.message}`, "err");
  }
}

async function loadEreSummary(force = false) {
  const box = $("#ereSummary");
  if (!box) return;
  const cfg = state.config?.ere;
  if (cfg?.enabled === false) {
    state.ereSummary = null;
    box.textContent = "ERE-koppeling staat tijdelijk uit.";
    const revenue = $("#evEreRevenue");
    if (revenue) revenue.textContent = "—";
    return;
  }
  if (!cfg?.api_token_set) {
    state.ereSummary = null;
    box.textContent = "Joulo is niet gekoppeld. Koppel ERE via Instellingen → Laadvergoeding & ERE.";
    const revenue = $("#evEreRevenue");
    if (revenue) revenue.textContent = "—";
    return;
  }
  box.textContent = force ? "ERE verversen…" : "ERE laden…";
  try {
    const data = await api(force ? "ere/refresh" : "ere", force ? { method: "POST" } : {});
    state.ereSummary = data;
    renderEreSummary(data);
  } catch (error) {
    box.textContent = error.message;
  }
}

function renderEreSummary(data) {
  const pos = data.position;
  const box = $("#ereSummary");
  if (!pos) { box.textContent = "Joulo is niet geconfigureerd."; return; }
  const paid = Number(pos.paid?.net_eur || 0);
  const expected = Number(pos.total_expected_eur ?? pos.ytd_expected_eur ?? 0);
  const unsold = Number(pos.unsold?.ere || 0);
  const price = data.price?.current?.mid_eur;
  const year = pos.compliance_year ?? new Date().getFullYear();
  $("#evEreRevenue").textContent = paid > 0 ? euro(paid) : expected > 0 ? euro(expected) : "—";
  box.innerHTML = `
    <div class="declaration-summary">
      <div><span>Boekjaar</span><strong>${esc(String(year))}</strong></div>
      <div><span>Uitbetaald</span><strong>${euro(paid)}</strong></div>
      <div><span>Verwacht dit jaar</span><strong>${euro(expected)}</strong></div>
      <div><span>Nog te verkopen</span><strong>${num(unsold, 2)} ERE</strong></div>
      <div><span>Marktprijs</span><strong>${price !== undefined && price !== null ? `${euro(price)}/ERE` : "—"}</strong></div>
    </div>
    <p class="form-note">Beschikbaar ${num(pos.allocatable_ere || 0, 2)} ERE · openstaand ${num(pos.pending_ere || 0, 2)} ERE · te ontvangen ${euro(pos.payable?.net_eur || 0)}${data.fetched_at ? ` · opgehaald ${timeLabel(data.fetched_at)}` : ""}. ERE wordt door Joulo jaarlijks verrekend en is niet per laadsessie toe te wijzen.</p>`;
}

function initEv() {
  $("#evRefreshBtn").addEventListener("click", () => loadSessions());
  $("#ereSummaryRefresh")?.addEventListener("click", async () => { await loadEreSummary(true); renderSessions(); });
}

/* ------------------------------------------------------------------ */
/* Instellingen                                                       */
/* ------------------------------------------------------------------ */
function getPath(object, path) {
  return path.split(".").reduce((current, key) => (current == null ? undefined : current[key]), object);
}
function setPath(object, path, value) {
  const keys = path.split(".");
  let current = object;
  keys.slice(0, -1).forEach((key) => { if (!(key in current)) current[key] = {}; current = current[key]; });
  current[keys[keys.length - 1]] = value;
}
function fillConfigInputs() {
  if (!state.config) return;
  $$("#configForm [data-config]").forEach((input) => {
    if (document.activeElement === input) return;
    const value = getPath(state.config, input.dataset.config);
    if (input.type === "checkbox") input.checked = Boolean(value);
    else input.value = value ?? "";
  });
}

function providerCatalog() {
  return state.meta?.epexprijzen_providers || [];
}

function providerEntry(providerId) {
  return providerCatalog().find((entry) => entry.id === providerId) || null;
}

function providerLabel(entry) {
  if (!entry) return "—";
  return entry.product ? `${entry.name} — ${entry.product}` : entry.name;
}

function intervalLabel(interval) {
  return interval === "60m" ? "1 uur" : "15 minuten";
}

function feedInLabel(value) {
  const amount = Math.abs(Number(value || 0));
  if (!amount) return "geen teruglevercomponent";
  return value < 0 ? `terugleverbonus € ${num(amount, 3)}/kWh` : `terugleverkosten € ${num(amount, 3)}/kWh`;
}

function mergeTariff(updates) {
  Object.assign(state.config.tariffs, updates);
  fillConfigInputs();
}

function applyEpexDefaults(providerId, interval = "15m") {
  const entry = providerEntry(providerId) || providerCatalog()[0];
  const id = entry?.id || providerId;
  const chosenInterval = interval || entry?.interval || "15m";
  const fee = Number(entry?.feed_in_fee_excl_vat || 0);
  state.wizardSource = "epexprijzen";
  state.wizardProvider = id;
  state.wizardInterval = chosenInterval;
  mergeTariff({
    price_source: "epexprijzen",
    contract_type: chosenInterval === "60m" ? "dynamic_hour" : "dynamic_quarter",
    epexprijzen_provider: id,
    supplier: entry ? providerLabel(entry) : id,
    supplier_markup_eur_kwh: 0,
    purchase_fee_eur_kwh: 0,
    export_fee_pct_of_supply: null,
    export_fee_eur_kwh: fee < 0 ? Math.abs(fee) : 0,
    teruglever_kosten_eur_kwh: fee > 0 ? fee : 0,
    saldering_enabled: true,
    saldering_applies_dynamic: true,
    enforce_export_minimum: true,
  });
}

function applyManualDefaults() {
  state.wizardSource = "manual";
  state.wizardProvider = "";
  state.wizardInterval = "";
  mergeTariff({
    price_source: "manual",
    contract_type: "fixed",
    supplier: "Handmatig",
    epexprijzen_provider: "",
    supplier_markup_eur_kwh: 0,
    purchase_fee_eur_kwh: 0,
    export_fee_pct_of_supply: null,
    export_fee_eur_kwh: 0,
    teruglever_kosten_eur_kwh: 0,
    fixed_import_eur_kwh: 0.30,
    fixed_export_eur_kwh: 0.05,
    saldering_enabled: true,
    saldering_applies_dynamic: true,
    enforce_export_minimum: false,
  });
}

function applyInterval(interval) {
  state.wizardInterval = interval;
  state.config.tariffs.contract_type = interval === "60m" ? "dynamic_hour" : "dynamic_quarter";
  fillConfigInputs();
}

function currentSetupTitle() {
  const tariffs = state.config?.tariffs || {};
  if (tariffs.price_source === "manual") return "Handmatig vast tarief";
  const entry = providerEntry(tariffs.epexprijzen_provider);
  return entry ? `epexprijzen.nl · ${providerLabel(entry)}` : `epexprijzen.nl · ${tariffs.epexprijzen_provider || "—"}`;
}

function currentSetupSub() {
  const tariffs = state.config?.tariffs || {};
  if (tariffs.price_source === "manual") {
    return `Vast contract · import € ${num(tariffs.fixed_import_eur_kwh, 3)}/kWh · export € ${num(tariffs.fixed_export_eur_kwh, 3)}/kWh`;
  }
  return `Dynamisch per ${intervalLabel(state.wizardInterval)} · ${feedInLabel(state.config.tariffs.teruglever_kosten_eur_kwh ? state.config.tariffs.teruglever_kosten_eur_kwh : -Number(state.config.tariffs.export_fee_eur_kwh || 0))}`;
}

function fillProviderSelect() {
  const select = $("#setupProvider");
  if (!select) return;
  const catalog = providerCatalog();
  select.innerHTML = catalog.map((entry) => `<option value="${esc(entry.id)}">${esc(providerLabel(entry))}</option>`).join("");
  if (!catalog.length) {
    select.innerHTML = `<option value="${esc(state.wizardProvider || "energyzero")}">${esc(state.wizardProvider || "energyzero")}</option>`;
  }
  select.value = state.wizardProvider;
  if (!select.value && select.options.length) {
    select.selectedIndex = 0;
    state.wizardProvider = select.value;
  }
}

function renderProviderInfo() {
  const entry = providerEntry(state.wizardProvider);
  const info = $("#setupProviderInfo");
  if (!entry) {
    info.innerHTML = `<strong>Geen catalogusgegevens.</strong> Controleer de leveranciersnaam en tarieven handmatig.`;
    return;
  }
  info.innerHTML = `<strong>${esc(providerLabel(entry))}</strong><br>
    Standaardafrekening: ${esc(entry.interval === "60m" ? "per uur" : "per kwartier")} ·
    Vastrecht: € ${num(entry.monthly_fee_eur, 2)}/maand ·
    ${esc(feedInLabel(entry.feed_in_fee_excl_vat))}<br>
    <span class="muted">Catalogus gecontroleerd op ${esc(state.meta?.epexprijzen_verified || "—")}. Alle waarden zijn in de laatste stap aanpasbaar.</span>`;
}

function activeSettingsSectionId() {
  return document.querySelector("#configForm .settings-section.active")?.dataset.section || "";
}

const WIZARD_MODAL_TITLES = {
  setupWizard: { eyebrow: "Energie & tarieven", title: "Prijsbron en contract" },
  deviceWizard: { eyebrow: "Apparaatconfiguratie", title: "Apparaat toevoegen" },
  vehicleWizard: { eyebrow: "Auto's", title: "Auto instellen" },
  compensationWizard: { eyebrow: "Laadvergoeding", title: "Vergoeding instellen" },
  ereWizard: { eyebrow: "ERE", title: "ERE-koppeling" },
};

function openWizardModal(wizard, meta = {}) {
  const body = $("#wizardModalBody");
  if (!wizard || !body) return;
  $$("#wizardModalBody .wizard").forEach((item) => {
    if (item !== wizard) item.classList.add("hidden");
  });
  if (wizard.parentElement !== body) body.appendChild(wizard);
  const defaults = WIZARD_MODAL_TITLES[wizard.id] || { eyebrow: "Configuratie", title: "Instellen" };
  const eyebrow = $("#wizardModalEyebrow");
  const title = $("#wizardModalTitle");
  if (eyebrow) eyebrow.textContent = meta.eyebrow || defaults.eyebrow;
  if (title) title.textContent = meta.title || defaults.title;
  wizard.classList.remove("hidden");
  $("#wizardModal")?.classList.remove("hidden");
}

function hideWizardModal(wizardId = null) {
  const body = $("#wizardModalBody");
  if (!body) return;
  $$("#wizardModalBody .wizard").forEach((wizard) => {
    if (!wizardId || wizard.id === wizardId) wizard.classList.add("hidden");
  });
  if (!body.querySelector(".wizard:not(.hidden)")) {
    $("#wizardModal")?.classList.add("hidden");
  }
}

function closeWizardFromModal() {
  const wizard = document.querySelector("#wizardModalBody .wizard:not(.hidden)");
  if (!wizard) {
    hideWizardModal();
    return;
  }
  if (wizard.id === "setupWizard") {
    if (!state.config?.setup_completed) {
      toast("Rond eerst de prijsbron-setup af.", "err", 5000);
      return;
    }
    state.wizardEditing = false;
    renderWizard();
    return;
  }
  if (wizard.id === "compensationWizard") {
    state.compensationEditing = false;
    renderCompensationState();
    return;
  }
  if (wizard.id === "ereWizard") {
    state.ereEditing = false;
    renderEreState();
    return;
  }
  hideWizardModal(wizard.id);
}

function renderWizard() {
  if (!state.config) return;
  const completed = Boolean(state.config.setup_completed);
  const setupLocked = !completed;
  $(".settings-savebar")?.classList.toggle("hidden", setupLocked);
  $("#saveConfigBtn")?.classList.toggle("hidden", setupLocked);
  const badge = $("#setupBadge");
  badge.textContent = completed ? "Voltooid" : "Setup vereist";
  badge.className = `status-pill ${completed ? "ok" : "warn"}`;
  const shouldShow = !completed || state.wizardEditing;
  $("#setupCurrent").classList.toggle("hidden", !completed || state.wizardEditing);
  if (shouldShow && activeSettingsSectionId() === "tarief") {
    openWizardModal($("#setupWizard"), { eyebrow: "Energie & tarieven", title: "Prijsbron en contract" });
  } else {
    hideWizardModal("setupWizard");
  }
  $("#setupCurrentTitle").textContent = currentSetupTitle();
  $("#setupCurrentSub").textContent = currentSetupSub();
  if (completed && !state.wizardEditing) return;

  const steps = ["source"];
  if (state.wizardSource === "epexprijzen") steps.push("provider", "interval");
  steps.push("review");
  if (!steps.includes(state.wizardStep)) state.wizardStep = "source";
  $$("#setupWizard [data-wizard-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.wizardPanel === state.wizardStep));
  $$("#setupWizard [data-wizard-indicator]").forEach((item) => {
    const step = item.dataset.wizardIndicator;
    const index = ["source", "provider", "interval", "review"].indexOf(step);
    const current = ["source", "provider", "interval", "review"].indexOf(state.wizardStep);
    item.classList.toggle("hidden", state.wizardSource === "manual" && (step === "provider" || step === "interval"));
    item.classList.toggle("active", step === state.wizardStep);
    item.classList.toggle("complete", index >= 0 && index < current);
  });
  $$("#setupWizard [data-source]").forEach((button) => button.classList.toggle("active", state.wizardSourceChosen && button.dataset.source === state.wizardSource));
  fillProviderSelect();
  renderProviderInfo();
  $$("#setupWizard [data-interval]").forEach((button) => button.classList.toggle("active", button.dataset.interval === state.wizardInterval));
  const entry = providerEntry(state.wizardProvider);
  $("#setupIntervalInfo").textContent = entry
    ? `${providerLabel(entry)} rekent standaard per ${entry.interval === "60m" ? "uur" : "kwartier"}. Je mag hier afwijken; de optimizer werkt intern altijd per kwartier.`
    : "Kies hoe je wilt afrekenen.";
  $$("#tariffReviewFields [data-show-for]").forEach((field) => field.classList.toggle("hidden", field.dataset.showFor !== state.wizardSource));
  $("#setupSummary").innerHTML = state.wizardSource === "manual"
    ? `<div><span>Prijsbron</span><strong>Handmatig vast</strong></div><div><span>Contract</span><strong>Vast</strong></div><div><span>Import / export</span><strong>€ ${num(state.config.tariffs.fixed_import_eur_kwh, 3)} / € ${num(state.config.tariffs.fixed_export_eur_kwh, 3)}</strong></div>`
    : `<div><span>Prijsbron</span><strong>epexprijzen.nl</strong></div><div><span>Leverancier</span><strong>${esc(entry ? providerLabel(entry) : state.wizardProvider)}</strong></div><div><span>Afrekening</span><strong>${esc(intervalLabel(state.wizardInterval))}</strong></div>`;
  $("#setupCatalogueNote").textContent = state.wizardSource === "epexprijzen"
    ? `Voorstel uit de epexprijzen.nl-catalogus (gecontroleerd ${state.meta?.epexprijzen_verified || "—"}). De teruglevercomponent is exclusief btw en blijft aanpasbaar. Controleer je actuele tariefkaart.`
    : "Vul je werkelijke all-in import- en exporttarieven in. Handmatig is alleen voor een vast contract.";
}

function setWizardStep(step) {
  state.wizardStep = step;
  state.wizardEditing = true;
  renderWizard();
}

function initWizard() {
  const wizard = $("#setupWizard");
  wizard.addEventListener("click", (event) => {
    const source = event.target.closest("[data-source]");
    if (source) {
      state.wizardSource = source.dataset.source;
      state.wizardSourceChosen = true;
      if (source.dataset.source === "manual") {
        applyManualDefaults();
        setWizardStep("review");
      } else {
        const entry = providerEntry(state.wizardProvider) || providerCatalog()[0];
        applyEpexDefaults(state.wizardProvider || entry?.id || "energyzero", state.wizardInterval || entry?.interval || "15m");
        setWizardStep("provider");
      }
      return;
    }
    const next = event.target.closest("[data-wizard-next]");
    if (next) {
      const target = next.dataset.wizardNext;
      if (target === "interval") {
        state.wizardProvider = $("#setupProvider").value || state.wizardProvider;
        const entry = providerEntry(state.wizardProvider);
        applyEpexDefaults(state.wizardProvider, state.wizardInterval || entry?.interval || "15m");
      } else if (target === "review") {
        applyInterval(state.wizardInterval || "15m");
      }
      setWizardStep(target);
      return;
    }
    const back = event.target.closest("[data-wizard-back]");
    if (back) {
      setWizardStep(back.dataset.wizardBack);
    }
  });
  $("#setupProvider").addEventListener("change", () => {
    state.wizardProvider = $("#setupProvider").value;
    const entry = providerEntry(state.wizardProvider);
    if (entry) {
      state.wizardInterval = entry.interval;
      applyEpexDefaults(state.wizardProvider, entry.interval);
    }
    renderWizard();
  });
  wizard.addEventListener("click", (event) => {
    const interval = event.target.closest("[data-interval]");
    if (interval) {
      applyInterval(interval.dataset.interval);
      renderWizard();
    }
  });
  $("#setupEditBtn").addEventListener("click", () => {
    state.wizardEditing = true;
    state.wizardStep = "source";
    state.wizardSource = state.config.tariffs.price_source || "epexprijzen";
    state.wizardProvider = state.config.tariffs.epexprijzen_provider || "energyzero";
    state.wizardInterval = state.config.tariffs.contract_type === "dynamic_hour" ? "60m" : "15m";
    state.wizardSourceChosen = true;
    renderWizard();
  });
  $("#setupSave").addEventListener("click", () => saveConfig(null, { completeSetup: true }));
  $("#wizardModalClose")?.addEventListener("click", closeWizardFromModal);
  $("#wizardModal")?.addEventListener("click", (event) => {
    if (event.target === event.currentTarget) closeWizardFromModal();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("#wizardModal")?.classList.contains("hidden")) {
      closeWizardFromModal();
    }
  });
}

function renderSettings() {
  renderVehicles();
  renderDeviceSections();
  if (!state.config) return;
  fillConfigInputs();
  updateBatteryTargetVisibility();
  renderAdapterForms();
  const saved = localStorage.getItem("hems-settings-section") || "algemeen";
  showSettingsSection(settingsSectionAlias(saved));
  renderWizard();
}

const SETTINGS_SECTION_ALIASES = {
  prioriteiten: "optimizer",
  voorspelling: "optimizer",
  pv: "batterij",
  koppelingen: "mqtt",
  adapters: "mqtt",
  apparaten: "mqtt",
};

function settingsSectionAlias(section) {
  return SETTINGS_SECTION_ALIASES[section] || section;
}

function setSettingsSaveState(text) {
  ["#settingsDirtyStatus", "#settingsHeadStatus", "#configSaveState"].forEach((selector) => {
    const el = $(selector);
    if (el) el.textContent = text;
  });
}

function refreshSettingsDirtyUI() {
  const dirty = state.settingsDirty;
  const label = dirty ? "Niet-opgeslagen wijzigingen" : "Alle wijzigingen opgeslagen";
  setSettingsSaveState(label);
  $("#settingsSaveBar")?.classList.toggle("dirty", dirty);
  $("#settingsUndoBtn")?.toggleAttribute("disabled", !dirty);
  const save = $("#saveConfigBtn");
  if (save) save.dataset.dirty = dirty ? "true" : "false";
  $$("#settingsNav button").forEach((button) => {
    button.classList.toggle("dirty", state.settingsDirtySections.has(button.dataset.settings));
  });
}

function markSettingsDirty(event) {
  if (event?.target?.closest?.("#configForm")) {
    const section = event.target.closest(".settings-section")?.dataset.section;
    state.settingsDirty = true;
    if (section) state.settingsDirtySections.add(section);
    refreshSettingsDirtyUI();
  }
}

function resetSettingsDirty() {
  state.settingsDirty = false;
  state.settingsDirtySections.clear();
  refreshSettingsDirtyUI();
}

async function undoSettingsChanges() {
  if (!state.settingsDirty) return;
  try {
    await loadConfig();
    renderSettings();
    resetSettingsDirty();
    toast("Wijzigingen ongedaan gemaakt.", "ok");
  } catch (error) {
    toast(`Ongedaan maken mislukt: ${error.message}`, "err");
  }
}
async function loadMqttStatus() {
  try {
    const data = await api("mqtt/status");
    const el = $("#mqttLiveStatus");
    if (el) {
      el.textContent = data.enabled
        ? `${data.connected ? "Verbonden" : "Niet verbonden"} · ${data.broker || "geen broker"}${data.last_publish ? ` · laatste publicatie ${timeLabel(data.last_publish)}` : ""}${data.last_error ? ` · ${data.last_error}` : ""}`
        : "MQTT-export staat uit.";
    }
  } catch (error) {
    console.warn("MQTT-status:", error);
  }
}

async function testMqtt() {
  const button = $("#mqttTestBtn");
  const status = $("#mqttTestStatus");
  if (button) button.disabled = true;
  if (status) { status.textContent = "Testen…"; status.className = "status-pill"; }
  try {
    const config = collectConfig();
    const result = await api("mqtt/test", { method: "POST", body: config.mqtt });
    if (status) {
      status.textContent = result.ok ? "Verbonden" : "Mislukt";
      status.className = `status-pill ${result.ok ? "ok" : "warn"}`;
    }
    toast(result.message || (result.ok ? "MQTT verbonden." : "MQTT-test mislukt."), result.ok ? "ok" : "err", 6000);
  } catch (error) {
    if (status) { status.textContent = "Mislukt"; status.className = "status-pill warn"; }
    toast(`MQTT-test: ${error.message}`, "err", 6000);
  } finally {
    if (button) button.disabled = false;
  }
}

function showSettingsSection(section) {
  section = settingsSectionAlias(section);
  state.settingsSection = section;
  localStorage.setItem("hems-settings-section", section);
  $$("#configForm .settings-section").forEach((node) => node.classList.toggle("active", node.dataset.section === section));
  $$("#settingsNav button").forEach((button) => button.classList.toggle("active", button.dataset.settings === section));
  if (section === "mqtt") loadMqttStatus();
  if (section === "mqtt") { loadDiscovery(); loadDeviceSetup(); }
  if (section === "tarief") renderWizard();
  if (section === "declaratie") {
    showEreStep(state.ereStep || "connect");
    showCompensationStep(state.compensationStep || "model");
    loadEre();
    loadCompensationPreview();
  }
}
const ADAPTER_FIELDS = {
  homewizard_p1: [
    { key: "host", label: "IP-adres", type: "text" },
    { key: "api_version", label: "API-versie", type: "select", options: [["1", "v1 (lokaal, geen token)"], ["2", "v2 (HTTPS + token)"]] },
    { key: "port", label: "Poort", type: "number", step: "1" },
    { key: "serial", label: "Serienummer (P1)", type: "text" },
    { key: "token", label: "API-token", type: "password" },
    { key: "poll_interval_s", label: "Pollinterval (s)", type: "number", step: "0.5" },
    { key: "stale_after_s", label: "Offline na (s)", type: "number", step: "1" },
    { key: "verify_tls", label: "TLS-certificaat valideren", type: "select", options: [["true", "Ja (aanbevolen)"], ["false", "Nee (tijdelijk)"]] },
  ],
  simulator: [
    { key: "pv_kwp", label: "PV-piekvermogen (kWp)", type: "number", step: "0.1" },
    { key: "battery_kwh", label: "Batterijcapaciteit (kWh)", type: "number", step: "0.1" },
    { key: "household_base_w", label: "Basisverbruik (W)", type: "number", step: "50" },
    { key: "seed", label: "Seed", type: "number", step: "1" },
  ],
  dsmr_p1: [
    { key: "mode", label: "Modus", type: "select", options: [["tcp", "P1-over-IP (TCP)"], ["serial", "USB-serieel"]] },
    { key: "host", label: "Host", type: "text" },
    { key: "port", label: "Poort", type: "number", step: "1" },
    { key: "serial_port", label: "Seriële poort", type: "text" },
    { key: "baudrate", label: "Baudrate", type: "number", step: "1" },
  ],
  modbus: [
    { key: "host", label: "Host", type: "text" },
    { key: "port", label: "Poort", type: "number", step: "1" },
    { key: "unit_id", label: "Unit ID", type: "number", step: "1" },
    { key: "register_map", label: "Registermap", type: "text" },
    { key: "battery_capacity_kwh", label: "Batterijcapaciteit (kWh)", type: "number", step: "0.1" },
    { key: "max_charge_w", label: "Max. laden (W)", type: "number", step: "100" },
  ],
  weheat: [
    { key: "url", label: "Home Assistant-URL", type: "text" },
    { key: "token", label: "Langlevend token", type: "password" },
  ],
  ha_bridge: [
    { key: "url", label: "Home Assistant-URL", type: "text" },
    { key: "token", label: "Langlevend token", type: "password" },
  ],
  ha_entity: [
    { key: "url", label: "Home Assistant-URL", type: "text" },
    { key: "token", label: "Langlevend token", type: "password" },
  ],
  sg_ready: [
    { key: "relay_1_entity", label: "Relais 1-entiteit", type: "text" },
    { key: "relay_2_entity", label: "Relais 2-entiteit", type: "text" },
  ],
};
const ADAPTER_SECTION_TYPES = {
  net: ["homewizard_p1", "dsmr_p1"],
  batterij: ["deye", "solis", "marstek"],
  ev: ["raedian", "alfen"],
  warmtepomp: ["weheat", "sg_ready"],
  pv: ["modbus"],
  slimm: [],
  koppelingen: ["zigbee2mqtt", "homeassistant", "ha_entity", "ha_bridge"],
};

const ADAPTER_TYPE_LABELS = {
  deye: "Deye hybride omvormer",
  solis: "Solis hybride omvormer",
  marstek: "Marstek accu",
  raedian: "RAEDIAN laadpaal",
  alfen: "Alfen laadpaal",
  weheat: "Weheat warmtepomp",
  sg_ready: "SG-Ready",
  homewizard_p1: "HomeWizard P1",
  dsmr_p1: "DSMR P1",
  zigbee2mqtt: "Zigbee2MQTT",
  homeassistant: "Home Assistant",
  ha_entity: "Home Assistant-entiteit",
  ha_bridge: "Home Assistant Bridge",
  modbus: "Modbus",
  simulator: "Simulator",
};

const DEVICE_SECTION_EMPTY = {
  net: "Nog geen netmeter gekoppeld.",
  batterij: "Nog geen accu of hybride omvormer gekoppeld.",
  pv: "Nog geen PV-omvormer gekoppeld.",
  ev: "Nog geen laadpaal gekoppeld.",
  warmtepomp: "Nog geen warmtepomp gekoppeld.",
  slimm: "Nog geen slimme apparaten gekoppeld.",
  koppelingen: "Nog geen slimme stekker of Home Assistant-apparaat gekoppeld.",
};

function deviceSectionForType(type) {
  return Object.entries(ADAPTER_SECTION_TYPES).find(([, types]) => types.includes(type))?.[0] || "koppelingen";
}

function sharedHaCredentials() {
  const cfg = state.config?.home_assistant || {};
  const urlInput = $("#configForm [data-config=\"home_assistant.url\"]")?.value?.trim() || "";
  const tokenInput = $("#configForm [data-config=\"home_assistant.token\"]")?.value?.trim() || "";
  return {
    url: String(cfg.url || urlInput || "").trim(),
    token: String(cfg.token || tokenInput || "").trim(),
    verify_tls: cfg.verify_tls !== false,
  };
}

function deviceSectionForAdapter(adapter) {
  const assets = (state.config?.assets || []).filter((asset) => asset.adapter === adapter.id);
  const kinds = new Set(assets.map((asset) => asset.kind));
  if (kinds.has("heat_pump")) return "warmtepomp";
  if (kinds.has("ev_charger")) return "ev";
  if (kinds.has("battery") || kinds.has("hybrid_inverter")) return "batterij";
  if (kinds.has("pv_inverter")) return "pv";
  if (kinds.has("smart_plug")) return "slimm";
  if (kinds.has("grid_meter")) return "net";
  if (!assets.length) return deviceSectionForType(adapter.type);
  return "koppelingen";
}

function deviceSetupSubtitle(adapter, assets) {
  const parts = [ADAPTER_TYPE_LABELS[adapter.type] || adapter.type];
  if (assets.length > 1) parts.push(assets.map((asset) => asset.name).join(", "));
  const kinds = new Set(assets.map((asset) => asset.kind));
  if (kinds.has("battery")) {
    const battery = assets.find((asset) => asset.kind === "battery");
    const capacity = battery?.limits?.capacity_kwh ?? state.config?.battery?.capacity_kwh;
    const charge = battery?.limits?.max_charge_w ?? state.config?.battery?.max_charge_w;
    if (capacity) parts.push(`${num(capacity, 1)} kWh`);
    if (charge) parts.push(`${num(charge / 1000, 1)} kW laden`);
  }
  if (kinds.has("ev_charger")) {
    const maxCurrent = state.config?.ev?.max_current_a;
    const phases = state.config?.ev?.phases;
    if (maxCurrent) parts.push(`max ${num(maxCurrent, 0)} A`);
    if (phases) parts.push(`${phases}-fase`);
  }
  if (kinds.has("heat_pump")) {
    const pump = assets.find((asset) => asset.kind === "heat_pump");
    const label = [pump?.brand, pump?.model].filter(Boolean).join(" ");
    if (label) parts.push(label);
    else if (adapter.options?.device_name) parts.push(adapter.options.device_name);
  }
  if (kinds.has("grid_meter") || kinds.has("pv_inverter")) {
    const asset = assets[0];
    const label = [asset?.brand, asset?.model].filter(Boolean).join(" ");
    if (label) parts.push(label);
  }
  parts.push(adapter.enabled ? "actief" : "uit");
  return parts.join(" · ");
}

function deviceSetupCard(adapter, assets) {
  const title = assets.length === 1
    ? (assets[0].name || ADAPTER_TYPE_LABELS[adapter.type] || adapter.id)
    : (ADAPTER_TYPE_LABELS[adapter.type] || adapter.id);
  const kinds = new Set(assets.map((asset) => asset.kind));
  const liveHash = kinds.has("heat_pump") ? "warmtepomp" : kinds.has("ev_charger") ? "laden" : "";
  return `<div class="setup-current device-current">
    <div class="setup-current-main">
      <span class="eyebrow">Huidige setup</span>
      <strong>${esc(title)}</strong>
      <span class="muted">${esc(deviceSetupSubtitle(adapter, assets))}</span>
    </div>
    <div class="device-current-actions">
      ${liveHash ? `<button class="secondary-btn" type="button" data-open-live="${liveHash}">Bekijk live</button>` : ""}
      <button class="secondary-btn" type="button" data-edit-adapter="${esc(adapter.id)}">Wijzig setup</button>
      <button class="secondary-btn" type="button" data-diagnostics="${esc(adapter.id)}">Diagnose</button>
      <button class="danger-btn" type="button" data-delete-adapter="${esc(adapter.id)}">Verwijderen</button>
    </div>
  </div>`;
}

function renderDeviceSections() {
  if (!state.config) return;
  const adapters = state.config.adapters || [];
  const grouped = {};
  adapters.forEach((adapter) => {
    const section = deviceSectionForAdapter(adapter);
    (grouped[section] ||= []).push(adapter);
  });
  Object.keys(ADAPTER_SECTION_TYPES).forEach((sectionId) => {
    const box = $(`#deviceCards-${sectionId}`);
    if (!box) return;
    const items = grouped[sectionId] || [];
    box.innerHTML = items.length
      ? items.map((adapter) => deviceSetupCard(
        adapter,
        (state.config.assets || []).filter((asset) => asset.adapter === adapter.id),
      )).join("")
      : `<p class="muted">${DEVICE_SECTION_EMPTY[sectionId] || "Nog geen apparaat in deze categorie."}</p>`;
  });
  $$("#configForm .device-current-list [data-edit-adapter]").forEach((button) => {
    button.addEventListener("click", () => openDeviceEdit(button.dataset.editAdapter));
  });
  $$("#configForm .device-current-list [data-diagnostics]").forEach((button) => {
    button.addEventListener("click", () => openDiagnostics(button.dataset.diagnostics));
  });
  $$("#configForm .device-current-list [data-delete-adapter]").forEach((button) => {
    button.addEventListener("click", () => deleteAdapter(button.dataset.deleteAdapter));
  });
  $$("#configForm .device-current-list [data-open-live]").forEach((button) => {
    button.addEventListener("click", () => { location.hash = button.dataset.openLive; });
  });
}

function openDeviceSetup(category, sectionId) {
  state.setup.requestId = (state.setup.requestId || 0) + 1;
  state.setup.category = category;
  state.setup.categoryLocked = true;
  state.setup.plugin = null;
  state.setup.plugins = [];
  state.setup.models = [];
  state.setup.loading = true;
  state.setup.values = {};
  state.setup.preview = null;
  state.setup.pumps = [];
  state.setup.devices = [];
  state.setup.discovered = null;
  state.setup.editingAdapterId = "";
  state.setup.appendAdapterId = "";
  state.setup.mappingEditable = true;
  state.setup.assetNames = {};
  state.setup.step = "brand";
  openWizardModal($("#deviceWizard"), { eyebrow: "Apparaatconfiguratie", title: "Apparaat toevoegen" });
  renderDeviceWizard();
  loadDeviceBrands();
}

async function openHaAssetWizard(adapterId) {
  const adapter = (state.config?.adapters || []).find((item) => item.id === adapterId);
  if (!adapter) { toast("Home Assistant-adapter niet gevonden.", "err"); return; }
  const data = await api("setup/plugins?category=smart_plug");
  const plugin = (data.plugins || []).find((item) => item.id === "homeassistant");
  if (!plugin) { toast("Universele Home Assistant-plugin niet gevonden.", "err"); return; }
  const sharedHa = sharedHaCredentials();
  state.setup = {
    ...state.setup,
    categories: state.setup.categories || [],
    plugins: [],
    plugin,
    models: plugin.models || [],
    model: "homeassistant",
    category: "smart_plug",
    categoryLocked: true,
    skipModel: true,
    step: "connection",
    transport: "ha",
    values: {
      url: adapter.options?.url || sharedHa.url,
      token: adapter.options?.token || sharedHa.token,
      asset_kind: "smart_plug",
      device_id: "",
      discovered: null,
    },
    preview: null,
    devices: [],
    pumps: [],
    discovered: null,
    editingAdapterId: "",
    appendAdapterId: adapterId,
    mappingEditable: true,
    assetNames: {},
  };
  openWizardModal($("#deviceWizard"), { eyebrow: "Apparaatconfiguratie", title: "Home Assistant-apparaat toevoegen" });
  renderDeviceWizard();
}

async function openAdvancedAdapters() {
  state.setup.categoryLocked = false;
  state.setup.step = "category";
  openWizardModal($("#deviceWizard"), { eyebrow: "Apparaatconfiguratie", title: "Adapter toevoegen" });
  await loadDeviceSetup();
}

function updateBatteryTargetVisibility() {
  const toggle = $("#configForm [data-config=\"battery.dynamic_target\"]");
  const fields = $("#batteryTargetFields");
  if (!fields) return;
  const selfConsumption = state.config?.optimizer?.strategy === "self_consumption";
  fields.classList.toggle("hidden", !selfConsumption && !Boolean(toggle?.checked));
  if (toggle) {
    // In zelfconsumptie is het laaddoel altijd actief; de aparte toggle vervalt.
    const label = toggle.closest("label");
    if (label) label.classList.toggle("hidden", selfConsumption);
  }
}

function renderAdapterForms() {
  const container = $("#adapterForms");
  if (!state.config) return;
  $("#deviceEmptyState")?.classList.toggle("hidden", Boolean(state.config.assets?.length));
  container.innerHTML = (state.config.adapters || []).map((adapter) => {
    const fields = ADAPTER_FIELDS[adapter.type] || [];
    const inputs = fields.map((field) => {
      const value = adapter.options?.[field.key] ?? "";
      if (field.type === "select") {
        return `<label>${esc(field.label)}<select data-adapter="${esc(adapter.id)}" data-option="${field.key}">${field.options.map(([key, label]) => `<option value="${esc(key)}" ${String(value) === String(key) ? "selected" : ""}>${esc(label)}</option>`).join("")}</select></label>`;
      }
      return `<label>${esc(field.label)}<input type="${field.type}" ${field.step ? `step="${field.step}"` : ""} data-adapter="${esc(adapter.id)}" data-option="${field.key}" value="${esc(value)}"></label>`;
    }).join("");
    const entities = adapter.options?.entities ? `<label class="wide">Entiteiten (JSON)<textarea data-adapter="${esc(adapter.id)}" data-option="entities" rows="3">${esc(JSON.stringify(adapter.options.entities, null, 2))}</textarea></label>` : "";
    return `<div class="adapter-card">
      <div class="adapter-card-head">
        <div><strong>${esc(adapter.id)}</strong><br><span>${esc(adapter.type)}</span></div>
        <div class="adapter-card-actions">
          <label class="check-line"><input type="checkbox" data-adapter="${esc(adapter.id)}" data-adapter-enabled="1" ${adapter.enabled ? "checked" : ""}><span>Actief</span></label>
          ${adapter.type === "homeassistant" ? `<button class="secondary-btn" type="button" data-add-ha-asset="${esc(adapter.id)}">Apparaat toevoegen</button>` : ""}
          <button class="secondary-btn" type="button" data-edit-adapter="${esc(adapter.id)}">Bewerken</button>
          <button class="secondary-btn" type="button" data-diagnostics="${esc(adapter.id)}">Ruwe data</button>
          <button class="danger-btn" type="button" data-delete-adapter="${esc(adapter.id)}">Verwijderen</button>
        </div>
      </div>
      <div class="adapter-fields">${inputs}${entities}</div>
    </div>`;
  }).join("") + assetMappingHtml();
  $$("#adapterForms [data-delete-adapter]").forEach((button) => {
    button.addEventListener("click", () => deleteAdapter(button.dataset.deleteAdapter));
  });
  $$("#adapterForms [data-add-ha-asset]").forEach((button) => {
    button.addEventListener("click", () => openHaAssetWizard(button.dataset.addHaAsset));
  });
  $$("#adapterForms [data-diagnostics]").forEach((button) => {
    button.addEventListener("click", () => openDiagnostics(button.dataset.diagnostics));
  });
  $$("#adapterForms [data-edit-adapter]").forEach((button) => {
    button.addEventListener("click", () => openDeviceEdit(button.dataset.editAdapter));
  });
  $$("#adapterForms [data-delete-asset]").forEach((button) => {
    button.addEventListener("click", () => deleteAsset(button.dataset.deleteAsset));
  });
}

let diagnosticsTimer = null;
let diagnosticsData = null;

function renderDiagnostics(data) {
  diagnosticsData = data;
  const isDeye = data.type === "deye" || data.plugin === "deye";
  $("#diagDeyeActions")?.classList.toggle("hidden", !isDeye);
  if (!isDeye) $("#diagDeyeResult")?.classList.add("hidden");
  $("#diagTitle").textContent = `${data.adapter_id || "Adapter"} · ${data.type || ""}`;
  $("#diagSummary").innerHTML = `
    <div><span>Health</span><strong>${esc(data.health || "—")}</strong></div>
    <div><span>Laatste meting</span><strong>${esc(data.last_read_at || "—")}</strong></div>
    <div><span>Melding</span><strong>${esc(data.health_message || "—")}</strong></div>
  `;
  const body = $("#diagBody");
  let html = "";
  if (Array.isArray(data.points) && data.points.length) {
    html += `<table class="diag-table"><thead><tr><th>Key</th><th>Adres</th><th>Rauw</th><th>Waarde</th><th>Eenheid</th></tr></thead><tbody>`;
    html += data.points.map((point) => `<tr><td><strong>${esc(point.key)}</strong></td><td>${esc(point.address)}</td><td>${esc(JSON.stringify(point.raw))}</td><td>${esc(num(point.value, 3))}</td><td>${esc(point.unit || "")}</td></tr>`).join("");
    html += `</tbody></table>`;
  }
  if (data.raw && typeof data.raw === "object" && Object.keys(data.raw).length) {
    html += `<h4>Ruwe payload</h4><pre class="diag-json">${esc(JSON.stringify(data.raw, null, 2))}</pre>`;
  }
  if (data.decoded && typeof data.decoded === "object") {
    html += `<h4>Gedecodeerd</h4><pre class="diag-json">${esc(JSON.stringify(data.decoded, null, 2))}</pre>`;
  }
  html += `<details><summary>Volledige diagnostiek</summary><pre class="diag-json">${esc(JSON.stringify(data, null, 2))}</pre></details>`;
  body.innerHTML = html;
  const auto = $("#diagAuto");
  if (auto) {
    auto.checked = state.diagnosticsAuto;
    auto.addEventListener("change", () => {
      state.diagnosticsAuto = auto.checked;
      startDiagnosticsTimer();
    });
  }
}

function startDiagnosticsTimer() {
  if (diagnosticsTimer) clearInterval(diagnosticsTimer);
  diagnosticsTimer = null;
  state.diagnosticsAuto = false;
  if (state.diagnosticsAuto && state.diagnosticsAdapter) {
    diagnosticsTimer = setInterval(refreshDiagnostics, 3000);
  }
}

async function refreshDiagnostics() {
  if (!state.diagnosticsAdapter) return;
  try {
    const data = await api(`diagnostics/${encodeURIComponent(state.diagnosticsAdapter)}`);
    if (state.diagnosticsAdapter) renderDiagnostics(data);
  } catch (error) { toast(error.message, "err", 5000); }
}

async function openDiagnostics(adapterId) {
  state.diagnosticsAdapter = adapterId;
  $("#diagnosticsModal").classList.remove("hidden");
  $("#diagTitle").textContent = adapterId;
  $("#diagBody").innerHTML = `<p class="muted">Laden…</p>`;
  $("#diagDeyeStatus").textContent = "";
  $("#diagDeyeResult").classList.add("hidden");
  $("#diagDeyeResult").textContent = "";
  bindDeyeActions();
  await refreshDiagnostics();
  startDiagnosticsTimer();
}

function bindDeyeActions() {
  const actions = {
    diagDeyeHold: "hold",
    diagDeyeCharge: "charge",
    diagDeyeHighCharge: "charge_high",
    diagDeyeDischarge: "discharge",
    diagDeyeWatchdog: "watchdog",
    diagDeyeRampCharge: "ramp_charge",
    diagDeyeRampDischarge: "ramp_discharge",
  };
  Object.entries(actions).forEach(([id, action]) => {
    const button = $(`#${id}`);
    if (button) button.onclick = () => runDeyeAction(action);
  });
}

async function runDeyeAction(action) {
  const adapterId = state.diagnosticsAdapter;
  if (!adapterId) return;
  const labels = {
    allow_remote: "Allow_Remote aanzetten op register 228? Dit is een persistente instelling.",
    hold: "Hold-test starten? De batterij wordt op 0 W gehouden.",
    charge: "Laadtest starten met het ingevulde vermogen? Zet batterijbesturing eerst uit.",
    charge_high: "Test 12 kW laden starten? De omvormer laadt met maximaal toegestaan vermogen; de veiligheidslaag blijft actief.",
    discharge: "Ontlaadtest starten met het ingevulde vermogen? Zet batterijbesturing eerst uit.",
    watchdog: "Watchdogtest starten? De test activeert Remote Mode, stopt de heartbeat en wacht tot de omvormer terugvalt. Duurt ongeveer 30 seconden.",
    ramp_charge: "Traptest laden starten? Drie oplopende laadstappen met hold ertussen.",
    ramp_discharge: "Traptest ontladen starten? Drie oplopende ontlaadstappen met hold ertussen.",
  };
  const busy = {
    allow_remote: "Allow_Remote instellen…",
    hold: "Hold-test bezig…",
    charge: "Laadtest bezig…",
    charge_high: "12 kW-test bezig (30 s)…",
    discharge: "Ontlaadtest bezig…",
    watchdog: "Watchdogtest bezig… (±30 s)",
    ramp_charge: "Traptest laden bezig…",
    ramp_discharge: "Traptest ontladen bezig…",
  };
  if (!confirm(labels[action] || "Deye-test starten?")) return;
  const buttons = [
    "diagDeyeHold", "diagDeyeCharge", "diagDeyeHighCharge", "diagDeyeDischarge",
    "diagDeyeWatchdog", "diagDeyeRampCharge", "diagDeyeRampDischarge",
  ].map((id) => $(`#${id}`)).filter(Boolean);
  const status = $("#diagDeyeStatus");
  const resultBox = $("#diagDeyeResult");
  buttons.forEach((button) => { button.disabled = true; });
  if (status) status.textContent = busy[action] || "Test bezig…";
  if (resultBox) resultBox.classList.add("hidden");
  try {
    const power = Number($("#diagDeyePower")?.value || 600);
    const duration = Number($("#diagDeyeDuration")?.value || 20);
    const highDuration = Number($("#diagDeyeHighDuration")?.value || 30);
    const settle = Number($("#diagDeyeSettle")?.value ?? 10);
    const result = await api(`diagnostics/${encodeURIComponent(adapterId)}/deye-test`, {
      method: "POST",
      body: {
        action,
        power_w: action === "watchdog" ? 0 : action === "charge_high" ? 12000 : power,
        duration_s: action === "watchdog" ? 15 : action === "charge_high" ? highDuration : duration,
        settle_s: action === "watchdog" ? 0 : action === "charge_high" ? 5 : settle,
        confirm: true,
      },
    });
    if (resultBox) {
      resultBox.classList.remove("hidden");
      resultBox.textContent = JSON.stringify(result, null, 2);
    }
    if (status) status.textContent = result.ok ? "Gelukt." : (result.message || "Niet gelukt.");
    await refreshDiagnostics();
  } catch (error) {
    if (status) status.textContent = error.message;
    if (resultBox) {
      resultBox.classList.remove("hidden");
      resultBox.textContent = error.message;
    }
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

function closeDiagnostics() {
  state.diagnosticsAdapter = "";
  $("#diagnosticsModal").classList.add("hidden");
  if (diagnosticsTimer) clearInterval(diagnosticsTimer);
  diagnosticsTimer = null;
  state.diagnosticsAuto = false;
}

async function deleteAdapter(adapterId) {
  if (!confirm(`Adapter ${adapterId} en bijbehorende apparaten verwijderen?`)) return;
  try {
    const result = await api(`adapters/${encodeURIComponent(adapterId)}`, { method: "DELETE" });
    toast(`Adapter ${adapterId} verwijderd.${result.restart_required ? " Herstart de App." : " De koppeling is direct gestopt."}`, "ok", 6000);
    if (result.restart_required) {
      state.alertDismissed = false;
      $("#alertText").textContent = "Adapter verwijderd. Herstart de App om de wijziging door te voeren.";
      $("#alertBanner").classList.remove("hidden");
    }
    await loadConfig();
    renderSettings();
  } catch (error) { toast(error.message, "err", 6000); }
}

async function deleteAsset(assetId) {
  if (!confirm(`Apparaat ${assetId} verwijderen?`)) return;
  try {
    const result = await api(`assets/${encodeURIComponent(assetId)}`, { method: "DELETE" });
    toast(`Apparaat ${assetId} verwijderd.${result.restart_required ? " Herstart de App." : " De koppeling is direct bijgewerkt."}`, "ok", 6000);
    if (result.restart_required) {
      state.alertDismissed = false;
      $("#alertText").textContent = "Apparaat verwijderd. Herstart de App om de wijziging door te voeren.";
      $("#alertBanner").classList.remove("hidden");
    }
    await loadConfig();
    renderSettings();
  } catch (error) { toast(error.message, "err", 6000); }
}

function assetMappingHtml() {
  if (!state.config?.assets?.length) return "";
  const adapters = state.config.adapters || [];
  return `<div class="adapter-card">
    <div class="adapter-card-head">
      <div><strong>Apparaattoewijzing</strong><br><span>welke adapter beheert welk apparaat</span></div>
    </div>
    <div class="table-wrap"><table class="data-table compact">
      <thead><tr><th>Apparaat</th><th>Type</th><th>Adapter</th><th>Actief</th><th>Actie</th></tr></thead>
      <tbody>${state.config.assets.map((asset) => `<tr>
        <td>${esc(asset.name)} <span class="muted">(${esc(asset.id)})</span></td>
        <td>${esc(asset.kind)}</td>
        <td><select data-asset-adapter="${esc(asset.id)}">${adapters.map((adapter) => `<option value="${esc(adapter.id)}" ${asset.adapter === adapter.id ? "selected" : ""}>${esc(adapter.id)} — ${esc(adapter.type)}${adapter.enabled ? "" : " (uit)"}</option>`).join("")}</select></td>
        <td><input type="checkbox" data-asset-enabled="${esc(asset.id)}" ${asset.enabled ? "checked" : ""}></td>
        <td><button class="danger-btn" type="button" data-delete-asset="${esc(asset.id)}">Verwijderen</button></td>
      </tr>`).join("")}</tbody>
    </table></div>
    <p class="form-note">Zet de simulator uit zodra een echte meter, laadpaal of omvormer is gekoppeld. Elk apparaat hoort precies één adapter te hebben.</p>
  </div>`;
}
function collectConfig() {
  const config = JSON.parse(JSON.stringify(state.config));
  if (config.ere) delete config.ere.api_token_set;
  const seenPaths = new Set();
  $$("#configForm [data-config]").forEach((input) => {
    if (seenPaths.has(input.dataset.config)) {
      console.warn(`Dubbel configuratieveld genegeerd: ${input.dataset.config}`);
      return;
    }
    seenPaths.add(input.dataset.config);
    let value = input.type === "checkbox" ? input.checked : input.value;
    if (input.type === "number") value = value === "" ? null : Number(value);
    if (input.dataset.config === "tariffs.tax_year") value = value === "" ? null : Number(value);
    if (input.dataset.config === "grid.phases" || input.dataset.config === "ev.phases" || input.dataset.config === "ev.phase" || input.dataset.config === "battery.calibration_day") value = Number(value);
    setPath(config, input.dataset.config, value);
  });
  (config.adapters || []).forEach((adapter) => {
    const enabled = $(`#adapterForms [data-adapter="${CSS.escape(adapter.id)}"][data-adapter-enabled]`);
    if (enabled) adapter.enabled = enabled.checked;
    $$(`#adapterForms [data-adapter="${CSS.escape(adapter.id)}"][data-option]`).forEach((input) => {
      let value = input.value;
      if (input.dataset.option === "entities") {
        try { value = JSON.parse(input.value); } catch { value = adapter.options?.entities || {}; }
      } else if (input.type === "number") value = value === "" ? null : Number(value);
      else if (["port", "baudrate", "default_profile_a", "max_current_a", "phases", "unit_id", "max_charge_w", "max_power_w", "poll_interval_s", "stale_after_s"].includes(input.dataset.option)) value = Number(value);
      if (!adapter.options) adapter.options = {};
      adapter.options[input.dataset.option] = value;
    });
  });
  (config.assets || []).forEach((asset) => {
    const adapterSelect = $(`#adapterForms [data-asset-adapter="${CSS.escape(asset.id)}"]`);
    if (adapterSelect) asset.adapter = adapterSelect.value;
    const enabled = $(`#adapterForms [data-asset-enabled="${CSS.escape(asset.id)}"]`);
    if (enabled) asset.enabled = enabled.checked;
  });
  return config;
}
async function saveConfig(event, options = {}) {
  if (event) event.preventDefault();
  const button = $("#saveConfigBtn");
  const wizardButton = $("#setupSave");
  if (button) button.disabled = true;
  if (wizardButton) wizardButton.disabled = true;
  setSettingsSaveState("Bezig met opslaan…");
  try {
    const config = collectConfig();
    const complete = Boolean(options.completeSetup || (!state.config.setup_completed && state.wizardStep === "review"));
    if (!state.config.setup_completed && !complete) {
      toast("Rond eerst de prijsbron-setup af in de wizard.", "err", 5000);
      return false;
    }
    if (complete) config.setup_completed = true;
    const result = await api("config", { method: "PUT", body: config });
    state.config = result.config;
    const keepEditing = Boolean(options.keepEditing);
    if (!keepEditing) {
      state.ereEditing = false;
      state.compensationEditing = false;
      state.wizardEditing = false;
    }
    state.setupCompleted = Boolean(result.config.setup_completed);
    state.restartRequired = result.restart_required;
    state.wizardSource = result.config.tariffs?.price_source || "epexprijzen";
    state.wizardProvider = result.config.tariffs?.epexprijzen_provider || "energyzero";
    state.wizardInterval = result.config.tariffs?.contract_type === "dynamic_hour" ? "60m" : "15m";
    setSettingsSaveState(result.restart_required ? "Opgeslagen. Herstart de app om adapterwijzigingen te laden." : "Opgeslagen.");
    toast(complete ? "Setup voltooid. De eerste planning wordt gemaakt." : "Configuratie opgeslagen.", "ok");
    if (result.restart_required) {
      state.alertDismissed = false;
      $("#alertText").textContent = "Adapterconfiguratie is gewijzigd. Herstart de app (Docker of Home Assistant App) om de nieuwe koppelingen te activeren.";
      $("#alertBanner").classList.remove("hidden");
    }
    resetSettingsDirty();
    renderSettings();
    if (complete) {
      setTimeout(async () => {
        try { await api("plan/run", { method: "POST" }); await refreshAll(); } catch (error) { console.warn(error); }
      }, 900);
    }
    return true;
  } catch (error) {
    setSettingsSaveState("Opslaan mislukt.");
    toast(error.message, "err", 6000);
    return false;
  } finally {
    if (button) button.disabled = false;
    if (wizardButton) wizardButton.disabled = false;
  }
}
function deviceSteps() {
  const steps = state.setup.skipModel
    ? ["category", "brand", "connection", "review"]
    : ["category", "brand", "model", "connection", "review"];
  return state.setup.categoryLocked ? steps.filter((step) => step !== "category") : steps;
}

async function loadDeviceSetup() {
  try {
    const data = await api("setup/categories");
    state.setup.categories = data.categories || [];
    if (!state.setup.categoryLocked && !state.setup.category && state.setup.categories.length) {
      state.setup.category = state.setup.categories[0].id;
    }
    if (state.setup.categoryLocked && state.setup.step === "category") {
      state.setup.step = "brand";
    }
    state.setup.error = "";
    renderDeviceWizard();
  } catch (error) {
    console.warn("Device setup:", error);
    state.setup.error = error.message;
    renderDeviceWizard();
  }
}

function deviceStepIndex() {
  return deviceSteps().indexOf(state.setup.step);
}

function renderDeviceWizard() {
  const setup = state.setup;
  if (!setup) return;
  const badge = $("#deviceWizardBadge");
  if (badge) badge.textContent = setup.editingAdapterId ? "Bewerken" : `Stap ${Math.max(1, deviceStepIndex() + 1)}`;
  const saveButton = $("#deviceSaveBtn");
  if (saveButton) saveButton.textContent = setup.editingAdapterId ? "Wijzigingen opslaan" : "Apparaat toevoegen";
  if (setup.categoryLocked && setup.step === "category") setup.step = "brand";
  $$("#deviceWizard [data-device-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.devicePanel === setup.step));
  $$("#deviceWizard [data-device-indicator]").forEach((item) => {
    const steps = deviceSteps();
    const index = steps.indexOf(item.dataset.deviceIndicator);
    const current = deviceStepIndex();
    item.classList.toggle("hidden", index < 0);
    if (index >= 0) {
      const number = item.querySelector("span");
      if (number) number.textContent = String(index + 1);
    }
    item.classList.toggle("active", index === current);
    item.classList.toggle("complete", index >= 0 && index < current);
  });

  const categories = $("#deviceCategories");
  if (categories) {
    categories.innerHTML = setup.categories.length
      ? setup.categories.map((category) => `<button class="device-type-card ${category.id === setup.category ? "active" : ""}" type="button" data-device-category="${esc(category.id)}"><strong>${esc(category.label)}</strong><span>${category.plugins} plugin(s)</span></button>`).join("")
      : `<p class="muted">${setup.error ? `Kon apparaattypen niet laden: ${esc(setup.error)}` : "Geen apparaattypen beschikbaar."}</p>`;
  }

  const brands = $("#deviceBrands");
  if (brands) {
    brands.innerHTML = setup.loading
      ? `<p class="muted">Merken laden…</p>`
      : setup.plugins.length
        ? setup.plugins.map((plugin) => `<button class="device-type-card ${setup.plugin?.id === plugin.id ? "active" : ""}" type="button" data-device-plugin="${esc(plugin.id)}"><strong>${esc(plugin.name)}</strong><span>${esc(plugin.vendor || "")}${plugin.discovery ? " · discovery" : ""}</span></button>`).join("")
        : `<p class="muted">Geen merken voor dit type.</p>`;
  }

  const model = $("#deviceModel");
  if (model) {
    const models = setup.plugin?.models || [];
    model.innerHTML = models.map((item) => `<option value="${esc(item.id)}" ${item.id === setup.model ? "selected" : ""}>${esc(item.name || item.label || item.model || item.id)}${item.verified === false ? " (experimenteel)" : ""}</option>`).join("");
    if (!setup.model && models.length) setup.model = models[0].id;
  }
  const modelNote = $("#deviceModelNote");
  const selected = (setup.plugin?.models || []).find((item) => item.id === setup.model);
  if (modelNote) modelNote.textContent = selected
    ? `${selected.description || ""}${selected.read_only ? " · alleen lezen" : ""}`
    : "";

  renderDeviceConnection();
  renderDeviceReview();
}

function renderZigbeeConnection() {
  const setup = state.setup;
  const container = $("#deviceConnectionFields");
  if (!container) return;
  const v = setup.values || {};
  container.innerHTML = `
    <label><span>MQTT-host</span><input type="text" id="zigbeeHost" value="${esc(v.host || "core-mosquitto")}" placeholder="core-mosquitto"></label>
    <label><span>MQTT-poort</span><input type="number" id="zigbeePort" value="${esc(v.port || 1883)}"></label>
    <label><span>MQTT-gebruiker</span><input type="text" id="zigbeeUser" value="${esc(v.username || "")}" autocomplete="off"></label>
    <label><span>MQTT-wachtwoord</span><input type="password" id="zigbeePassword" value="${esc(v.password || "")}" autocomplete="off"></label>
    <label class="check-line"><input type="checkbox" id="zigbeeTls" ${v.tls ? "checked" : ""}><span>TLS gebruiken</span></label>
    <label><span>Basis-topic</span><input type="text" id="zigbeeBaseTopic" value="${esc(v.base_topic || "zigbee2mqtt")}"></label>
    <label><span>Zigbee2MQTT friendly name</span><input type="text" id="zigbeeFriendly" value="${esc(v.friendly_name || "")}" placeholder="bijv. wasmachine_plug"></label>
    <label><span>Rol</span><select id="zigbeeRole">
      <option value="plug" ${v.role !== "switch" && v.role !== "meter" ? "selected" : ""}>Slimme stekker (meten + schakelen)</option>
      <option value="switch" ${v.role === "switch" ? "selected" : ""}>Schakelaar (schakelen)</option>
      <option value="meter" ${v.role === "meter" ? "selected" : ""}>Energiemeter (alleen meten)</option>
    </select></label>
    <label><span>State-veld</span><input type="text" id="zigbeeStateField" value="${esc(v.state_field || "state")}"></label>
    <label><span>Vermogensveld</span><input type="text" id="zigbeePowerField" value="${esc(v.power_field || "power")}"></label>
    <label><span>Energieveld (kWh)</span><input type="text" id="zigbeeEnergyField" value="${esc(v.energy_field || "energy")}"></label>
    <p class="muted small wide">De broker is meestal <strong>core-mosquitto</strong> als Zigbee2MQTT als Home Assistant-add-on draait. De friendly name is de naam boven het apparaat in Zigbee2MQTT.</p>
  `;
}

function renderDeviceConnection() {
  const setup = state.setup;
  const container = $("#deviceConnectionFields");
  if (!container || !setup.plugin) return;
  const plugin = setup.plugin;
  if (plugin.id === "zigbee2mqtt") {
    renderZigbeeConnection();
    return;
  }
  if (plugin.setup?.mode === "discover") {
    renderAccountConnection(plugin);
    return;
  }
  const transports = plugin.transports || [];
  if (!setup.transport && transports.length) setup.transport = transports[0].id;
  const isHomeWizard = plugin.id === "homewizard_p1";
  const isRaedian = plugin.id === "raedian";
  const isAlfen = plugin.id === "alfen";
  const isDeye = plugin.id === "deye";
  const isMarstek = plugin.id === "marstek";
  const isSolis = plugin.id === "solis";
  const isMarstekRtu = isMarstek && setup.transport === "modbus_rtu";
  const isSolisRtu = isSolis && setup.transport === "modbus_rtu";
  const symmetricalThreePhase = isDeye || (isSolis && Number(setup.preview?.phases) === 3);
  const phaseLabel = isMarstek ? "Fase (1/2/3)" : "Fase (alleen 1-fase)";
  const phaseZeroLabel = isMarstek ? "Onbekend / niet gekozen" : "3-fase / symmetrisch";
  const isSolarman = isDeye && setup.transport === "solarman_v5";
  const isSerial = (isRaedian && setup.transport === "rs485") || isMarstekRtu || isSolisRtu;
  const transportOptions = transports.map((item) => `<option value="${esc(item.id)}" ${item.id === setup.transport ? "selected" : ""}>${esc(item.label || item.id)}</option>`).join("");
  const port = setup.values.port || (transports.find((item) => item.id === setup.transport)?.default_port ?? 502);
  container.innerHTML = `
    ${!isSerial ? `<label><span>IP-adres / host</span><input type="text" id="deviceHost" value="${esc(setup.values.host || "")}" placeholder="192.168.1.50"></label>` : ""}
    ${transports.length ? `<label><span>Verbinding</span><select id="deviceTransport">${transportOptions}</select></label>` : ""}
    ${!isSerial ? `<label><span>Poort</span><input type="number" id="devicePort" value="${esc(port)}"></label>` : ""}
    ${isSerial ? `<label><span>Seriële poort</span><input type="text" id="deviceSerialPort" value="${esc(setup.values.device || "/dev/ttyUSB0")}" placeholder="/dev/ttyUSB0"></label><label><span>Baudrate</span><input type="number" id="deviceBaudrate" value="${esc(setup.values.baudrate || 9600)}"></label>` : ""}
    ${(isRaedian || isAlfen || isDeye || isMarstek || isSolis) ? `<label><span>Unit ID</span><input type="number" id="deviceUnit" value="${esc(setup.values.unit_id || 1)}"></label>` : ""}
    ${isRaedian ? `<label class="check-line"><input type="checkbox" id="deviceRaedianMid" ${setup.values.mid_meter !== false ? "checked" : ""}><span>MID-gecertificeerde meter (0x801E)</span></label>` : ""}
    ${isHomeWizard ? `<label><span>API-versie</span><select id="deviceApiVersion"><option value="1" ${setup.values.api_version === "1" ? "selected" : ""}>v1 · lokaal, geen token</option><option value="2" ${setup.values.api_version !== "1" ? "selected" : ""}>v2 · HTTPS + token</option></select></label>
    <label><span>API-token (v2)</span><input type="password" id="deviceToken" value="${esc(setup.values.token || "")}"></label>` : ""}
    ${(isDeye || isMarstek) ? `
      ${isSolarman ? `<label><span>Solarman loggerserie</span><input type="number" id="deviceLoggerSerial" value="${esc(setup.values.logger_serial || 0)}" placeholder="Staat op de dongle"></label>` : ""}
      <div class="device-deye-specs">
        <label><span>Batterijcapaciteit (kWh)</span><input type="number" step="0.1" id="deviceBatteryKwh" value="${esc(setup.values.battery_capacity_kwh ?? "")}" placeholder="Bijv. 5.12"></label>
        <label><span>Max. laadvermogen (W)</span><input type="number" step="100" id="deviceBatteryChargeW" value="${esc(setup.values.battery_max_charge_w ?? "")}" placeholder="Bijv. 2500"></label>
        <label><span>Max. ontlaadvermogen (W)</span><input type="number" step="100" id="deviceBatteryDischargeW" value="${esc(setup.values.battery_max_discharge_w ?? "")}" placeholder="Bijv. 2500"></label>
        <label><span>Min. SOC (%)</span><input type="number" step="1" id="deviceBatteryMinSoc" value="${esc(setup.values.battery_min_soc_pct ?? "")}" placeholder="Bijv. 10"></label>
        <label><span>Max. SOC (%)</span><input type="number" step="1" id="deviceBatteryMaxSoc" value="${esc(setup.values.battery_max_soc_pct ?? "")}" placeholder="Bijv. 100"></label>
        <label><span>Reserve-SOC (%)</span><input type="number" step="1" id="deviceBatteryReserveSoc" value="${esc(setup.values.battery_reserve_soc_pct ?? "")}" placeholder="Bijv. 10"></label>
        ${symmetricalThreePhase ? `<label><span>Fase</span><input type="text" value="3-fase (symmetrisch)" disabled></label>` : `<label><span>${phaseLabel}</span><select id="devicePhase">
          <option value="0" ${!setup.values.phase ? "selected" : ""}>${phaseZeroLabel}</option>
          <option value="1" ${Number(setup.values.phase) === 1 ? "selected" : ""}>L1</option>
          <option value="2" ${Number(setup.values.phase) === 2 ? "selected" : ""}>L2</option>
          <option value="3" ${Number(setup.values.phase) === 3 ? "selected" : ""}>L3</option>
        </select></label>`}
      </div>
      ${isDeye ? `
      <p class="muted small wide">Deye 3-fase omvormer: de batterij wordt symmetrisch over de fasen verdeeld; een fasekeuze is niet nodig.</p>
      <label class="check-line"><input type="checkbox" id="deviceDeyeCt" ${setup.values.ct_as_grid_meter ? "checked" : ""}><span>Deye-CT als netmeter (alleen als de CT op de hoofdvoeding zit)</span></label>
      <label class="check-line"><input type="checkbox" id="deviceDeyeControl" ${setup.values.control_enabled ? "checked" : ""}><span>Batterijbesturing via Remote Mode (standaard uit)</span></label>
      <p class="muted small">Verwijder de WiFi-dongle wanneer je de bekabelde Modbus TCP-route gebruikt. Bij Solarman V5 is de dongle de transportlaag; zet dan de cloud uit.</p>
      ` : ""}
      ${isSolis ? `
      <label class="check-line"><input type="checkbox" id="deviceSolisCt" ${setup.values.ct_as_grid_meter ? "checked" : ""}><span>Solis AC-gridpoort als netmeter (alleen als de Solis de hoofdvoeding meet)</span></label>
      <label class="check-line"><input type="checkbox" id="deviceSolisControl" ${setup.values.control_enabled ? "checked" : ""}><span>Batterijbesturing via Remote Mode (standaard uit)</span></label>
      <label><span>Remote-modus</span><select id="deviceSolisRemoteMode">
        <option value="auto" ${setup.values.remote_mode !== "legacy" && setup.values.remote_mode !== "dispatch" ? "selected" : ""}>Auto — moderne Remote Dispatch (34502)</option>
        <option value="dispatch" ${setup.values.remote_mode === "dispatch" ? "selected" : ""}>Alleen moderne Remote Dispatch</option>
        <option value="legacy" ${setup.values.remote_mode === "legacy" ? "selected" : ""}>Legacy RC (experimenteel, oude S5)</option>
      </select></label>
      <p class="muted small">TCP kan via de S2-WL-ST-stick (firmware ≥ 100101B4); RS485 is robuuster voor continue sturing. De stick kan zijn cloudverbinding verliezen tijdens Modbus TCP.</p>
      ` : ""}
      ${isMarstek ? `
      <label><span>Netaansluiting regelen</span><select id="deviceGridControl">
        <option value="hems" ${setup.values.grid_control !== "marstek_ct" && setup.values.grid_control !== "hybrid" ? "selected" : ""}>HEMS-P1 (aanbevolen)</option>
        <option value="marstek_ct" ${setup.values.grid_control === "marstek_ct" ? "selected" : ""}>Marstek-CT (alleen lezen/terugval)</option>
        <option value="hybrid" ${setup.values.grid_control === "hybrid" ? "selected" : ""}>Hybride (experimenteel)</option>
      </select></label>
      <label><span>Terugval bij wegvallen HEMS</span><select id="deviceOnControlLoss">
        <option value="idle" ${setup.values.on_control_loss !== "auto_ct" && setup.values.on_control_loss !== "last_setpoint" ? "selected" : ""}>0 W / passief (veilig)</option>
        <option value="auto_ct" ${setup.values.on_control_loss === "auto_ct" ? "selected" : ""}>Auto / Marstek-CT</option>
        <option value="last_setpoint" ${setup.values.on_control_loss === "last_setpoint" ? "selected" : ""}>Laatste setpoint (Modbus)</option>
      </select></label>
      <label class="check-line"><input type="checkbox" id="deviceMarstekControl" ${setup.values.control_enabled ? "checked" : ""}><span>Batterijbesturing via HEMS (aanbevolen)</span></label>
      <p class="muted small">De HEMS-P1-lus is leidend; de interne Marstek-CT is optioneel. Eén adapter per fysieke unit; voeg elke unit apart toe.</p>
      ` : ""}
    ` : ""}
  `;
  $("#deviceTransport")?.addEventListener("change", () => {
    setup.transport = $("#deviceTransport").value;
    const selectedTransport = transports.find((item) => item.id === setup.transport);
    setup.values.port = selectedTransport?.default_port ?? setup.values.port;
    renderDeviceConnection();
  });
  $("#deviceApiVersion")?.addEventListener("change", () => {
    setup.values.api_version = $("#deviceApiVersion").value;
    setup.values.port = setup.values.api_version === "1" ? 80 : 443;
    renderDeviceConnection();
  });
  $("#deviceRaedianMid")?.addEventListener("change", (event) => {
    setup.values.mid_meter = Boolean(event.target.checked);
  });
}

function pluginSetupOptions(setup, values, includeSecrets = false) {
  const options = {};
  if (setup.plugin?.id === "homeassistant") {
    setup.values.asset_kind = $("#haAssetKind")?.value || setup.values.asset_kind || "smart_plug";
  }
  if (["ha_entity", "homeassistant"].includes(setup.plugin?.id)) {
    const mapping = { ...(setup.values.mapping || setup.values.discovered?.entities || {}) };
    $$("[data-ha-entity-map]").forEach((input) => { mapping[input.dataset.haEntityMap] = input.value || ""; });
    setup.values.mapping = mapping;
    if (setup.values.discovered) {
      setup.values.discovered.entities = mapping;
      setup.values.discovered.services = haServicesFor(mapping);
    }
  }
  (setup.plugin?.setup?.fields || []).forEach((field) => {
    if (field.secret && !includeSecrets) return;
    if (values[field.key] !== undefined && values[field.key] !== null) options[field.key] = values[field.key];
  });
  if (setup.plugin?.id === "raedian") {
    options.mid_meter = values.mid_meter !== false;
  }
  if (values.device_id) options.device_id = values.device_id;
  if (values.discovered) Object.assign(options, values.discovered);
  return { ...options, ...deyeSetupOptions(setup, values), ...marstekSetupOptions(setup, values), ...solisSetupOptions(setup, values), ...zigbeeSetupOptions(setup, values), ...haEntitySetupOptions(setup, values), ...homeAssistantSetupOptions(setup, values) };
}

function renderPreviewResult(result) {
  const setup = state.setup;
  const box = $("#devicePreview");
  if (!box) return;
  const valuesHtml = Object.entries(result.values || {}).map(([key, value]) =>
    `<div><strong>${esc(num(value, 2))}</strong><span>${esc(key)}</span></div>`
  ).join("");
  const note = result.message ? `<p class="muted small">${esc(result.message)}</p>` : "";
  box.innerHTML = `<strong>Verbinding OK · ${esc(result.model || setup.model)}</strong>${note}<div class="preview-values">${valuesHtml}</div>`;
}

const HA_MAPPING_FIELDS = {
  smart_plug: [
    { key: "plug_power", label: "Vermogensmeting (W)", filter: "power" },
    { key: "plug_energy", label: "Energiemeting (kWh)", filter: "energy" },
    { key: "plug_switch", label: "Schakelaar", filter: "switch" },
  ],
  grid_meter: [
    { key: "power", label: "Vermogensmeting (W)", filter: "power" },
    { key: "import_energy", label: "Importenergie (kWh)", filter: "energy" },
    { key: "export_energy", label: "Exportenergie (kWh)", filter: "energy" },
  ],
};

const HA_MAPPING_FILTERS = {
  power: (entity) => entity.device_class === "power" || ["w", "kw"].includes(String(entity.unit || "").toLowerCase()),
  energy: (entity) => entity.device_class === "energy" || ["kwh", "wh"].includes(String(entity.unit || "").toLowerCase()),
  switch: (entity) => ["switch", "light", "input_boolean", "fan"].includes(String(entity.entity_id || "").split(".", 1)[0]),
};

function haMappingFields(preview) {
  return HA_MAPPING_FIELDS[preview?.asset_kind || "smart_plug"] || [];
}

function haServicesFor(mapping) {
  const switchEntity = mapping?.plug_switch || "";
  if (!switchEntity) return {};
  const domain = switchEntity.split(".", 1)[0];
  return {
    plug_turn_on: { domain, service: "turn_on", entity_id: switchEntity },
    plug_turn_off: { domain, service: "turn_off", entity_id: switchEntity },
  };
}

function renderHaEntityMapping(preview) {
  const setup = state.setup;
  const choices = preview.choices || [];
  const fields = haMappingFields(preview);
  if (!fields.length) return "";
  const currentMapping = setup.values.mapping || preview.mapping || {};
  const select = (field) => {
    const current = currentMapping[field.key] || "";
    const filter = HA_MAPPING_FILTERS[field.filter] || (() => true);
    const options = choices.filter(filter).map((entity) => `<option value="${esc(entity.entity_id)}" ${entity.entity_id === current ? "selected" : ""}>${esc(entity.name)} · ${esc(entity.entity_id)}${entity.unit ? ` · ${esc(entity.unit)}` : ""}</option>`).join("");
    return `<label><span>${esc(field.label)}</span><select data-ha-entity-map="${field.key}"><option value="">— niet gebruiken —</option>${options}</select></label>`;
  };
  return `<div class="wide form-grid ha-entity-mapping">
    <p class="muted small wide">Automatisch voorgesteld op basis van eenheid en naam. Controleer en pas aan waar nodig; HEMS gebruikt deze koppeling voor metingen en sturing.</p>
    ${fields.map(select).join("")}
  </div>`;
}

function renderAccountConnection(plugin) {
  const setup = state.setup;
  const container = $("#deviceConnectionFields");
  if (!container) return;
  const fields = plugin.setup?.fields || [];
  const reuseHa = Boolean(setup.values.ha_reused && setup.values.url && setup.values.token);
  const visibleFields = reuseHa
    ? fields.filter((field) => !["url", "token", "verify_tls"].includes(field.key))
    : fields;
  const inputs = visibleFields.map((field) => {
    const key = esc(field.key);
    const value = setup.values[field.key] ?? field.default ?? "";
    const type = field.type === "password" ? "password" : field.type === "number" ? "number" : "text";
    const placeholder = field.secret && setup.values.logged_in
      ? "laat leeg om het bestaande token te houden"
      : (field.placeholder || "");
    const minimum = type === "number" && field.minimum !== undefined ? `min="${esc(field.minimum)}"` : "";
    return `<label><span>${esc(field.label)}${field.required ? " *" : ""}</span><input type="${type}" id="deviceField-${key}" value="${esc(value)}" placeholder="${esc(placeholder)}" ${minimum} autocomplete="off"></label>
      ${field.help ? `<p class="muted small wide">${esc(field.help)}</p>` : ""}`;
  }).join("");

  const devices = setup.devices || [];
  const deviceList = devices.length
    ? `<div class="wide pump-list"><span class="field-label">${esc(plugin.setup?.selection?.label || "Kies de integratie")}</span>${devices.map((device) => `
        <label class="check-line pump-option">
          <input type="radio" name="deviceSetupTarget" value="${esc(device.id)}" ${setup.values.device_id === device.id ? "checked" : ""}>
          <span><strong>${esc(device.name || device.platform)}</strong> · ${esc(device.manufacturer || device.platform)} ${esc(device.model || "")} · ${esc(device.entity_count)} entiteiten</span>
        </label>`).join("")}</div>`
    : "";

  const mapped = setup.preview?.mapped
    ? `<p class="muted small wide">${esc(setup.preview.message || "")}${setup.preview.unmapped?.length ? ` · niet gebruikt: ${esc(setup.preview.unmapped.slice(0, 6).join(", "))}` : ""}</p>`
    : "";
  const mappingAllowed = plugin.id === "ha_entity"
    || (plugin.id === "homeassistant" && setup.mappingEditable !== false);
  const haMapping = mappingAllowed && setup.preview?.choices
    ? renderHaEntityMapping(setup.preview)
    : "";
  const haKind = plugin.id === "homeassistant" && setup.appendAdapterId
    ? `<label><span>Apparaattype</span><select id="haAssetKind">
        <option value="smart_plug" ${setup.values.asset_kind !== "heat_pump" && setup.values.asset_kind !== "ev_charger" && setup.values.asset_kind !== "grid_meter" ? "selected" : ""}>Slimme stekker</option>
        <option value="heat_pump" ${setup.values.asset_kind === "heat_pump" ? "selected" : ""}>Warmtepomp</option>
        <option value="ev_charger" ${setup.values.asset_kind === "ev_charger" ? "selected" : ""}>EV-lader</option>
        <option value="grid_meter" ${setup.values.asset_kind === "grid_meter" ? "selected" : ""}>Energiemeter</option>
      </select></label>`
    : "";
  const phaseRelevant = ["heat_pump", "smart_plug", "ev_charger", "battery", "hybrid_inverter"].some(
    (category) => (plugin.categories || []).includes(category) || setup.category === category
  );
  const phaseField = phaseRelevant
    ? `<label><span>Aansluitfase</span><select id="setupPhase">
        <option value="" ${!setup.values.phase ? "selected" : ""}>3-fase (symmetrisch)</option>
        <option value="1" ${setup.values.phase === 1 ? "selected" : ""}>1-fase · L1</option>
        <option value="2" ${setup.values.phase === 2 ? "selected" : ""}>1-fase · L2</option>
        <option value="3" ${setup.values.phase === 3 ? "selected" : ""}>1-fase · L3</option>
      </select></label>
      <p class="muted small wide">Voor een 1-fase-apparaat: op welke fase is het aangesloten? Dan kan de DLB per fase sturen en blijft de rest van het huis ongemoeid.</p>`
    : "";

  container.innerHTML = `
    ${plugin.id === "weheat" ? `<p class="muted small wide"><strong>Weheat kan alleen via Home Assistant.</strong> De wizard gebruikt de officiële Weheat-integratie en toont daarna alleen Weheat-apparaten.</p>` : ""}
    ${inputs}
    ${haKind}
    ${phaseField}
    <div class="wide account-action">
      <button class="secondary-btn" type="button" id="deviceDiscoverBtn">${esc(plugin.setup?.action?.label || "Integraties ophalen")}</button>
      <span class="muted small" id="deviceLoginState">${setup.values.device_id ? "Kies indien nodig een andere integratie." : "Nog niet opgehaald."}</span>
    </div>
    ${reuseHa ? `<p class="muted small wide">Home Assistant-verbinding uit Koppelingen wordt gebruikt${setup.values.url ? ` (${esc(setup.values.url)})` : ""}; je hoeft geen URL of token opnieuw in te vullen.</p>` : ""}
    ${deviceList}
    ${mapped}
    ${haMapping}
    <p class="muted small wide">${plugin.id === "ha_entity" ? "Kies het apparaat en daarna de juiste entiteiten voor vermogen, energie en schakelaar." : "Weheat wordt via de officiële Home Assistant-integratie gelezen. De app zoekt de entiteiten zelf op; je hoeft geen entity-ID's te typen."}</p>
  `;
  $("#deviceDiscoverBtn")?.addEventListener("click", () => runSetupDiscovery());
  $("#setupPhase")?.addEventListener("change", (event) => {
    setup.values.phase = event.target.value ? Number(event.target.value) : null;
  });
  $("#haAssetKind")?.addEventListener("change", (event) => {
    setup.values.asset_kind = event.target.value;
    setup.values.mapping = {};
    setup.preview = null;
    setup.values.discovered = null;
    runSetupDiscovery();
  });
  $$('input[name="deviceSetupTarget"]').forEach((input) => input.addEventListener("change", () => {
    setup.values.device_id = input.value;
    setup.values.mapping = {};
    setup.values.discovered = null;
    setup.preview = null;
    runSetupDiscovery();
  }));
}

async function runSetupDiscovery(options = {}) {
  const setup = state.setup;
  const silent = Boolean(options.silent);
  const preserveMapping = options.preserveMapping !== false;
  const values = collectDeviceConnection();
  const box = $("#devicePreview");
  if (!values.url) {
    if (!silent) toast("Vul de Home Assistant-URL in.", "err");
    return;
  }
  if (!values.token && !setup.values.logged_in) {
    if (!silent) toast("Vul een langlevend toegangstoken in.", "err");
    return;
  }
  const button = $("#deviceDiscoverBtn");
  if (button) button.disabled = true;
  if (box) box.innerHTML = `<p class="muted">Home Assistant uitlezen…</p>`;
  try {
    const previousMapping = preserveMapping ? { ...(setup.values.mapping || {}) } : {};
    const result = await api("setup/preview", {
      method: "POST",
      body: { plugin_id: setup.plugin.id, options: pluginSetupOptions(setup, values) },
    });
    if (!result.ok) {
      if (box) box.innerHTML = `<p class="muted">${esc(result.message || "Uitlezen mislukt.")}</p>`;
      if (!silent) toast(result.message || "Uitlezen mislukt.", "err", 9000);
      return;
    }
    if (result.devices) {
      setup.devices = result.devices;
      setup.preview = null;
      setup.values.discovered = null;
      renderDeviceConnection();
      if (box) box.innerHTML = `<p class="muted">${esc(result.message || "Kies een integratie.")}</p>`;
      return;
    }
    setup.preview = result;
    setup.values.device_id = result.device_id || setup.values.device_id;
    setup.values.logged_in = true;
    if (result.mapping || Object.keys(previousMapping).length) {
      const mapping = { ...(result.mapping || {}) };
      for (const [key, value] of Object.entries(previousMapping)) {
        if (value) mapping[key] = value;
      }
      setup.values.mapping = mapping;
    }
    if (result.options) {
      setup.values.discovered = { ...result.options };
      if (setup.values.mapping) {
        setup.values.discovered.entities = { ...setup.values.mapping };
        setup.values.discovered.services = haServicesFor(setup.values.mapping);
      }
    }
    const tokenField = $("#deviceField-token");
    if (tokenField) tokenField.value = "";
    renderDeviceConnection();
    renderDeviceReview();
    renderPreviewResult(result);
    if (!silent) toast(result.message || "Integratie herkend.", "ok", 7000);
  } catch (error) {
    if (box) box.innerHTML = `<p class="muted">${esc(error.message)}</p>`;
  } finally {
    if (button) button.disabled = false;
  }
}

function optionalDeviceNumber(selector) {
  const raw = $(selector)?.value;
  if (raw === undefined || raw === "") return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

function collectDeviceConnection() {
  const setup = state.setup;
  setup.values = {
    ...setup.values,
    host: $("#deviceHost")?.value?.trim() || "",
    port: Number($("#devicePort")?.value || 0),
    transport: $("#deviceTransport")?.value || setup.transport || "",
    unit_id: Number($("#deviceUnit")?.value || 1),
    device: $("#deviceSerialPort")?.value?.trim() || setup.values.device || "",
    baudrate: Number($("#deviceBaudrate")?.value || setup.values.baudrate || 9600),
    parity: setup.values.parity || "N",
    stopbits: setup.values.stopbits || 1,
    api_version: $("#deviceApiVersion")?.value || setup.values.api_version || "2",
    token: $("#deviceToken") ? $("#deviceToken").value.trim() : (setup.values.token || ""),
    enabled: setup.values.enabled !== false,
  };
  if (setup.plugin?.id === "deye") {
    setup.values.logger_serial = Number($("#deviceLoggerSerial")?.value || 0);
    setup.values.ct_as_grid_meter = Boolean($("#deviceDeyeCt")?.checked);
    setup.values.control_enabled = Boolean($("#deviceDeyeControl")?.checked);
    setup.values.battery_capacity_kwh = optionalDeviceNumber("#deviceBatteryKwh");
    setup.values.battery_max_charge_w = optionalDeviceNumber("#deviceBatteryChargeW");
    setup.values.battery_max_discharge_w = optionalDeviceNumber("#deviceBatteryDischargeW");
    setup.values.battery_min_soc_pct = optionalDeviceNumber("#deviceBatteryMinSoc");
    setup.values.battery_max_soc_pct = optionalDeviceNumber("#deviceBatteryMaxSoc");
    setup.values.battery_reserve_soc_pct = optionalDeviceNumber("#deviceBatteryReserveSoc");
    setup.values.phase = Number($("#devicePhase")?.value || 0);
  }
  if (setup.plugin?.id === "zigbee2mqtt") {
    setup.values.host = $("#zigbeeHost")?.value?.trim() || setup.values.host || "";
    setup.values.port = Number($("#zigbeePort")?.value || 1883);
    setup.values.username = $("#zigbeeUser")?.value?.trim() || "";
    setup.values.password = $("#zigbeePassword")?.value || "";
    setup.values.tls = Boolean($("#zigbeeTls")?.checked);
    setup.values.base_topic = $("#zigbeeBaseTopic")?.value?.trim() || "zigbee2mqtt";
    setup.values.friendly_name = $("#zigbeeFriendly")?.value?.trim() || "";
    setup.values.role = $("#zigbeeRole")?.value || "plug";
    setup.values.state_field = $("#zigbeeStateField")?.value?.trim() || "state";
    setup.values.power_field = $("#zigbeePowerField")?.value?.trim() || "power";
    setup.values.energy_field = $("#zigbeeEnergyField")?.value?.trim() || "energy";
  }
  if (setup.plugin?.id === "solis") {
    setup.values.ct_as_grid_meter = Boolean($("#deviceSolisCt")?.checked);
    setup.values.control_enabled = Boolean($("#deviceSolisControl")?.checked);
    setup.values.remote_mode = $("#deviceSolisRemoteMode")?.value || "auto";
    setup.values.battery_capacity_kwh = optionalDeviceNumber("#deviceBatteryKwh");
    setup.values.battery_max_charge_w = optionalDeviceNumber("#deviceBatteryChargeW");
    setup.values.battery_max_discharge_w = optionalDeviceNumber("#deviceBatteryDischargeW");
    setup.values.battery_min_soc_pct = optionalDeviceNumber("#deviceBatteryMinSoc");
    setup.values.battery_max_soc_pct = optionalDeviceNumber("#deviceBatteryMaxSoc");
    setup.values.battery_reserve_soc_pct = optionalDeviceNumber("#deviceBatteryReserveSoc");
    setup.values.phase = Number($("#devicePhase")?.value || 0);
  }
  if (setup.plugin?.id === "marstek") {
    setup.values.phase = Number($("#devicePhase")?.value || 0);
    setup.values.control_enabled = Boolean($("#deviceMarstekControl")?.checked);
    setup.values.grid_control = $("#deviceGridControl")?.value || "hems";
    setup.values.on_control_loss = $("#deviceOnControlLoss")?.value || "idle";
    setup.values.battery_capacity_kwh = optionalDeviceNumber("#deviceBatteryKwh");
    setup.values.battery_max_charge_w = optionalDeviceNumber("#deviceBatteryChargeW");
    setup.values.battery_max_discharge_w = optionalDeviceNumber("#deviceBatteryDischargeW");
    setup.values.battery_min_soc_pct = optionalDeviceNumber("#deviceBatteryMinSoc");
    setup.values.battery_max_soc_pct = optionalDeviceNumber("#deviceBatteryMaxSoc");
    setup.values.battery_reserve_soc_pct = optionalDeviceNumber("#deviceBatteryReserveSoc");
  }
  if (setup.plugin?.id === "homeassistant") {
    setup.values.asset_kind = $("#haAssetKind")?.value || setup.values.asset_kind || "smart_plug";
  }
  if (["ha_entity", "homeassistant"].includes(setup.plugin?.id)) {
    const mapping = { ...(setup.values.mapping || setup.values.discovered?.entities || {}) };
    $$("[data-ha-entity-map]").forEach((input) => { mapping[input.dataset.haEntityMap] = input.value || ""; });
    setup.values.mapping = mapping;
    if (setup.values.discovered) {
      setup.values.discovered.entities = mapping;
      setup.values.discovered.services = haServicesFor(mapping);
    }
  }
  (setup.plugin?.setup?.fields || []).forEach((field) => {
    const input = $(`#deviceField-${field.key}`);
    if (!input) return;
    const raw = input.value;
    setup.values[field.key] = field.type === "number"
      ? (raw === "" ? (field.default ?? null) : Number(raw))
      : raw.trim();
  });
  const checkedTarget = document.querySelector('input[name="deviceSetupTarget"]:checked');
  if (checkedTarget) setup.values.device_id = checkedTarget.value;
  return setup.values;
}

function deyeSetupOptions(setup, values) {
  if (setup.plugin?.id !== "deye") return {};
  return {
    profile: setup.model || "auto",
    logger_serial: Number(values.logger_serial || 0),
    ct_as_grid_meter: Boolean(values.ct_as_grid_meter),
    battery_capacity_kwh: values.battery_capacity_kwh,
    battery_max_charge_w: values.battery_max_charge_w,
    battery_max_discharge_w: values.battery_max_discharge_w,
    battery_min_soc_pct: values.battery_min_soc_pct,
    battery_max_soc_pct: values.battery_max_soc_pct,
    battery_reserve_soc_pct: values.battery_reserve_soc_pct,
    control_enabled: Boolean(values.control_enabled),
    watchdog_s: 120,
    interval_s: 5,
  };
}

function homeAssistantSetupOptions(setup, values) {
  if (setup.plugin?.id !== "homeassistant") return {};
  const entities = values.mapping || values.discovered?.entities || {};
  return {
    url: values.url,
    token: values.token,
    device_id: values.device_id,
    asset_kind: values.asset_kind || (setup.category || "smart_plug").split(",")[0],
    device_name: values.discovered?.device_name || "",
    manufacturer: values.discovered?.manufacturer || "",
    model: values.discovered?.model || "",
    entities,
    services: values.discovered?.services || haServicesFor(entities),
  };
}

function haEntitySetupOptions(setup, values) {
  if (setup.plugin?.id !== "ha_entity") return {};
  return {
    url: values.url,
    token: values.token,
    device_id: values.device_id,
    device_name: values.discovered?.device_name || "",
    manufacturer: values.discovered?.manufacturer || "",
    model: values.discovered?.model || "",
    entities: values.mapping || values.discovered?.entities || {},
    services: values.discovered?.services || {},
  };
}

function zigbeeSetupOptions(setup, values) {
  if (setup.plugin?.id !== "zigbee2mqtt") return {};
  return {
    host: values.host,
    port: values.port,
    username: values.username,
    password: values.password,
    tls: Boolean(values.tls),
    base_topic: values.base_topic || "zigbee2mqtt",
    friendly_name: values.friendly_name,
    role: values.role || "plug",
    state_field: values.state_field || "state",
    power_field: values.power_field || "power",
    energy_field: values.energy_field || "energy",
    stale_after_s: 300,
  };
}

function solisSetupOptions(setup, values) {
  if (setup.plugin?.id !== "solis") return {};
  return {
    profile: setup.model || "auto",
    remote_mode: values.remote_mode || "auto",
    ct_as_grid_meter: Boolean(values.ct_as_grid_meter),
    battery_capacity_kwh: values.battery_capacity_kwh,
    battery_max_charge_w: values.battery_max_charge_w,
    battery_max_discharge_w: values.battery_max_discharge_w,
    battery_min_soc_pct: values.battery_min_soc_pct,
    battery_max_soc_pct: values.battery_max_soc_pct,
    battery_reserve_soc_pct: values.battery_reserve_soc_pct,
    control_enabled: Boolean(values.control_enabled),
    serial_port: values.device || "",
    baudrate: Number(values.baudrate || 9600),
    interval_s: 5,
    timeout_s: 5,
  };
}

function marstekSetupOptions(setup, values) {
  if (setup.plugin?.id !== "marstek") return {};
  return {
    model: setup.model || "auto",
    phase: Number(values.phase || 0),
    control_enabled: values.control_enabled !== false,
    grid_control: values.grid_control || "hems",
    on_control_loss: values.on_control_loss || "idle",
    battery_capacity_kwh: values.battery_capacity_kwh,
    battery_max_charge_w: values.battery_max_charge_w,
    battery_max_discharge_w: values.battery_max_discharge_w,
    battery_min_soc_pct: values.battery_min_soc_pct,
    battery_max_soc_pct: values.battery_max_soc_pct,
    battery_reserve_soc_pct: values.battery_reserve_soc_pct,
    generation: "auto",
    poll_interval_s: 15,
    request_gap_s: 2.5,
  };
}

function assetKindLabel(kind) {
  return ({
    grid_meter: "Slimme meter",
    pv_inverter: "PV-omvormer",
    battery: "Batterij",
    ev_charger: "EV-lader",
    heat_pump: "Warmtepomp",
    smart_plug: "Slim stopcontact",
    baseload: "Vaste last",
  })[kind] || kind || "Apparaat";
}

function renderDeviceReview() {
  const setup = state.setup;
  const container = $("#deviceReview");
  if (!container) return;
  const plugin = setup.plugin;
  const model = (plugin?.models || []).find((item) => item.id === setup.model);
  const categoryLabels = (setup.category || "")
    .split(",")
    .map((id) => setup.categories.find((item) => item.id === id.trim())?.label)
    .filter(Boolean);
  const categoryLabel = categoryLabels.join(" / ") || "—";
  const discover = plugin?.setup?.mode === "discover";
  const assets = setup.proposedAssets || [];
  const namedAssets = assets.map((asset) => ({
    ...asset,
    name: setup.assetNames?.[asset.id] ?? asset.name ?? "",
  }));
  const nameBlock = namedAssets.length
    ? `<div class="wide asset-name-box">
        <span class="field-label">Apparaatnamen</span>
        <div class="asset-name-grid">${namedAssets.map((asset) => `
          <label><span>${esc(assetKindLabel(asset.kind))}</span><input type="text" data-asset-name="${esc(asset.id)}" value="${esc(asset.name)}" placeholder="${esc(assetKindLabel(asset.kind))}"></label>`).join("")}
        </div>
        <p class="muted small">Deze naam verschijnt in het overzicht, het grootboek en de systeemstatus.</p>
      </div>`
    : "";
  container.innerHTML = `
    <div><span>Type</span><strong>${esc(categoryLabel)}</strong></div>
    <div><span>Merk</span><strong>${esc(plugin?.name || "—")}</strong></div>
    <div><span>Model</span><strong>${esc(plugin?.id === "zigbee2mqtt" ? "Zigbee2MQTT-apparaat" : plugin?.setup?.skip_model ? "automatisch (via HA)" : (model?.name || model?.label || model?.model || "—"))}</strong></div>
    <div><span>Verbinding</span><strong>${esc(discover ? "Home Assistant" : (setup.transport || "—"))}</strong></div>
    ${discover
      ? `<div><span>HA-URL</span><strong>${esc(setup.values.url || "—")}</strong></div>
         <div><span>Integratie</span><strong>${esc(setup.values.discovered?.device_name || setup.values.device_id || "—")}</strong></div>
         <div><span>Herkende velden</span><strong>${esc(setup.preview?.mapped ?? "—")}</strong></div>`
      : `<div><span>Host</span><strong>${esc(setup.values.host || "—")}</strong></div>`}
    <div><span>Modus</span><strong>${model?.read_only || discover ? "Alleen lezen" : "Standaard"}</strong></div>
    ${plugin?.id === "deye" ? `
      <div><span>Batterij</span><strong>${setup.values.battery_capacity_kwh ? `${esc(setup.values.battery_capacity_kwh)} kWh` : "—"}</strong></div>
      <div><span>Netmeter</span><strong>${setup.values.ct_as_grid_meter ? "Deye CT" : "P1"}</strong></div>
      <div><span>Besturing</span><strong>${setup.values.control_enabled ? "Remote Mode (beperkt)" : "Alleen lezen"}</strong></div>
    ` : ""}
    ${plugin?.id === "marstek" ? `
      <div><span>Batterij</span><strong>${setup.values.battery_capacity_kwh ? `${esc(setup.values.battery_capacity_kwh)} kWh` : "automatisch"}</strong></div>
      <div><span>Fase</span><strong>${setup.values.phase ? `L${esc(setup.values.phase)}` : "onbekend"}</strong></div>
      <div><span>Netregeling</span><strong>${setup.values.grid_control === "marstek_ct" ? "Marstek-CT" : setup.values.grid_control === "hybrid" ? "Hybride" : "HEMS-P1"}</strong></div>
      <div><span>Besturing</span><strong>${setup.values.control_enabled !== false ? "HEMS setpoints" : "Alleen lezen"}</strong></div>
    ` : ""}
    ${nameBlock}
  `;
  $$("[data-asset-name]", container).forEach((input) => input.addEventListener("input", () => {
    state.setup.assetNames = state.setup.assetNames || {};
    state.setup.assetNames[input.dataset.assetName] = input.value;
  }));
  if (setup.editingAdapterId) {
    container.insertAdjacentHTML("beforeend", `<label class="check-line"><input type="checkbox" id="deviceEnabled" ${setup.values.enabled !== false ? "checked" : ""}><span>Adapter actief</span></label>`);
    $("#deviceEnabled")?.addEventListener("change", () => { state.setup.values.enabled = $("#deviceEnabled").checked; });
  }
}

async function loadSetupAssets() {
  const setup = state.setup;
  if (!setup.plugin) return;
  if (setup.editingAdapterId) {
    const assets = (state.config?.assets || [])
      .filter((asset) => asset.adapter === setup.editingAdapterId)
      .map((asset) => ({ id: asset.id, name: asset.name, kind: asset.kind }));
    setup.proposedAssets = assets;
    const defaults = Object.fromEntries(assets.map((asset) => [asset.id, asset.name]));
    setup.assetNames = { ...defaults, ...(setup.assetNames || {}) };
    renderDeviceReview();
    return;
  }
  const values = collectDeviceConnection();
  try {
    const data = await api("setup/assets", {
      method: "POST",
      body: {
        plugin_id: setup.plugin.id,
        model: setup.model,
        host: values.host,
        port: values.port,
        options: pluginSetupOptions(setup, values),
      },
    });
    const assets = data.assets || [];
    setup.proposedAssets = assets;
    const defaults = Object.fromEntries(assets.map((asset) => [asset.id, asset.name]));
    setup.assetNames = { ...defaults, ...(setup.assetNames || {}) };
    renderDeviceReview();
  } catch (error) {
    console.warn("Apparaatnamen:", error);
  }
}

async function loadDeviceBrands() {
  const setup = state.setup;
  const requestId = (setup.requestId || 0) + 1;
  setup.requestId = requestId;
  setup.loading = true;
  const category = setup.category;
  try {
    const data = await api(`setup/plugins?category=${encodeURIComponent(category)}`);
    if (setup.requestId !== requestId || setup.category !== category) return;
    setup.loading = false;
    state.setup.plugins = (data.plugins || []).slice().sort((a, b) => Number(b.id === "weheat") - Number(a.id === "weheat"));
    if (state.setup.plugins.length === 1) {
      await selectDevicePlugin(state.setup.plugins[0]);
    } else {
      state.setup.step = "brand";
      renderDeviceWizard();
    }
  } catch (error) {
    if (setup.requestId === requestId) {
      setup.loading = false;
      renderDeviceWizard();
    }
    toast(error.message, "err", 6000);
  }
}

async function selectDevicePlugin(plugin) {
  state.setup.plugin = plugin;
  state.setup.mappingEditable = true;
  state.setup.models = plugin.models || [];
  state.setup.model = state.setup.models[0]?.id || "";
  state.setup.transport = plugin.transports?.[0]?.id || "";
  state.setup.pumps = [];
  state.setup.preview = null;
  state.setup.devices = [];
  state.setup.discovered = null;
  state.setup.skipModel = Boolean(plugin.setup?.skip_model);
  state.setup.assetNames = {};
  state.setup.proposedAssets = [];
  const setupDefaults = {};
  if (plugin.setup?.mode === "discover") {
    (plugin.setup.fields || []).forEach((field) => { setupDefaults[field.key] = field.default ?? ""; });
  }
  if (plugin.id === "homeassistant") {
    const categories = String(state.setup.category || "").split(",");
    const preferredKind = ["grid_meter", "ev_charger", "heat_pump", "smart_plug"].find((kind) => categories.includes(kind));
    if (preferredKind) setupDefaults.asset_kind = preferredKind;
  }
  if (plugin.setup?.mode === "discover" && ["ha_entity", "ha_bridge", "weheat", "homeassistant"].includes(plugin.id)) {
    const shared = sharedHaCredentials();
    if (shared.url && shared.token) {
      setupDefaults.url = shared.url;
      setupDefaults.token = shared.token;
      setupDefaults.verify_tls = shared.verify_tls;
      setupDefaults.ha_reused = true;
    } else {
      const existingHa = (state.config?.adapters || []).find((adapter) => (
        ["ha_bridge", "weheat", "ha_entity"].includes(adapter.type)
        && adapter.enabled !== false
        && adapter.options?.url
        && adapter.options?.token
      ));
      if (existingHa) {
        setupDefaults.url = existingHa.options.url;
        setupDefaults.token = existingHa.options.token;
        setupDefaults.ha_reused = true;
      }
    }
  }
  state.setup.values = {
    port: plugin.transports?.[0]?.default_port || 502,
    api_version: "1",
    ...setupDefaults,
    ...(plugin.id === "deye" ? {
      unit_id: 1,
      logger_serial: 0,
      ct_as_grid_meter: false,
      control_enabled: false,
      battery_capacity_kwh: "",
      battery_max_charge_w: "",
      battery_max_discharge_w: "",
      battery_min_soc_pct: "",
      battery_max_soc_pct: "",
      battery_reserve_soc_pct: "",
      phase: 0,
    } : {}),
    ...(plugin.id === "marstek" ? {
      unit_id: 1,
      baudrate: 115200,
      phase: 0,
      control_enabled: true,
      grid_control: "hems",
      on_control_loss: "idle",
      battery_capacity_kwh: "",
      battery_max_charge_w: "",
      battery_max_discharge_w: "",
      battery_min_soc_pct: "",
      battery_max_soc_pct: "",
      battery_reserve_soc_pct: "",
    } : {}),
  };
  state.setup.step = state.setup.skipModel ? "connection" : "model";
  renderDeviceWizard();
  if (plugin.setup?.mode === "discover" && state.setup.values.ha_reused) {
    await runSetupDiscovery();
  }
}

async function openDeviceEdit(adapterId) {
  const adapter = (state.config?.adapters || []).find((item) => item.id === adapterId);
  if (!adapter) return;
  const requestId = (state.setup.requestId || 0) + 1;
  state.setup.requestId = requestId;
  try {
    const data = await api("setup/plugins");
    if (state.setup.requestId !== requestId) return;
    const plugin = (data.plugins || []).find((item) => item.id === adapter.type);
    if (!plugin) { toast("Geen plugin voor deze adapter.", "err"); return; }
    const options = adapter.options || {};
    const models = plugin.models || [];
    const model = adapter.type === "deye"
      ? (options.profile || "auto")
      : adapter.type === "marstek"
        ? (options.model || "auto")
        : (models[0]?.id || "");
    const transports = plugin.transports || [];
    const transport = adapter.type === "homewizard_p1"
      ? (options.api_version === "1" ? "v1" : "v2")
      : (options.transport || transports[0]?.id || "");
    const setupPlugin = plugin.setup?.mode === "discover";
    const shared = sharedHaCredentials();
    const sharedHa = setupPlugin
      && ["ha_entity", "ha_bridge", "weheat", "homeassistant"].includes(adapter.type)
      && shared.url
      && shared.token;
    const defaultPort = setupPlugin
      ? 0
      : (adapter.type === "deye"
        ? (transport === "solarman_v5" ? 8899 : 502)
        : (adapter.type === "homewizard_p1" ? (options.api_version === "1" ? 80 : 443) : 502));
    const assets = (state.config.assets || []).filter((asset) => asset.adapter === adapterId);
    state.setup.editingAdapterId = adapterId;
    state.setup.mappingEditable = adapter.type !== "homeassistant" || assets.length === 1;
    state.setup.loading = false;
    state.setup.appendAdapterId = "";
    state.setup.plugin = plugin;
    state.setup.models = models;
    state.setup.model = model;
    state.setup.category = plugin.categories?.[0] || "hybrid_inverter";
    state.setup.categoryLocked = true;
    openWizardModal($("#deviceWizard"), { eyebrow: "Apparaatconfiguratie", title: "Apparaat wijzigen" });
    state.setup.transport = transport;
    state.setup.pumps = [];
    state.setup.preview = null;
    state.setup.devices = [];
    state.setup.discovered = null;
    state.setup.skipModel = Boolean(plugin.setup?.skip_model);
    state.setup.values = {
      host: options.host || "",
      port: options.port || defaultPort,
      unit_id: options.unit_id || 1,
      device: options.device || "",
      baudrate: options.baudrate || 9600,
      mid_meter: options.mid_meter !== false,
      parity: options.parity || "N",
      stopbits: options.stopbits || 1,
      token: "",
      api_version: options.api_version || "2",
      enabled: adapter.enabled !== false,
      ...(setupPlugin ? {
        url: sharedHa ? shared.url : (options.url || ""),
        token: sharedHa ? shared.token : (options.token || ""),
        ha_reused: Boolean(sharedHa),
        device_id: options.device_id || "",
        asset_kind: options.asset_kind || assets[0]?.kind || "smart_plug",
        mapping: { ...(options.entities || {}) },
        discovered: options.entities ? {
          device_id: options.device_id || "",
          integration: options.integration || "",
          device_name: options.device_name || "",
          manufacturer: options.manufacturer || "",
          model: options.model || "",
          entities: options.entities,
        } : null,
        logged_in: Boolean(options.url && options.entities),
      } : {}),
      ...(adapter.type === "deye" ? {
        logger_serial: options.logger_serial || 0,
        ct_as_grid_meter: Boolean(options.ct_as_grid_meter),
        control_enabled: Boolean(options.control_enabled),
        battery_capacity_kwh: options.battery_capacity_kwh ?? "",
        battery_max_charge_w: options.battery_max_charge_w ?? "",
        battery_max_discharge_w: options.battery_max_discharge_w ?? "",
        battery_min_soc_pct: options.battery_min_soc_pct ?? "",
        battery_max_soc_pct: options.battery_max_soc_pct ?? "",
        battery_reserve_soc_pct: options.battery_reserve_soc_pct ?? "",
        phase: options.phase ?? 0,
      } : {}),
      ...(adapter.type === "ha_entity" ? {
        url: sharedHa ? shared.url : (options.url || ""),
        token: sharedHa ? shared.token : (options.token || ""),
        device_id: options.device_id || "",
        mapping: options.entities || {},
        discovered: {
          device_id: options.device_id || "",
          entities: options.entities || {},
          services: options.services || {},
        },
      } : {}),
      ...(adapter.type === "zigbee2mqtt" ? {
        host: options.host || "",
        port: options.port || 1883,
        username: options.username || "",
        password: options.password || "",
        tls: Boolean(options.tls),
        base_topic: options.base_topic || "zigbee2mqtt",
        friendly_name: options.friendly_name || "",
        role: options.role || "plug",
        state_field: options.state_field || "state",
        power_field: options.power_field || "power",
        energy_field: options.energy_field || "energy",
      } : {}),
      ...(adapter.type === "marstek" ? {
        baudrate: options.baudrate || 115200,
        phase: options.phase ?? 0,
        control_enabled: options.control_enabled !== false,
        grid_control: options.grid_control || "hems",
        on_control_loss: options.on_control_loss || "idle",
        battery_capacity_kwh: options.battery_capacity_kwh ?? "",
        battery_max_charge_w: options.battery_max_charge_w ?? "",
        battery_max_discharge_w: options.battery_max_discharge_w ?? "",
        battery_min_soc_pct: options.battery_min_soc_pct ?? "",
        battery_max_soc_pct: options.battery_max_soc_pct ?? "",
        battery_reserve_soc_pct: options.battery_reserve_soc_pct ?? "",
      } : {}),
    };
    state.setup.assetNames = Object.fromEntries(assets.map((asset) => [asset.id, asset.name]));
    state.setup.step = "connection";
    renderDeviceWizard();
    $("#deviceWizard")?.scrollIntoView({ behavior: "smooth", block: "start" });
    if (
      setupPlugin
      && ["homeassistant", "ha_entity"].includes(adapter.type)
      && state.setup.mappingEditable
      && state.setup.values.device_id
      && state.setup.values.url
      && (state.setup.values.token || state.setup.values.logged_in)
    ) {
      await runSetupDiscovery({ silent: true, preserveMapping: true });
    }
  } catch (error) { toast(error.message, "err", 6000); }
}

async function previewDevice() {
  const setup = state.setup;
  if (setup.plugin?.setup?.mode === "discover") {
    await runSetupDiscovery();
    return;
  }
  const values = collectDeviceConnection();
  const box = $("#devicePreview");
  box.innerHTML = `<p class="muted">Verbinden…</p>`;
  try {
    const result = await api("setup/preview", {
      method: "POST",
      body: {
        plugin_id: setup.plugin.id,
        model: setup.model,
        transport: values.transport,
        host: values.host,
        port: values.port,
        unit_id: values.unit_id,
        device: values.device,
        baudrate: values.baudrate,
        parity: values.parity,
        stopbits: values.stopbits,
        token: values.token,
        api_version: values.api_version,
        options: pluginSetupOptions(setup, values),
      },
    });
    if (!result.ok) {
      box.innerHTML = `<p class="muted">${esc(result.message || "Geen preview beschikbaar.")}</p>`;
      return;
    }
    renderPreviewResult(result);
  } catch (error) { box.innerHTML = `<p class="muted">${esc(error.message)}</p>`; }
}

async function saveDevice() {
  const setup = state.setup;
  const values = collectDeviceConnection();
  const discover = setup.plugin?.setup?.mode === "discover";
  if (discover) {
    if (!values.url) {
      toast("Vul de Home Assistant-URL in.", "err");
      return;
    }
    if (!values.device_id || !values.discovered?.entities) {
      toast("Haal de integraties op en kies een apparaat.", "err", 7000);
      return;
    }
  } else if (["rs485", "modbus_rtu"].includes(values.transport) ? !values.device : !values.host) {
    toast(["rs485", "modbus_rtu"].includes(values.transport) ? "Vul een seriële poort in." : "Vul een IP-adres of host in.", "err");
    return;
  }
  if (setup.plugin?.id === "zigbee2mqtt") {
    setup.values.host = $("#zigbeeHost")?.value?.trim() || setup.values.host || "";
    setup.values.port = Number($("#zigbeePort")?.value || 1883);
    setup.values.username = $("#zigbeeUser")?.value?.trim() || "";
    setup.values.password = $("#zigbeePassword")?.value || "";
    setup.values.tls = Boolean($("#zigbeeTls")?.checked);
    setup.values.base_topic = $("#zigbeeBaseTopic")?.value?.trim() || "zigbee2mqtt";
    setup.values.friendly_name = $("#zigbeeFriendly")?.value?.trim() || "";
    setup.values.role = $("#zigbeeRole")?.value || "plug";
    setup.values.state_field = $("#zigbeeStateField")?.value?.trim() || "state";
    setup.values.power_field = $("#zigbeePowerField")?.value?.trim() || "power";
    setup.values.energy_field = $("#zigbeeEnergyField")?.value?.trim() || "energy";
  }
  if (setup.plugin?.id === "ha_entity") {
    if (!values.device_id) {
      toast("Kies eerst een Home Assistant-apparaat.", "err", 6000);
      return;
    }
    if (!values.mapping?.plug_power && !values.mapping?.plug_switch) {
      toast("Kies minimaal een vermogensmeting of schakelaar.", "err", 6000);
      return;
    }
  }
  if (setup.plugin?.id === "zigbee2mqtt" && (!values.host || !values.friendly_name)) {
    toast("Vul de MQTT-host en de Zigbee2MQTT-naam in.", "err", 6000);
    return;
  }
  if (setup.plugin?.id === "solis") {
    const batteryFields = [
      "battery_capacity_kwh", "battery_max_charge_w", "battery_max_discharge_w",
      "battery_min_soc_pct", "battery_max_soc_pct", "battery_reserve_soc_pct",
    ];
    if (batteryFields.some((key) => values[key] === null || values[key] === undefined)) {
      toast("Vul alle batterijspecificaties in.", "err", 7000);
      return;
    }
    if (values.battery_capacity_kwh <= 0 || values.battery_max_charge_w <= 0 || values.battery_max_discharge_w <= 0) {
      toast("Capaciteit en laad-/ontlaadvermogen moeten groter dan 0 zijn.", "err", 7000);
      return;
    }
    if (!(values.battery_min_soc_pct < values.battery_max_soc_pct)) {
      toast("Min. SOC moet lager zijn dan max. SOC.", "err", 7000);
      return;
    }
    if (values.battery_reserve_soc_pct < values.battery_min_soc_pct || values.battery_reserve_soc_pct > values.battery_max_soc_pct) {
      toast("Reserve-SOC moet tussen min. en max. SOC liggen.", "err", 7000);
      return;
    }
  }
  if (setup.plugin?.id === "deye") {
    if (values.transport === "solarman_v5" && !values.logger_serial) {
      toast("Vul het serienummer van de Solarman-logger in.", "err");
      return;
    }
    const batteryFields = [
      "battery_capacity_kwh",
      "battery_max_charge_w",
      "battery_max_discharge_w",
      "battery_min_soc_pct",
      "battery_max_soc_pct",
      "battery_reserve_soc_pct",
    ];
    if (batteryFields.some((key) => values[key] === null || values[key] === undefined)) {
      toast("Vul alle batterijspecificaties in.", "err", 7000);
      return;
    }
    if (values.battery_capacity_kwh <= 0 || values.battery_max_charge_w <= 0 || values.battery_max_discharge_w <= 0) {
      toast("Capaciteit en laad-/ontlaadvermogen moeten groter dan 0 zijn.", "err", 7000);
      return;
    }
    if (!(values.battery_min_soc_pct < values.battery_max_soc_pct)) {
      toast("Min. SOC moet lager zijn dan max. SOC.", "err", 7000);
      return;
    }
    if (values.battery_reserve_soc_pct < values.battery_min_soc_pct || values.battery_reserve_soc_pct > values.battery_max_soc_pct) {
      toast("Reserve-SOC moet tussen min. en max. SOC liggen.", "err", 7000);
      return;
    }
  }
  const button = $("#deviceSaveBtn");
  if (button) button.disabled = true;
  try {
    if (setup.appendAdapterId) {
      const options = pluginSetupOptions(setup, values);
      const mapping = options.entities || values.discovered?.entities || {};
      if (!Object.values(mapping).some(Boolean)) {
        toast("Geen bruikbare entiteiten gevonden om te koppelen.", "err", 6000);
        return;
      }
      await api(`setup/homeassistant/${encodeURIComponent(setup.appendAdapterId)}/assets`, {
        method: "POST",
        body: {
          device_id: values.device_id || "",
          name: options.device_name || values.discovered?.device_name || "Home Assistant apparaat",
          asset_kind: options.asset_kind || "smart_plug",
          manufacturer: options.manufacturer || "",
          model: options.model || "",
          entities: mapping,
          services: options.services || {},
          phase: setup.values.phase || null,
        },
      });
      toast("Home Assistant-apparaat toegevoegd.", "ok", 6000);
      await loadConfig();
      renderSettings();
      hideWizardModal("deviceWizard");
      state.setup.appendAdapterId = "";
      state.setup.plugin = null;
      state.setup.preview = null;
      state.setup.values = {};
      return;
    }
    const editing = Boolean(setup.editingAdapterId);
    const endpoint = editing ? `setup/devices/${encodeURIComponent(setup.editingAdapterId)}` : "setup/complete";
    const result = await api(endpoint, {
      method: editing ? "PUT" : "POST",
      body: {
        plugin_id: setup.plugin.id,
        model: setup.model,
        transport: values.transport,
        host: values.host,
        port: values.port,
        unit_id: values.unit_id,
        device: values.device,
        baudrate: values.baudrate,
        parity: values.parity,
        stopbits: values.stopbits,
        token: values.token,
        api_version: values.api_version,
        enabled: values.enabled !== false,
        asset_names: state.setup.assetNames || {},
        phase: setup.values.phase || null,
        options: pluginSetupOptions(setup, values),
      },
    });
    toast(editing ? "Apparaat bijgewerkt; de adapter start direct." : `Apparaat toegevoegd als ${result.adapter_id}; de adapter start direct.`, "ok", 7000);
    await loadConfig();
    await loadDiscovery();
    renderSettings();
    state.setup.step = "category";
    state.setup.categoryLocked = false;
    state.setup.plugin = null;
    state.setup.values = {};
    state.setup.pumps = [];
    state.setup.preview = null;
    state.setup.devices = [];
    state.setup.discovered = null;
    state.setup.editingAdapterId = "";
    state.setup.assetNames = {};
    hideWizardModal("deviceWizard");
    renderDeviceWizard();
  } catch (error) { toast(error.message, "err", 7000); }
  finally { if (button) button.disabled = false; }
}

async function loadDiscovery() {
  try {
    const data = await api("discovery");
    state.discovery.devices = data.devices || [];
    state.discovery.scannedAt = data.scanned_at;
    renderDiscovery();
  } catch (error) { console.warn("Discovery:", error); }
}

function renderDiscovery() {
  const container = $("#discoveryResults");
  if (!container) return;
  const devices = state.discovery.devices || [];
  if (!devices.length) {
    container.innerHTML = `<p class="muted">Geen apparaten gevonden. Gebruik “Scan netwerk” of vul een IP-adres in.</p>`;
    return;
  }
  container.innerHTML = devices.map((device) => {
    const key = device.device_id || device.host;
    const requiresPairing = device.auth_required !== false;
    const v1Disabled = device.api_version === "1" && device.metadata?.api_enabled === "0";
    const token = requiresPairing ? (state.discovery.tokens[key] || state.discovery.tokens[device.serial] || "") : "";
    const message = state.discovery.messages[key] || (v1Disabled ? "Zet Lokale API aan in de HomeWizard-app en scan opnieuw." : "");
    return `<div class="discovery-card">
      <div>
        <strong>${esc(device.name || device.product || "Gevonden apparaat")}</strong>
        <span>${esc(device.host)}:${esc(device.port || 443)} · ${esc(device.serial || "serie onbekend")} · API ${esc(device.api_version || "2")} · ${esc(device.metadata?.source || "netwerk")}</span>
        ${message ? `<div class="discovery-message">${esc(message)}</div>` : ""}
      </div>
      <div class="discovery-card-actions">
        ${v1Disabled
          ? `<button class="secondary-btn" type="button" disabled>Lokale API uit</button>`
          : (!requiresPairing || token)
            ? `<button class="primary-btn" type="button" data-discovery-add="${esc(key)}">Voeg toe als slimme meter</button>`
            : `<button class="secondary-btn" type="button" data-discovery-pair="${esc(key)}">Koppel P1-meter</button>`}
      </div>
    </div>`;
  }).join("");
  $$("#discoveryResults [data-discovery-pair]").forEach((button) => {
    button.addEventListener("click", () => pairDiscovered(button.dataset.discoveryPair));
  });
  $$("#discoveryResults [data-discovery-add]").forEach((button) => {
    button.addEventListener("click", () => addDiscovered(button.dataset.discoveryAdd));
  });
}

async function scanDiscovery() {
  const button = $("#discoveryScanBtn");
  const subnet = $("#discoverySubnet")?.value?.trim() || null;
  if (button) { button.disabled = true; button.textContent = "Scannen…"; }
  try {
    const data = await api("discovery/scan", { method: "POST", body: { subnet } });
    state.discovery.devices = data.devices || [];
    state.discovery.scannedAt = data.scanned_at;
    renderDiscovery();
    toast(state.discovery.devices.length ? `${state.discovery.devices.length} apparaat/apparaten gevonden.` : "Geen HomeWizard P1 gevonden.", "ok");
  } catch (error) { toast(error.message, "err", 6000); }
  finally {
    if (button) { button.disabled = false; button.textContent = "Scan netwerk"; }
  }
}

async function pairDiscovered(key) {
  const device = state.discovery.devices.find((item) => String(item.device_id) === String(key) || String(item.serial) === String(key));
  if (!device) return;
  await performPair(device);
}

async function performPair(device) {
  const key = device.device_id || device.host;
  try {
    const result = await api("discovery/pair", {
      method: "POST",
      body: {
        plugin_id: device.plugin_id || "homewizard_p1",
        host: device.host,
        port: device.port || 443,
        serial: device.serial || "",
        product: device.product || "P1 Meter",
        tls_hostname: device.metadata?.tls_hostname || "",
        api_version: device.api_version || "2",
      },
    });
    if (result.status === "paired" && result.token) {
      const pairedDevice = result.device || device;
      const newKey = pairedDevice.device_id || pairedDevice.serial || key;
      state.discovery.tokens[newKey] = result.token;
      state.discovery.tokens[device.serial || key] = result.token;
      state.discovery.messages[key] = "";
      const index = state.discovery.devices.findIndex((item) => (item.device_id || item.host) === key);
      if (index >= 0) state.discovery.devices[index] = { ...device, ...pairedDevice };
      else state.discovery.devices.push(pairedDevice);
      toast("P1-meter gekoppeld. Controleer de gegevens en voeg hem toe.", "ok");
    } else if (result.status === "button_required") {
      state.discovery.messages[key] = result.message || "Druk op de knop van de P1-meter en probeer opnieuw.";
    } else {
      state.discovery.messages[key] = result.message || "Koppelen mislukt.";
      toast(result.message || "Koppelen mislukt.", "err");
    }
    renderDiscovery();
  } catch (error) {
    state.discovery.messages[key] = error.message;
    renderDiscovery();
    toast(error.message, "err", 6000);
  }
}

async function pairManualDevice() {
  const host = $("#discoveryHost")?.value?.trim();
  if (!host) { toast("Vul eerst een IP-adres in.", "err"); return; }
  const apiVersion = $("#discoveryApiVersion")?.value || "2";
  if (apiVersion === "1") {
    const device = {
      plugin_id: "homewizard_p1",
      device_id: host,
      host,
      port: 80,
      name: "HomeWizard P1 (v1)",
      product: "P1 Meter",
      serial: "",
      api_version: "1",
      auth_required: false,
      metadata: { source: "handmatig IP · v1", path: "/api/v1" },
    };
    const index = state.discovery.devices.findIndex((item) => item.host === host);
    if (index >= 0) state.discovery.devices[index] = device;
    else state.discovery.devices.unshift(device);
    renderDiscovery();
    toast("v1-apparaat klaargezet. Controleer of Lokale API in de HomeWizard-app aan staat en voeg het toe.", "ok", 6000);
    return;
  }
  let device = state.discovery.devices.find((item) => item.host === host && item.api_version !== "1");
  if (!device) {
    device = {
      plugin_id: "homewizard_p1",
      device_id: host,
      host,
      port: 443,
      name: "HomeWizard P1",
      product: "P1 Meter",
      serial: "",
      api_version: "2",
      metadata: { source: "handmatig IP" },
    };
    state.discovery.devices.unshift(device);
    renderDiscovery();
  }
  await performPair(device);
}

async function addDiscovered(key) {
  const device = state.discovery.devices.find((item) => String(item.device_id) === String(key) || String(item.serial) === String(key));
  if (!device) return;
  const requiresPairing = device.auth_required !== false;
  const token = requiresPairing ? (state.discovery.tokens[device.device_id] || state.discovery.tokens[device.serial] || "") : "";
  if (requiresPairing && !token) { toast("Koppel de meter eerst.", "err"); return; }
  try {
    const result = await api("discovery/add", {
      method: "POST",
      body: {
        plugin_id: device.plugin_id || "homewizard_p1",
        host: device.host,
        port: device.port || 443,
        serial: device.serial || "",
        product: device.product || "P1 Meter",
        tls_hostname: device.metadata?.tls_hostname || "",
        api_version: device.api_version || "2",
        token,
        name: device.name || "HomeWizard P1",
        as_grid: true,
      },
    });
    toast(`Toegevoegd als ${result.asset_id}. Herstart de App om de adapter te starten.`, "ok", 7000);
    state.alertDismissed = false;
    $("#alertText").textContent = "Het apparaat is toegevoegd. Herstart de App om de nieuwe adapter te activeren.";
    $("#alertBanner").classList.remove("hidden");
    await loadConfig();
    renderSettings();
  } catch (error) { toast(error.message, "err", 6000); }
}

async function loadEre(force = false) {
  const box = $("#ereStatus");
  if (!box) return;
  const cfg = state.config?.ere;
  if (cfg?.enabled === false) { box.textContent = "ERE-koppeling staat tijdelijk uit."; return; }
  if (!cfg?.api_token_set) { box.textContent = "Vul een Joulo API-token in en sla de configuratie op."; return; }
  box.textContent = force ? "ERE verversen…" : "ERE laden…";
  try {
    const data = await api(force ? "ere/refresh" : "ere", force ? { method: "POST" } : {});
    if (!data.position) { box.textContent = "Joulo is niet geconfigureerd."; return; }
    const pos = data.position;
    const price = data.price?.current?.mid_eur;
    const unsold = pos.unsold?.ere ?? 0;
    const rows = [
      `Boekjaar: ${pos.compliance_year ?? new Date().getFullYear()} (automatisch)`,
      `Verwacht dit jaar: ${num(pos.year_ere ?? 0, 2)} ERE`,
      `Verwachte opbrengst: ${euro(pos.total_expected_eur ?? pos.ytd_expected_eur ?? 0)}`,
      `Beschikbaar: ${num(pos.allocatable_ere ?? 0, 2)} ERE`,
      `Openstaand: ${num(pos.pending_ere ?? 0, 2)} ERE`,
      `Nog te verkopen: ${num(unsold, 2)} ERE`,
      `Geblokkeerd: ${num(pos.blocked?.ere ?? 0, 2)} ERE${pos.blocked?.reason ? ` (${pos.blocked.reason})` : ""}`,
      `Uitbetaald: ${num(pos.paid?.ere ?? 0, 2)} ERE · ${euro(pos.paid?.net_eur ?? 0)}`,
      `Te ontvangen: ${num(pos.payable?.ere ?? 0, 2)} ERE · ${euro(pos.payable?.net_eur ?? 0)}`,
      `Gereserveerd: ${num(pos.reserved?.ere ?? 0, 2)} ERE · ${euro(pos.reserved?.net_eur ?? 0)}`,
    ];
    if (data.energy) {
      rows.push(`Totaal MID: ${num(data.energy.total_kwh ?? 0, 1)} kWh`);
      rows.push(`Totaal ERE-credits: ${num(data.energy.total_ere_credits ?? 0, 2)}`);
      rows.push(`Totaal alle kWh: ${num(data.energy.total_kwh_all ?? 0, 1)} kWh`);
    }
    if (price !== undefined && price !== null) rows.push(`Marktprijs: ${euro(price)}/ERE`);
    if (data.fetched_at) rows.push(`Opgehaald: ${timeLabel(data.fetched_at)}`);
    box.textContent = rows.join("\n");
    renderEreState();
  } catch (error) {
    box.textContent = error.message;
  }
}

async function loadCompensationPreview() {
  const box = $("#compensationPreview");
  if (!box) return;
  const mode = $("#compensationWizard [data-config=\"compensation.mode\"]")?.value || state.config?.compensation?.mode || "fixed";
  const body = {
    mode,
    rate_eur_kwh: Number($("#compensationWizard [data-config=\"compensation.rate_eur_kwh\"]")?.value || 0),
    dynamic_surcharge_eur_kwh: Number($("#compensationWizard [data-config=\"compensation.dynamic_surcharge_eur_kwh\"]")?.value || 0),
    dynamic_surcharge_pct: Number($("#compensationWizard [data-config=\"compensation.dynamic_surcharge_pct\"]")?.value || 0),
    dynamic_interval: $("#compensationWizard [data-config=\"compensation.dynamic_interval\"]")?.value || "hour",
    backup_rate_eur_kwh: Number($("#compensationWizard [data-config=\"compensation.backup_rate_eur_kwh\"]")?.value || 0),
  };
  const strong = box.querySelector("strong");
  const detail = box.querySelector(".muted");
  try {
    const data = await api("compensation/preview", { method: "POST", body });
    if (strong) strong.textContent = `${euro(data.rate_eur_kwh, 3)}/kWh`;
    if (detail) {
      if (data.mode === "fixed") {
        detail.textContent = "Vast tarief per kWh";
      } else if (data.using_backup) {
        detail.textContent = `Back-uptarief · geen bruikbare marktprijs · ${data.interval === "quarter" ? "kwartier" : "uur"}`;
      } else {
        const factor = 1 + Number(data.surcharge_pct || 0) / 100;
        detail.textContent = `Marktprijs ${euro(data.market_price_eur_kwh, 3)} + toeslag ${euro(data.surcharge_eur_kwh, 3)} × ${factor.toFixed(2)} · ${data.interval === "quarter" ? "kwartier" : "uur"}`;
      }
    }
  } catch (error) {
    if (strong) strong.textContent = "—";
    if (detail) detail.textContent = error.message;
  }
}

function renderCompensationModel() {
  const mode = $("#compensationWizard [data-config=\"compensation.mode\"]")?.value || state.config?.compensation?.mode || "fixed";
  $$("#compensationWizard [data-compensation-fixed]").forEach((node) => node.classList.toggle("hidden", mode !== "fixed"));
  $$("#compensationWizard [data-compensation-dynamic]").forEach((node) => node.classList.toggle("hidden", mode !== "dynamic"));
}

function renderCompensationSummary() {
  const box = $("#compensationSummary");
  if (!box) return;
  const mode = $("#compensationWizard [data-config=\"compensation.mode\"]")?.value || state.config?.compensation?.mode || "fixed";
  if (mode === "fixed") {
    const rate = Number($("#compensationWizard [data-config=\"compensation.rate_eur_kwh\"]")?.value || 0);
    box.innerHTML = `<div><span>Model</span><strong>Vast tarief</strong></div><div><span>Tarief</span><strong>€ ${rate.toFixed(3)}/kWh</strong></div>`;
  } else {
    const surcharge = Number($("#compensationWizard [data-config=\"compensation.dynamic_surcharge_eur_kwh\"]")?.value || 0);
    const surchargePct = Number($("#compensationWizard [data-config=\"compensation.dynamic_surcharge_pct\"]")?.value || 0);
    const interval = $("#compensationWizard [data-config=\"compensation.dynamic_interval\"]")?.value || "hour";
    const backup = Number($("#compensationWizard [data-config=\"compensation.backup_rate_eur_kwh\"]")?.value || 0);
    box.innerHTML = `<div><span>Model</span><strong>Dynamisch per ${interval === "quarter" ? "kwartier" : "uur"}</strong></div><div><span>Vaste toeslag</span><strong>€ ${surcharge.toFixed(3)}/kWh</strong></div><div><span>Toeslagpercentage</span><strong>${surchargePct.toFixed(0)}%</strong></div><div><span>Back-up</span><strong>€ ${backup.toFixed(3)}/kWh</strong></div>`;
  }
}

async function removeCompensation() {
  if (!confirm("Laadvergoeding verwijderen? Bestaande sessies en rapporten blijven staan.")) return;
  try {
    const result = await api("compensation/remove", { method: "POST" });
    state.config = result.config;
    state.compensationEditing = false;
    renderCompensationState();
    renderSettings();
    toast("Laadvergoeding verwijderd.", "ok");
  } catch (error) {
    toast(`Verwijderen mislukt: ${error.message}`, "err", 6000);
  }
}

async function removeEre() {
  if (!confirm("ERE-koppeling verwijderen? De Joulo-token wordt gewist; bestaande rapporten blijven staan.")) return;
  try {
    await api("ere/disconnect", { method: "POST" });
    state.ereEditing = false;
    await loadConfig();
    renderEreState();
    renderSettings();
    toast("ERE-koppeling verwijderd.", "ok");
  } catch (error) {
    toast(`Verwijderen mislukt: ${error.message}`, "err", 6000);
  }
}

async function setCompensationEnabled(enabled) {
  try {
    const result = await api("compensation/enabled", { method: "POST", body: { enabled } });
    state.config = result.config;
    state.compensationEditing = false;
    renderCompensationState();
    renderSettings();
    toast(enabled ? "Laadvergoeding ingeschakeld." : "Laadvergoeding tijdelijk uitgezet.", "ok");
  } catch (error) {
    toast(`Wijzigen mislukt: ${error.message}`, "err", 6000);
  }
}

async function setEreEnabled(enabled) {
  try {
    await api("ere/enabled", { method: "POST", body: { enabled } });
    state.ereEditing = false;
    await loadConfig();
    renderEreState();
    renderSettings();
    toast(enabled ? "ERE-koppeling ingeschakeld." : "ERE-koppeling tijdelijk uitgezet.", "ok");
  } catch (error) {
    toast(`Wijzigen mislukt: ${error.message}`, "err", 6000);
  }
}

function renderEreState() {
  const cfg = state.config?.ere;
  const configured = Boolean(cfg?.api_token_set);
  const enabled = cfg?.active !== false;
  const badge = $("#ereWizardState");
  if (badge) {
    badge.textContent = !enabled ? "Uit" : configured ? "Gekoppeld" : "Token nodig";
    badge.className = `status-pill ${!enabled ? "warn" : configured ? "ok" : "warn"}`;
  }
  $("#ereCurrent")?.classList.toggle("hidden", state.ereEditing);
  if (state.ereEditing && activeSettingsSectionId() === "declaratie") {
    openWizardModal($("#ereWizard"), { eyebrow: "ERE", title: "ERE-koppeling" });
  } else {
    hideWizardModal("ereWizard");
  }
  const title = $("#ereCurrentTitle");
  const sub = $("#ereCurrentSub");
  if (title) title.textContent = "Joulo";
  if (sub) {
    sub.textContent = !enabled
      ? "Tijdelijk uitgeschakeld; token en instellingen blijven bewaard."
      : configured
        ? `API-token gekoppeld · boekjaar automatisch (${new Date().getFullYear()})`
        : "Nog geen token";
  }
  const toggle = $("#ereToggleBtn");
  if (toggle) {
    toggle.textContent = enabled ? "Tijdelijk uitzetten" : "Inschakelen";
    toggle.classList.toggle("hidden", !configured);
  }
  $("#ereRemoveBtn")?.classList.toggle("hidden", !configured);
  const edit = $("#ereEditBtn");
  if (edit) edit.textContent = configured ? "Wijzig setup" : "Instellen";
  renderCompensationModel();
  renderCompensationState();
}

function renderCompensationState() {
  const cfg = state.config?.compensation;
  const mode = cfg?.mode || "fixed";
  const enabled = cfg?.active !== false;
  const configured = mode === "dynamic"
    ? Number(cfg?.dynamic_surcharge_eur_kwh || 0) > 0 || Number(cfg?.backup_rate_eur_kwh || 0) > 0
    : Number(cfg?.rate_eur_kwh || 0) > 0;
  const badge = $("#compensationWizardState");
  if (badge) {
    badge.textContent = !enabled ? "Uit" : configured ? (mode === "dynamic" ? "Dynamisch" : "Vast") : "Niet ingesteld";
    badge.className = `status-pill ${enabled && configured ? "ok" : "warn"}`;
  }
  $("#compensationCurrent")?.classList.toggle("hidden", state.compensationEditing);
  if (state.compensationEditing && activeSettingsSectionId() === "declaratie") {
    openWizardModal($("#compensationWizard"), { eyebrow: "Laadvergoeding", title: "Vergoeding instellen" });
  } else {
    hideWizardModal("compensationWizard");
  }
  const title = $("#compensationCurrentTitle");
  const sub = $("#compensationCurrentSub");
  if (title) title.textContent = mode === "dynamic" ? "Dynamische vergoeding" : "Vaste vergoeding";
  if (sub) {
    if (!enabled) {
      sub.textContent = "Tijdelijk uitgeschakeld; tarieven blijven bewaard.";
    } else if (!configured) {
      sub.textContent = "Nog niet ingesteld";
    } else if (mode === "dynamic") {
      const interval = cfg?.dynamic_interval === "quarter" ? "kwartier" : "uur";
      sub.textContent = `Per ${interval} · vaste toeslag € ${Number(cfg?.dynamic_surcharge_eur_kwh || 0).toFixed(3)}/kWh · toeslagpercentage ${Number(cfg?.dynamic_surcharge_pct || 0).toFixed(0)}% · back-up € ${Number(cfg?.backup_rate_eur_kwh || 0).toFixed(3)}/kWh`;
    } else {
      sub.textContent = `€ ${Number(cfg?.rate_eur_kwh || 0).toFixed(3)}/kWh`;
    }
  }
  const toggle = $("#compensationToggleBtn");
  if (toggle) {
    toggle.textContent = enabled ? "Tijdelijk uitzetten" : "Inschakelen";
    toggle.classList.toggle("hidden", !configured);
  }
  $("#compensationRemoveBtn")?.classList.toggle("hidden", !configured);
  const edit = $("#compensationEditBtn");
  if (edit) edit.textContent = configured ? "Wijzig vergoeding" : "Instellen";
}

function showEreStep(step, editing = false) {
  const allowed = ["connect", "token", "status"];
  if (!allowed.includes(step)) step = "connect";
  state.ereStep = step;
  if (editing) state.ereEditing = true;
  $$("#ereWizard [data-ere-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.erePanel === step));
  $$("#ereWizard [data-ere-indicator]").forEach((item) => {
    const current = allowed.indexOf(step);
    const index = allowed.indexOf(item.dataset.ereIndicator);
    item.classList.toggle("active", item.dataset.ereIndicator === step);
    item.classList.toggle("complete", index >= 0 && index < current);
  });
  renderEreState();
}

function showCompensationStep(step, editing = false) {
  const allowed = ["model", "review"];
  if (!allowed.includes(step)) step = "model";
  state.compensationStep = step;
  if (editing) state.compensationEditing = true;
  $$("#compensationWizard [data-compensation-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.compensationPanel === step));
  $$("#compensationWizard [data-compensation-indicator]").forEach((item) => {
    const current = allowed.indexOf(step);
    const index = allowed.indexOf(item.dataset.compensationIndicator);
    item.classList.toggle("active", item.dataset.compensationIndicator === step);
    item.classList.toggle("complete", index >= 0 && index < current);
  });
  renderCompensationModel();
  renderCompensationSummary();
  renderCompensationState();
  loadCompensationPreview();
}

function vehicleDefaults() {
  return {
    id: "",
    name: "",
    capacity_kwh: 60,
    target_soc_pct: 80,
    minimum_soc_pct: 0,
    soc_source: "home_assistant",
    soc_entity: "",
    range_entity: "",
    target_soc_entity: "",
    plug_entity: "",
    schedule: {},
    deadline_hard: true,
  };
}

function renderVehicles() {
  const list = $("#vehicleList");
  if (!list) return;
  const vehicles = state.config?.ev?.vehicles || [];
  const active = state.status?.active_vehicle || state.config?.ev?.active_vehicle || "";
  if (!vehicles.length) {
    list.innerHTML = `<p class="muted">Nog geen auto's.</p>`;
    return;
  }
  list.innerHTML = vehicles.map((vehicle) => {
    const schedule = Object.entries(vehicle.schedule || {}).map(([day, time]) => `${day} ${time}`).join(" · ") || "geen schema";
    return `<div class="setup-current device-current">
      <div class="setup-current-main">
        <span class="eyebrow">${vehicle.id === active ? "Huidige setup" : "Auto"}</span>
        <strong>${esc(vehicle.name)}</strong>
        <span class="muted">${num(vehicle.capacity_kwh, 1)} kWh · doel ${num(vehicle.target_soc_pct, 0)}%${Number(vehicle.minimum_soc_pct || 0) > 0 ? ` · min ${num(vehicle.minimum_soc_pct, 0)}%` : ""} · ${esc(schedule)}</span>
      </div>
      <div class="device-current-actions">
        ${vehicle.id === active ? `<span class="status-pill ok">Actief</span>` : `<button class="secondary-btn" type="button" data-vehicle-activate="${esc(vehicle.id)}">Activeren</button>`}
        <button class="secondary-btn" type="button" data-vehicle-edit="${esc(vehicle.id)}">Wijzig setup</button>
        <button class="danger-btn" type="button" data-vehicle-delete="${esc(vehicle.id)}" ${vehicles.length <= 1 ? "disabled" : ""}>Verwijderen</button>
      </div>
    </div>`;
  }).join("");
  $$("#vehicleList [data-vehicle-edit]").forEach((button) => button.addEventListener("click", () => openVehicleWizard(button.dataset.vehicleEdit)));
  $$("#vehicleList [data-vehicle-delete]").forEach((button) => button.addEventListener("click", () => deleteVehicle(button.dataset.vehicleDelete)));
  $$("#vehicleList [data-vehicle-activate]").forEach((button) => button.addEventListener("click", () => activateVehicle(button.dataset.vehicleActivate)));
}

function openVehicleWizard(vehicleId = "") {
  const existing = (state.config?.ev?.vehicles || []).find((vehicle) => vehicle.id === vehicleId);
  state.vehicleEditingId = vehicleId;
  state.vehicleDraft = existing ? JSON.parse(JSON.stringify(existing)) : vehicleDefaults();
  state.vehicleStep = 1;
  openWizardModal($("#vehicleWizard"), { eyebrow: "Auto's", title: vehicleId ? "Auto wijzigen" : "Auto toevoegen" });
  loadVehicleEntities();
  renderVehicleWizard();
}

function renderVehicleWizard() {
  const draft = state.vehicleDraft;
  if (!draft) return;
  const step = state.vehicleStep;
  const order = ["auto", "ha", "schedule", "review"];
  $$("#vehicleWizard [data-vehicle-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.vehiclePanel === order[step - 1]));
  $$("#vehicleWizard [data-vehicle-indicator]").forEach((item) => {
    const index = order.indexOf(item.dataset.vehicleIndicator);
    item.classList.toggle("active", index === step - 1);
    item.classList.toggle("complete", index >= 0 && index < step - 1);
  });
  $("#vehicleName").value = draft.name || "";
  $("#vehicleCapacity").value = draft.capacity_kwh ?? 60;
  $("#vehicleTarget").value = draft.target_soc_pct ?? 80;
  $("#vehicleMinimum").value = draft.minimum_soc_pct ?? 0;
  setVehicleSelect("#vehicleSocEntity", draft.soc_entity || "");
  setVehicleSelect("#vehicleRangeEntity", draft.range_entity || "");
  setVehicleSelect("#vehicleTargetEntity", draft.target_soc_entity || "");
  setVehicleSelect("#vehiclePlugEntity", draft.plug_entity || "");
  $$("#vehicleWizard [data-vehicle-day]").forEach((input) => { input.value = draft.schedule?.[input.dataset.vehicleDay] || ""; });
  $("#vehicleDeadlineHard").checked = draft.deadline_hard !== false;
  $("#vehicleSaveBtn").classList.toggle("hidden", step !== 4);
  $$("#vehicleWizard [data-vehicle-next]").forEach((button) => button.classList.toggle("hidden", step === 4));
  $("#vehicleReview").innerHTML = `<div><span>Auto</span><strong>${esc(draft.name || "—")}</strong></div><div><span>Accu</span><strong>${num(draft.capacity_kwh, 1)} kWh</strong></div><div><span>Doel (fallback)</span><strong>${num(draft.target_soc_pct, 0)}%</strong></div><div><span>Minimale SoC</span><strong>${num(draft.minimum_soc_pct || 0, 0)}%</strong></div><div><span>SoC</span><strong>${esc(draft.soc_entity || "—")}</strong></div><div><span>Range</span><strong>${esc(draft.range_entity || "—")}</strong></div><div><span>Target</span><strong>${esc(draft.target_soc_entity || "—")}</strong></div><div><span>Schema</span><strong>${esc(Object.entries(draft.schedule || {}).map(([day, time]) => `${day} ${time}`).join(", ") || "geen")}</strong></div>`;
}

function collectVehicleStep() {
  const draft = state.vehicleDraft;
  if (!draft) return;
  if (state.vehicleStep === 1) {
    draft.name = $("#vehicleName").value.trim();
    draft.capacity_kwh = Number($("#vehicleCapacity").value || 60);
    draft.target_soc_pct = Number($("#vehicleTarget").value || 80);
    draft.minimum_soc_pct = Number($("#vehicleMinimum").value || 0);
  } else if (state.vehicleStep === 2) {
    draft.soc_source = $("#vehicleSocEntity").value.trim() ? "home_assistant" : "charger";
    draft.soc_entity = $("#vehicleSocEntity").value.trim();
    draft.range_entity = $("#vehicleRangeEntity").value.trim();
    draft.target_soc_entity = $("#vehicleTargetEntity").value.trim();
    draft.plug_entity = $("#vehiclePlugEntity").value.trim();
  } else if (state.vehicleStep === 3) {
    draft.schedule = {};
    $$("#vehicleWizard [data-vehicle-day]").forEach((input) => { if (input.value) draft.schedule[input.dataset.vehicleDay] = input.value; });
    draft.deadline_hard = $("#vehicleDeadlineHard").checked;
  }
}

function setVehicleSelect(selector, value) {
  const select = $(selector);
  if (!select) return;
  if (value && !Array.from(select.options).some((option) => option.value === value)) {
    select.add(new Option(`Huidig: ${value}`, value));
  }
  select.value = value || "";
}

function vehicleSelectOptions(kind) {
  const all = state.vehicleEntities || [];
  let items = all;
  if (kind === "plug") {
    items = all.filter((item) => item.entity_id.startsWith("binary_sensor."));
  } else if (kind === "range") {
    items = all.filter((item) => item.unit === "km" || item.device_class === "distance");
  } else {
    items = all.filter((item) => item.unit === "%" || item.device_class === "battery");
  }
  if (!items.length) items = all;
  return items;
}

function fillVehicleSelect(selector, kind) {
  const select = $(selector);
  if (!select) return;
  select.innerHTML = `<option value="">— geen —</option>` + vehicleSelectOptions(kind).map((item) =>
    `<option value="${esc(item.entity_id)}">${esc(item.name)} · ${esc(item.entity_id)}${item.unit ? ` (${esc(item.unit)})` : ""}</option>`
  ).join("");
}

async function loadVehicleEntities() {
  try {
    const data = await api("vehicles/ha-entities");
    state.vehicleEntities = data.entities || [];
    ["#vehicleSocEntity|soc", "#vehicleRangeEntity|range", "#vehicleTargetEntity|target", "#vehiclePlugEntity|plug"].forEach((entry) => {
      const [selector, kind] = entry.split("|");
      fillVehicleSelect(selector, kind);
    });
    renderVehicleWizard();
    $("#vehicleEntityStatus").textContent = data.error || `${state.vehicleEntities.length} HA-entiteiten gevonden.`;
  } catch (error) {
    $("#vehicleEntityStatus").textContent = error.message;
  }
}

async function saveVehicle() {
  collectVehicleStep();
  const draft = state.vehicleDraft;
  if (!draft?.name) { toast("Geef de auto een naam.", "err"); state.vehicleStep = 1; renderVehicleWizard(); return; }
  const vehicles = (state.config?.ev?.vehicles || []).map((vehicle) => ({ ...vehicle }));
  if (!draft.id) {
    draft.id = draft.name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || `auto_${Date.now()}`;
  }
  const index = vehicles.findIndex((vehicle) => vehicle.id === draft.id);
  if (index >= 0) vehicles[index] = draft; else vehicles.push(draft);
  try {
    const data = await api("vehicles", { method: "PUT", body: { vehicles, active_vehicle: state.config?.ev?.active_vehicle || vehicles[0].id } });
    state.config.ev.vehicles = data.vehicles;
    state.config.ev.active_vehicle = data.active_vehicle;
  hideWizardModal("vehicleWizard");
    toast("Auto opgeslagen.", "ok");
    await loadStatus();
    renderVehicles();
  } catch (error) {
    toast(`Auto opslaan mislukt: ${error.message}`, "err");
  }
}

async function deleteVehicle(vehicleId) {
  if (!confirm("Deze auto verwijderen?")) return;
  const vehicles = (state.config?.ev?.vehicles || []).filter((vehicle) => vehicle.id !== vehicleId);
  try {
    const data = await api("vehicles", { method: "PUT", body: { vehicles, active_vehicle: state.config?.ev?.active_vehicle } });
    state.config.ev.vehicles = data.vehicles;
    state.config.ev.active_vehicle = data.active_vehicle;
    await loadStatus();
    renderVehicles();
  } catch (error) { toast(error.message, "err"); }
}

async function activateVehicle(vehicleId) {
  try {
    await api("ev/vehicle", { method: "PUT", body: { vehicle_id: vehicleId } });
    state.config.ev.active_vehicle = vehicleId;
    await loadStatus();
    renderVehicles();
    renderEvControl();
    } catch (error) { toast(error.message, "err"); }
}

function initSettings() {
  $$("#settingsNav button").forEach((button) => button.addEventListener("click", () => showSettingsSection(button.dataset.settings)));
  $("#configForm").addEventListener("submit", saveConfig);
  $("#configForm [data-config=\"battery.dynamic_target\"]")?.addEventListener("change", updateBatteryTargetVisibility);
  $("#saveConfigBtn").addEventListener("click", saveConfig);
  $("#settingsUndoBtn")?.addEventListener("click", undoSettingsChanges);
  $("#configForm").addEventListener("input", markSettingsDirty);
  $("#configForm").addEventListener("change", markSettingsDirty);
  window.addEventListener("beforeunload", (event) => {
    if (!state.settingsDirty) return;
    event.preventDefault();
    event.returnValue = "";
  });
  $("#mqttTestBtn")?.addEventListener("click", testMqtt);
  $$("#configForm [data-add-device]").forEach((button) => button.addEventListener("click", () => openDeviceSetup(button.dataset.addDevice, button.dataset.deviceSection)));
  $("#openAdvancedAdapters")?.addEventListener("click", openAdvancedAdapters);
  $("#vehicleAddBtn")?.addEventListener("click", () => openVehicleWizard());
  $("#vehicleSaveBtn")?.addEventListener("click", saveVehicle);
  $$("#vehicleWizard [data-vehicle-next]").forEach((button) => button.addEventListener("click", () => { collectVehicleStep(); state.vehicleStep = Math.min(4, state.vehicleStep + 1); renderVehicleWizard(); }));
  $$("#vehicleWizard [data-vehicle-back]").forEach((button) => button.addEventListener("click", () => { state.vehicleStep = Math.max(1, state.vehicleStep - 1); renderVehicleWizard(); }));
  $("#vehicleWeekdaysBtn")?.addEventListener("click", () => { const value = $("#vehicleWizard [data-vehicle-day=\"mon\"]")?.value || "07:30"; ["mon", "tue", "wed", "thu", "fri"].forEach((day) => { const input = $("#vehicleWizard [data-vehicle-day=\"" + day + "\"]"); if (input) input.value = value; }); });
  $("#vehicleWeekendBtn")?.addEventListener("click", () => { const value = $("#vehicleWizard [data-vehicle-day=\"sat\"]")?.value || "09:00"; ["sat", "sun"].forEach((day) => { const input = $("#vehicleWizard [data-vehicle-day=\"" + day + "\"]"); if (input) input.value = value; }); });
  const deviceWizard = $("#deviceWizard");
  deviceWizard?.addEventListener("click", async (event) => {
    const category = event.target.closest("[data-device-category]");
    if (category) {
      state.setup.editingAdapterId = "";
      state.setup.category = category.dataset.deviceCategory;
      await loadDeviceBrands();
      return;
    }
    const plugin = event.target.closest("[data-device-plugin]");
    if (plugin) {
      const found = state.setup.plugins.find((item) => item.id === plugin.dataset.devicePlugin);
      if (found) await selectDevicePlugin(found);
      return;
    }
    const next = event.target.closest("[data-device-next]");
    if (next) {
      const target = next.dataset.deviceNext;
      if (target === "connection") { state.setup.model = $("#deviceModel")?.value || state.setup.model; state.setup.step = "connection"; renderDeviceWizard(); }
      else if (target === "review") {
        state.setup.values = collectDeviceConnection();
        state.setup.step = "review";
        renderDeviceWizard();
        void loadSetupAssets();
      }
      return;
    }
    const back = event.target.closest("[data-device-back]");
    if (back) {
      let target = back.dataset.deviceBack;
      if (target === "model" && state.setup.skipModel) target = "brand";
      if (target === "category" && state.setup.categoryLocked) {
        hideWizardModal("deviceWizard");
        return;
      }
      state.setup.step = target;
      renderDeviceWizard();
    }
  });
  $("#diagClose")?.addEventListener("click", closeDiagnostics);
  $("#diagRefresh")?.addEventListener("click", refreshDiagnostics);
  $("#diagCopy")?.addEventListener("click", async () => {
    if (!diagnosticsData) return;
    try { await navigator.clipboard.writeText(JSON.stringify(diagnosticsData, null, 2)); toast("Diagnostiek gekopieerd.", "ok"); }
    catch (error) { toast(error.message, "err"); }
  });
  $("#ereEditBtn")?.addEventListener("click", () => { state.ereEditing = true; showEreStep("connect", true); });
  $("#ereRemoveBtn")?.addEventListener("click", removeEre);
  $("#ereToggleBtn")?.addEventListener("click", () => setEreEnabled(state.config?.ere?.active === false));
  $("#ereRefreshBtn")?.addEventListener("click", async () => {
    if (await saveConfig(null, { keepEditing: true })) await loadEre(true);
  });
  $("#ereSaveBtn")?.addEventListener("click", async () => { await saveConfig(); });
  $("#compensationEditBtn")?.addEventListener("click", () => { state.compensationEditing = true; showCompensationStep("model", true); });
  $("#compensationRemoveBtn")?.addEventListener("click", removeCompensation);
  $("#compensationToggleBtn")?.addEventListener("click", () => setCompensationEnabled(state.config?.compensation?.enabled === false));
  $("#compensationSaveBtn")?.addEventListener("click", async () => { await saveConfig(); });
  $("#compensationWizard")?.addEventListener("click", (event) => {
    const next = event.target.closest("[data-compensation-next]");
    if (next) { showCompensationStep(next.dataset.compensationNext, true); return; }
    const back = event.target.closest("[data-compensation-back]");
    if (back) showCompensationStep(back.dataset.compensationBack, true);
  });
  $("#compensationWizard [data-config=\"compensation.mode\"]")?.addEventListener("change", () => { renderCompensationModel(); renderCompensationSummary(); loadCompensationPreview(); });
  let compensationPreviewTimer = null;
  $("#compensationWizard")?.addEventListener("input", () => {
    clearTimeout(compensationPreviewTimer);
    compensationPreviewTimer = setTimeout(loadCompensationPreview, 250);
  });
  $("#ereWizard")?.addEventListener("click", (event) => {
    const next = event.target.closest("[data-ere-next]");
    if (next) { showEreStep(next.dataset.ereNext, true); return; }
    const back = event.target.closest("[data-ere-back]");
    if (back) showEreStep(back.dataset.ereBack, true);
  });
  $("#devicePreviewBtn")?.addEventListener("click", previewDevice);
  $("#deviceSaveBtn")?.addEventListener("click", saveDevice);
  $("#discoveryScanBtn")?.addEventListener("click", scanDiscovery);
  $("#discoveryPairBtn")?.addEventListener("click", pairManualDevice);
  initWizard();
}

/* ------------------------------------------------------------------ */
/* Boot en polling                                                    */
/* ------------------------------------------------------------------ */
async function boot() {
  try {
    await loadHealth();
    const auth = await api("auth/status");
    state.authRequired = Boolean(auth.auth_required);
    state.role = auth.role || (auth.authenticated ? "admin" : "viewer");
    applyRole();
  } catch (error) {
    console.error("Health:", error);
    toast(`Verbinding mislukt: ${error.message}`, "err", 7000);
    return;
  }
  const steps = [
    ["meta", loadMeta], ["config", loadConfig], ["status", loadStatus],
    ["prijzen", loadPrices], ["forecast", loadForecast], ["plan", loadPlan],
  ];
  for (const [label, fn] of steps) {
    try { await fn(); } catch (error) { console.error(label, error); }
  }
  state.lastRefresh = Date.now();
  updateHeatPumpNav();
  if (hasHeatPump()) await loadHeatPump();
  try { renderSettings(); } catch (error) { console.error("Instellingen:", error); }
  route();
  if (state.config && !state.config.setup_completed && state.role === "admin") {
    location.hash = "instellingen";
    showSettingsSection("tarief");
    toast("Kies eerst je prijsbron en leverancier om de installatie af te ronden.", "ok", 6000);
  }
  if (!state.pollTimer) state.pollTimer = setInterval(async () => {
    // Live-waarden elke seconde; zware data blijft op 5 s / 60 s staan.
    if (document.hidden || state.pending || state.statusPolling) return;
    state.statusPolling = true;
    try {
      state.pollTick += 1;
      const everyFive = state.pollTick % 5 === 0;
      await loadStatus();
      if (state.tab === "overzicht" && state.pollTick % 2 === 0) loadEnergyHouse();
      const age = Date.now() - state.lastRefresh;
      if (age > 60_000) { await loadPrices(); await loadForecast(); await loadPlan(); state.lastRefresh = Date.now(); }
      if (state.tab === "kosten" && age > 55_000) await loadCosts();
      if (everyFive && state.tab === "warmtepomp") await loadHeatPump();
      if (everyFive && state.tab === "taken" && !state.tasks.draft) await loadTasks();
    } catch (error) {
      console.warn(error);
    } finally {
      state.statusPolling = false;
    }
  }, 1_000);
}

/* ------------------------------------------------------------------ */
/* Taken: zelf regels samenstellen                                    */
/* ------------------------------------------------------------------ */
const TASK_DAY_LABELS = { mon: "ma", tue: "di", wed: "wo", thu: "do", fri: "vr", sat: "za", sun: "zo" };
const TASK_DAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const TASK_COLUMN_LABELS = { triggers: "Als", conditions: "En", actions: "Dan" };
const TASK_KIND_LABELS = { policy: "Beleid", event: "Gebeurtenis" };

function taskSpec(type) {
  return (state.tasks.catalog || []).find((card) => card.type === type) || null;
}
function taskAssetOptions(arg) {
  const kinds = arg.asset_kinds || [];
  const capability = arg.capability || "";
  return (state.tasks.assets || []).filter((asset) => {
    if (kinds.length && !kinds.includes(asset.kind)) return false;
    if (capability && Array.isArray(asset.capabilities) && !asset.capabilities.includes(capability)) return false;
    return true;
  });
}
function taskNumber(value, fallback = 0) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}
function taskSlug(value) {
  const slug = String(value || "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40);
  return slug || "taak";
}
function uniqueTaskId(base) {
  const used = new Set((state.tasks.items || []).map((item) => item.id));
  let candidate = taskSlug(base);
  if (!used.has(candidate)) return candidate;
  let index = 2;
  while (used.has(`${candidate}_${index}`)) index += 1;
  return `${candidate}_${index}`;
}
function cloneTask(task) {
  return JSON.parse(JSON.stringify(task));
}

async function loadTasks(force = false) {
  if (!state.tasks.draft && !force && state.tasks.loadedAt && Date.now() - state.tasks.loadedAt < 7000) return;
  const box = $("#taskList");
  if (!box) return;
  try {
    if (!state.tasks.catalog.length) await loadTaskCatalog();
    const data = await api("tasks");
    state.tasks.enabled = Boolean(data.enabled);
    state.tasks.items = data.tasks || [];
    state.tasks.templates = data.templates || [];
    state.tasks.status = data.status || null;
    state.tasks.max = data.max_tasks || 25;
    state.tasks.loaded = true;
    state.tasks.loadedAt = Date.now();
    renderTasks();
  } catch (error) {
    box.innerHTML = `<div class="task-empty">${esc(error.message)}</div>`;
  }
}

async function loadTaskCatalog() {
  const data = await api("tasks/catalog");
  state.tasks.catalog = data.cards || [];
  state.tasks.assets = data.assets || [];
  state.tasks.capabilities = data.capabilities || {};
}

function renderTasks() {
  const list = $("#taskList");
  if (!list) return;
  const enabled = state.tasks.enabled;
  const admin = state.role === "admin";
  const off = $("#tasksOffNotice");
  if (off) off.classList.toggle("hidden", enabled);
  const items = state.tasks.items || [];
  const count = $("#taskCount");
  if (count) count.textContent = `${items.length} regel${items.length === 1 ? "" : "s"}`;
  const badge = $("#tasksEnabledBadge");
  if (badge) {
    badge.textContent = enabled ? "AAN" : "UIT";
    badge.className = `task-badge ${enabled ? "active" : "invalid"}`;
  }
  const newBtn = $("#taskNewBtn");
  if (newBtn) newBtn.disabled = !enabled || !admin;
  const errors = state.tasks.status?.errors || [];
  const banner = $("#tasksErrors");
  if (banner) {
    if (errors.length) {
      banner.classList.remove("hidden");
      banner.innerHTML = `<div><strong>Let op:</strong><ul class="task-errors">${errors.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>`;
    } else {
      banner.classList.add("hidden");
    }
  }
  if (!enabled) {
    list.innerHTML = `<div class="task-empty">Taken staan uit.</div>`;
    if (state.tasks.draft) {
      state.tasks.draft = null;
      state.tasks.editorNew = false;
    }
    renderTaskTemplates(admin);
    renderTasksActiveStrip();
    renderTaskEditor();
    return;
  }
  if (!items.length) {
    list.innerHTML = `<div class="task-empty">Nog geen regels. Maak je eerste regel of kies een sjabloon.</div>`;
  } else {
    list.innerHTML = items.map((task) => renderTaskCard(task, admin)).join("");
  }
  renderTaskTemplates(admin);
  renderTasksActiveStrip();
  if (!state.tasks.draft && items.length && admin) {
    openTaskEditor(items[0].id, false);
    return;
  }
  selectTaskCard();
  renderTaskEditor();
}

function renderTaskCard(task, admin) {
  const trace = (state.tasks.status?.traces || []).find((item) => item.task_id === task.id) || null;
  const selected = !state.tasks.editorNew && state.tasks.draft?.id === task.id;
  const paused = !task.enabled;
  const stateText = paused ? "PAUZE" : "AAN";
  const last = trace ? `ronde ${timeLabel(state.tasks.status?.at)}` : "nog niet geëvalueerd";
  const invalid = task.valid === false && task.errors?.length
    ? `<p class="task-card-problem">${esc(task.errors[0])}</p>` : "";
  return `
    <article class="task-card ${paused ? "off" : ""} ${selected ? "selected" : ""}"
      data-task-edit="${esc(task.id)}" data-task-id="${esc(task.id)}" role="button" tabindex="0"
      aria-current="${selected ? "true" : "false"}">
      <div class="task-card-top">
        <h3>${esc(task.name)}</h3>
        <span class="task-state ${paused ? "paused" : "on"}">${stateText}</span>
      </div>
      <p class="task-card-sub">${num((task.nodes || []).length, 0)} knopen · ${esc(last)}</p>
      ${invalid}
    </article>`;
}

function taskTraceText(trace) {
  if (!trace) return "nog niet geëvalueerd";
  if (trace.error) return `fout: ${trace.error}`;
  if (trace.kind === "event") {
    if (trace.fired) return `uitgevoerd${trace.applied.length ? ": " + trace.applied.join(", ") : ""}`;
    return trace.trigger ? `wacht op ${trace.trigger}` : "wacht op gebeurtenis";
  }
  if (trace.matched === true) return `actief${trace.applied.length ? ": " + trace.applied.join(", ") : ""}`;
  if (trace.matched === false) return `niet actief${trace.failed.length ? " · " + trace.failed[0] : ""}`;
  return `onbekend${trace.failed.length ? " · " + trace.failed[0] : ""}`;
}

function renderTaskTemplates(admin) {
  const box = $("#taskTemplates");
  if (!box) return;
  const templates = state.tasks.templates || [];
  if (!templates.length) { box.innerHTML = '<span class="muted small">Geen sjablonen.</span>'; return; }
  box.innerHTML = templates.map((template) => `
    <button class="task-template" type="button" data-template="${esc(template.id)}" ${admin ? "" : "disabled"}
      title="${esc(template.description || "")}">${esc(template.name)}</button>`).join("");
}

function renderTasksActiveStrip() {
  const strip = $("#tasksActiveStrip");
  if (!strip) return;
  const status = state.tasks.status;
  if (!status) { strip.classList.add("hidden"); strip.innerHTML = ""; return; }
  const chips = [];
  const o = status.overrides || {};
  if (o.ev_pause) chips.push(["Auto", "gepauzeerd"]);
  if (o.ev_max_current_a !== null && o.ev_max_current_a !== undefined) chips.push(["EV", `max. ${num(o.ev_max_current_a, 1)} A`]);
  if (o.battery_mode === "hold") chips.push(["Accu", "0 W (hold)"]);
  if (o.battery_mode === "setpoint") chips.push(["Accu", `${num(o.battery_power_w)} W`]);
  if (o.battery_block_discharge) chips.push(["Accu", "mag niet ontladen"]);
  if (o.hp_on !== null && o.hp_on !== undefined) chips.push(["Warmtepomp", o.hp_on ? "aan" : "uit"]);
  const p = status.planner || {};
  if (p.ev_battery_support === false) chips.push(["Planner", "accu niet naar EV"]);
  if (p.battery_grid_charge === false) chips.push(["Planner", "netladen uit"]);
  if (p.battery_max_charge_price_eur_kwh !== null && p.battery_max_charge_price_eur_kwh !== undefined) {
    chips.push(["Planner", `max. ${num(Number(p.battery_max_charge_price_eur_kwh) * 100, 1)} ct/kWh`]);
  }
  if (p.battery_reserve_pct !== null && p.battery_reserve_pct !== undefined) {
    chips.push(["Planner", `accu ≥ ${num(p.battery_reserve_pct, 0)}%`]);
  }
  const active = status.active || [];
  if (active.length) chips.push(["Actief", active.map((item) => item.name).join(", ")]);
  if (!chips.length) { strip.classList.add("hidden"); strip.innerHTML = ""; return; }
  strip.classList.remove("hidden");
  strip.innerHTML = `<span class="eyebrow">Nu actief</span>${chips.map(([label, value]) => `<span class="active-chip"><strong>${esc(label)}</strong>${esc(value)}</span>`).join("")}`;
}

function selectTaskCard() {
  const selectedId = state.tasks.editorNew ? "" : state.tasks.draft?.id;
  $$(".task-card").forEach((element) => {
    const isSelected = Boolean(selectedId) && element.dataset.taskId === selectedId;
    element.classList.toggle("selected", isSelected);
    element.setAttribute("aria-current", isSelected ? "true" : "false");
  });
}

async function onTaskListClick(event) {
  const edit = event.target.closest("[data-task-edit]");
  if (edit) { openTaskEditor(edit.dataset.taskEdit, false); return; }
  const explain = event.target.closest("[data-task-explain]");
  if (explain) { await explainTaskById(explain.dataset.taskExplain); return; }
  const remove = event.target.closest("[data-task-delete]");
  if (remove) { await deleteTaskById(remove.dataset.taskDelete); }
}

async function onTaskListChange(event) {
  const toggle = event.target.closest("[data-task-toggle]");
  if (!toggle) return;
  const task = (state.tasks.items || []).find((item) => item.id === toggle.dataset.taskToggle);
  if (!task) return;
  try {
    await api(`tasks/${task.id}`, { method: "PUT", body: { ...taskPayload(task), enabled: toggle.checked } });
    await loadTasks(true);
    toast(toggle.checked ? "Taak aangezet." : "Taak uitgezet.");
  } catch (error) {
    toggle.checked = !toggle.checked;
    toast(error.message, "err", 5000);
  }
}

async function onTemplateClick(event) {
  const button = event.target.closest("[data-template]");
  if (!button) return;
  const template = (state.tasks.templates || []).find((item) => item.id === button.dataset.template);
  if (!template) return;
  const draft = cloneTask(template.task);
  draft.id = uniqueTaskId(draft.id.replace(/^template_/, ""));
  state.tasks.editorNew = true;
  state.tasks.draft = taskPayload(draft);
  state.tasks.view = { scale: 0.9, x: 30, y: 20, selected: null, selectedEdge: null, fitted: false };
  selectTaskCard();
  renderTaskEditor();
  toast("Sjabloon geladen. Pas de kaarten aan en activeer de regel.");
}

async function deleteTaskById(taskId) {
  const task = (state.tasks.items || []).find((item) => item.id === taskId);
  const label = task ? task.name : taskId;
  if (!window.confirm(`Taak "${label}" verwijderen?`)) return;
  try {
    await api(`tasks/${taskId}`, { method: "DELETE" });
    await loadTasks(true);
    toast("Taak verwijderd.");
  } catch (error) { toast(error.message, "err", 5000); }
}

async function explainTaskById(taskId) {
  try {
    const detail = await api(`tasks/${taskId}`);
    const test = await api("tasks/test", { method: "POST", body: { task: taskPayload(detail.task) } });
    showTaskResult(test, detail.task.name, detail.trace);
  } catch (error) { toast(error.message, "err", 5000); }
}

/* --------------------------- editor: canvas ----------------------- */
const TASK_NODE_WIDTH = 252;
const TASK_NODE_HEIGHT = 112;
const TASK_PORT_Y = { true: 30, false: 56, error: 82, next: 56 };
const TASK_PORT_LABEL = { true: "Ja", false: "Nee", error: "Onbekend", next: "" };
const TASK_ROLE_LABELS = { trigger: "TRIGGER", condition: "VOORWAARDE", action: "ACTIE", unknown: "KAART" };
const TASK_NODE_ICONS = {
  price: "€", ev: "EV", battery: "A", schedule: "T", time: "T",
  notify: "!", plan: "P", hp: "WP", grid: "N", pv: "Z", asset: "•",
};

function taskDraft() { return state.tasks.draft; }

function taskNodeIcon(node) {
  const type = String(node.type || "");
  if (type === "ev_battery_support") return TASK_NODE_ICONS.battery;
  if (type.startsWith("price")) return TASK_NODE_ICONS.price;
  if (type.startsWith("ev_")) return TASK_NODE_ICONS.ev;
  if (type.startsWith("battery")) return TASK_NODE_ICONS.battery;
  if (type.startsWith("schedule") || type === "time_window") return TASK_NODE_ICONS.schedule;
  if (type === "notify") return TASK_NODE_ICONS.notify;
  if (type.startsWith("plan") || type === "dlb_active") return TASK_NODE_ICONS.plan;
  if (type.startsWith("hp_")) return TASK_NODE_ICONS.hp;
  if (type.startsWith("grid")) return TASK_NODE_ICONS.grid;
  if (type === "pv_above") return TASK_NODE_ICONS.pv;
  return TASK_NODE_ICONS.asset;
}

function taskNodeSummary(node) {
  const spec = taskSpec(node.type);
  if (!spec) return "onbekende kaart";
  const parts = [];
  for (const arg of spec.args || []) {
    const value = node.args && Object.prototype.hasOwnProperty.call(node.args, arg.name) ? node.args[arg.name] : arg.default;
    if (value === undefined || value === null || value === "") continue;
    if (arg.type === "weekdays" && Array.isArray(value)) {
      parts.push(value.map((day) => TASK_DAY_LABELS[day] || day).join(""));
    } else if (arg.type === "asset") {
      const asset = (state.tasks.assets || []).find((item) => item.id === String(value));
      parts.push(asset ? asset.name : value);
    } else if (arg.type === "enum") {
      const option = (arg.options || []).find((item) => String(item.value) === String(value));
      parts.push(option ? option.label : value);
    } else if (arg.unit) {
      const digits = arg.type === "integer" || Number.isInteger(Number(value)) ? 0 : 1;
      parts.push(`${num(value, digits)} ${arg.unit}`);
    } else {
      parts.push(String(value));
    }
    if (parts.length >= 2) break;
  }
  if (spec.kind === "condition" && node.for_s) parts.push(`≥ ${Math.round(Number(node.for_s) / 60)} min`);
  if (spec.kind === "condition" && node.negate) parts.unshift("niet");
  return parts.filter(Boolean).join(" · ") || spec.description || "";
}

function taskRoots(draft) {
  const targets = new Set((draft.edges || []).map((edge) => edge.target));
  return (draft.nodes || []).filter((node) => !targets.has(node.id));
}

function taskStartPosition(draft) {
  if (draft.kind !== "policy") return { x: 0, y: 0 };
  const roots = taskRoots(draft);
  if (!roots.length) return { x: 80, y: 120 };
  const minX = Math.min(...roots.map((node) => node.x));
  const minY = Math.min(...roots.map((node) => node.y));
  const avgY = roots.reduce((sum, node) => sum + node.y, 0) / roots.length;
  if (minX >= 320) return { x: minX - 300, y: avgY };
  // Oude lineaire taken beginnen op x=40; zet de start dan boven de eerste kaart.
  return { x: Math.max(20, minX + 20), y: Math.max(20, minY - 200) };
}

function taskPortHasEdge(draft, source, port) {
  return (draft.edges || []).some((edge) => edge.source === source && edge.port === port);
}

function taskNodeAt(draft, nodeId) {
  return (draft.nodes || []).find((node) => node.id === nodeId) || null;
}

function nextCardId() {
  const draft = taskDraft();
  const used = new Set((draft?.nodes || []).map((node) => node.id));
  let index = 1;
  while (used.has(`c${index}`)) index += 1;
  return `c${index}`;
}

function openTaskEditor(taskId, isNew) {
  if (state.role !== "admin") return;
  state.tasks.view = { scale: 0.9, x: 30, y: 20, selected: null, selectedEdge: null, fitted: false };
  if (!isNew) {
    const task = (state.tasks.items || []).find((item) => item.id === taskId);
    if (!task) return;
    state.tasks.draft = taskPayload(task);
    state.tasks.editorNew = false;
  } else {
    state.tasks.draft = {
      id: "", name: "", description: "", kind: "policy", enabled: true, run_without_planner: false, priority: 50,
      nodes: [], edges: [], cooldown_s: 0,
    };
    state.tasks.editorNew = true;
  }
  selectTaskCard();
  renderTaskEditor();
}

function closeTaskEditor() {
  state.tasks.draft = null;
  state.tasks.editorNew = false;
  state.tasks.view.selected = null;
  state.tasks.view.selectedEdge = null;
  state.tasks.connection = null;
  selectTaskCard();
  renderTaskEditor();
}

function renderTaskEditor() {
  const host = $("#taskEditor");
  if (!host) return;
  const draft = taskDraft();
  const saveBtn = $("#taskSaveBtn");
  const simBtn = $("#taskSimulateBtn");
  const titleEl = $("#taskTitle");
  const savedEl = $("#taskSavedAt");
  const inspector = $("#taskInspector");
  if (!draft) {
    host.innerHTML = `<div class="tasks-empty"><p class="muted">Selecteer een regel of maak een nieuwe.</p></div>`;
    if (titleEl) titleEl.textContent = "—";
    if (savedEl) savedEl.textContent = "";
    if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = "Activeren"; }
    if (simBtn) simBtn.disabled = true;
    if (inspector) inspector.innerHTML = "";
    return;
  }
  const activate = state.tasks.editorNew || !draft.enabled;
  const rootAddBlocked = draft.kind === "event"
    && draft.nodes.some((node) => taskSpec(node.type)?.kind === "trigger");
  if (saveBtn) {
    saveBtn.textContent = activate ? "Activeren" : "Opslaan";
    saveBtn.disabled = state.role !== "admin";
  }
  if (simBtn) simBtn.disabled = false;
  if (titleEl) titleEl.textContent = draft.name || (state.tasks.editorNew ? "Nieuwe regel" : "Naamloze regel");
  if (savedEl) {
    const plannerOff = (state.status?.strategy || state.config?.optimizer?.strategy) === "off";
    const gate = plannerOff
      ? (draft.run_without_planner ? "planner uit · werkt wel" : "planner uit · inactief")
      : (draft.enabled ? "aan" : "gepauzeerd");
    savedEl.textContent = `${gate} · ${draft.nodes.length} knopen`;
  }
  host.innerHTML = `
    <div class="task-editor">
      <div class="task-canvas-toolbar">
        <button class="secondary-btn compact" type="button" data-canvas-add="root" ${rootAddBlocked ? 'disabled title="Een gebeurtenis heeft al een Als-kaart; voeg kaarten toe via een uitgang."' : ""}>+ Kaart toevoegen</button>
        <span class="task-canvas-hint">Sleep kaarten · klik op een poort om te verbinden · klik op een kaart om in te stellen</span>
        <span class="task-canvas-hint-mobile">Sleep om te pannen · tik op een poort om te vertakken</span>
      </div>
      <div class="task-canvas-shell">
        <div class="task-canvas" id="taskCanvas">
          <div class="task-canvas-world" id="taskCanvasWorld">
            <svg class="task-canvas-edges" id="taskCanvasEdges" viewBox="0 0 14000 4000" preserveAspectRatio="none"></svg>
            <div id="taskCanvasNodes"></div>
          </div>
        </div>
        <div class="task-canvas-foot">
          <span id="taskCanvasStats">—</span>
          <span class="task-canvas-legend"><span><i class="true"></i>Ja</span><span><i class="false"></i>Nee</span><span><i class="error"></i>Onbekend</span></span>
        </div>
        <div class="task-canvas-zoom">
          <button class="secondary-btn compact" type="button" data-canvas-zoom="out" title="Uitzoomen">−</button>
          <span id="taskZoomLabel">100%</span>
          <button class="secondary-btn compact" type="button" data-canvas-zoom="in" title="Inzoomen">+</button>
          <button class="secondary-btn compact" type="button" data-canvas-zoom="fit">Passend</button>
        </div>
      </div>
      <div id="taskEditorErrors" class="task-editor-errors"></div>
    </div>`;
  renderTaskCanvas();
  if (!state.tasks.view.fitted) {
    state.tasks.view.fitted = true;
    requestAnimationFrame(fitTaskCanvas);
  }
}

function renderTaskCanvas() {
  const draft = taskDraft();
  const world = $("#taskCanvasWorld");
  if (!draft || !world) return;
  applyCanvasTransform();
  const html = [];
  if (draft.kind === "policy") {
    const start = taskStartPosition(draft);
    html.push(renderStartNode(start, !draft.nodes.length));
  }
  const hasTrigger = draft.nodes.some((node) => (taskSpec(node.type)?.kind) === "trigger");
  if (draft.kind === "event" && !hasTrigger) {
    html.push(renderStartNode({ x: 80, y: 120 }, true, "Voeg een Als-kaart toe"));
  }
  html.push(...draft.nodes.map((node) => renderTaskNode(node)));
  $("#taskCanvasNodes").innerHTML = html.join("");
  drawTaskEdges();
  renderTaskInspector();
  const stats = $("#taskCanvasStats");
  if (stats) stats.textContent = `${draft.nodes.length} knopen · ${(draft.edges || []).length} verbindingen`;
  const label = $("#taskZoomLabel");
  if (label) label.textContent = `${Math.round(state.tasks.view.scale * 100)}%`;
}

function renderStartNode(position, empty, label = "Start") {
  return `
    <div class="task-node task-node-start" data-canvas-add="root" title="Kaart toevoegen"
      style="left:${position.x}px;top:${position.y}px">
      <div class="task-node-head">
        <span class="task-node-icon start">▶</span>
        <div class="task-node-text"><span class="task-node-role">START</span><strong>${esc(label)}</strong><small>${empty ? "Voeg je eerste kaart toe" : "Begin van het beleid"}</small></div>
      </div>
      <span class="task-port out next" style="top:50px"></span>
    </div>`;
}

function renderTaskNode(node) {
  const spec = taskSpec(node.type);
  const role = spec?.kind || "unknown";
  const selected = state.tasks.view.selected === node.id ? "selected" : "";
  const ports = role === "condition"
    ? ["true", "false", "error"].map((port) => renderTaskPort(node, port)).join("")
    : renderTaskPort(node, "next");
  return `
    <div class="task-node role-${role} ${selected}" data-node-id="${esc(node.id)}"
      title="${esc(`${spec?.label || node.type}: ${taskNodeSummary(node)}`)}"
      style="left:${node.x}px;top:${node.y}px">
      <div class="task-node-head">
        <span class="task-node-icon role-${role}">${esc(taskNodeIcon(node))}</span>
        <div class="task-node-text"><span class="task-node-role">${TASK_ROLE_LABELS[role] || "KAART"}</span><strong>${esc(spec?.label || node.type)}</strong><small>${esc(taskNodeSummary(node))}</small></div>
      </div>
      <span class="task-port in"></span>
      ${ports}
    </div>`;
}

function renderTaskPort(node, port) {
  const y = TASK_PORT_Y[port] ?? 56;
  const connected = taskPortHasEdge(taskDraft(), node.id, port);
  const label = TASK_PORT_LABEL[port] || "";
  return `
    <span class="task-port-label ${port}" style="top:${y - 7}px">${label}</span>
    <button class="task-port out ${port} ${connected ? "connected" : ""}" type="button"
      style="top:${y - 6}px" data-port-source="${esc(node.id)}" data-port="${port}"
      title="${connected ? "Deze uitgang is al verbonden" : "Kaart toevoegen aan deze uitgang"}"></button>`;
}

function taskEdgeCurve(source, port, target) {
  const sx = Number(source.x) + TASK_NODE_WIDTH;
  const sy = Number(source.y) + (TASK_PORT_Y[port] ?? 56);
  const tx = Number(target.x);
  const ty = Number(target.y) + 56;
  const dx = Math.max(50, Math.abs(tx - sx) * 0.45);
  const d = `M ${sx} ${sy} C ${sx + dx} ${sy}, ${tx - dx} ${ty}, ${tx} ${ty}`;
  return { d, sx, sy };
}

function taskEdgePath(source, port, target, virtual = false) {
  const { d } = taskEdgeCurve(source, port, target);
  const cls = virtual ? "task-edge virtual" : `task-edge port-${port}`;
  return `<path class="${cls}" d="${d}" />`;
}

function drawTaskEdges() {
  const svg = $("#taskCanvasEdges");
  const draft = taskDraft();
  if (!svg || !draft) return;
  const paths = [];
  (draft.edges || []).forEach((edge, index) => {
    const source = taskNodeAt(draft, edge.source);
    const target = taskNodeAt(draft, edge.target);
    if (!source || !target) return;
    const { d } = taskEdgeCurve(source, edge.port, target);
    const selected = state.tasks.view.selectedEdge === index ? "selected" : "";
    paths.push(`<path class="task-edge-hit" data-edge-index="${index}" d="${d}" />`);
    paths.push(`<path class="task-edge port-${edge.port} ${selected}" d="${d}" />`);
  });
  if (state.tasks.connection) {
    const { source, port, x, y } = state.tasks.connection;
    const node = taskNodeAt(draft, source);
    if (node) {
      const sx = Number(node.x) + TASK_NODE_WIDTH;
      const sy = Number(node.y) + (TASK_PORT_Y[port] ?? 56);
      const dx = Math.max(40, Math.abs(x - sx) * 0.45);
      paths.push(`<path class="task-edge temp port-${port}" d="M ${sx} ${sy} C ${sx + dx} ${sy}, ${x - dx} ${y}, ${x} ${y}" />`);
    }
  }
  if (draft.kind === "policy") {
    const start = taskStartPosition(draft);
    for (const root of taskRoots(draft)) {
      paths.push(taskEdgePath({ ...start }, "next", root, true));
    }
  }
  svg.innerHTML = paths.join("");
}

function canvasWorldPoint(clientX, clientY) {
  const canvas = $("#taskCanvas");
  if (!canvas) return { x: 0, y: 0 };
  const rect = canvas.getBoundingClientRect();
  const view = state.tasks.view;
  return {
    x: (clientX - rect.left - view.x) / view.scale,
    y: (clientY - rect.top - view.y) / view.scale,
  };
}

function renderTaskInspector() {
  const host = $("#taskInspector");
  const draft = taskDraft();
  if (!host) return;
  if (!draft) { host.innerHTML = ""; return; }
  if (state.tasks.view.selectedEdge !== null && state.tasks.view.selectedEdge !== undefined) {
    const edge = (draft.edges || [])[state.tasks.view.selectedEdge];
    if (!edge) {
      state.tasks.view.selectedEdge = null;
    } else {
      const source = taskNodeAt(draft, edge.source);
      const target = taskNodeAt(draft, edge.target);
      const sourceSpec = source ? taskSpec(source.type) : null;
      const targetSpec = target ? taskSpec(target.type) : null;
      host.innerHTML = `
        <div class="inspector">
          <div class="inspector-head"><div><span class="eyebrow">Verbinding</span><h2>Uitgang</h2></div></div>
          <p class="inspector-sub">${esc(sourceSpec?.label || edge.source)} · ${esc(taskPortLabel(edge.port))} → ${esc(targetSpec?.label || edge.target)}</p>
          <div class="inspector-actions">
            <button class="danger-btn compact" type="button" data-edge-remove="1">Verwijderen</button>
            <button class="secondary-btn compact" type="button" data-inspector-close>Sluiten</button>
          </div>
          <p class="form-note">Klik op een andere verbinding om die te selecteren.</p>
        </div>`;
      return;
    }
  }
  const node = draft.nodes.find((item) => item.id === state.tasks.view.selected);
  if (!node) { renderTaskSettings(host, draft); return; }
  const spec = taskSpec(node.type);
  if (!spec) { host.innerHTML = `<div class="inspector"><p class="muted">Onbekende kaart.</p></div>`; return; }
  const args = (spec.args || []).map((arg) => renderTaskArg(node, arg)).join("");
  const isCondition = spec.kind === "condition";
  const negate = isCondition
    ? `<label class="task-check"><input type="checkbox" data-card-negate="${esc(node.id)}" ${node.negate ? "checked" : ""}> niet</label>`
    : "";
  const dwell = isCondition && spec.supports_for
    ? `<div class="task-dwell"><input type="number" min="0" max="1440" step="1" data-card-for="${esc(node.id)}" value="${node.for_s ? Math.round(Number(node.for_s) / 60) : ""}" placeholder="0"><span>minuten achtereen</span></div>`
    : "";
  const trace = (state.tasks.status?.traces || []).find((item) => item.task_id === draft.id);
  const entry = (trace?.path || []).find((item) => item.node_id === node.id);
  let log = `<p class="muted small">Nog geen uitvoer in de laatste ronde.</p>`;
  if (entry) {
    const result = entry.result === true ? "waar" : entry.result === false ? "onwaar" : entry.result === null ? "onbekend" : "";
    log = `<div class="log-row"><span class="log-time">${timeLabel(state.tasks.status?.at)}</span><strong>${esc(entry.label || spec.label)}</strong>${result ? `<em>${result}</em>` : ""}</div>`;
  }
  host.innerHTML = `
    <div class="inspector">
      <div class="inspector-head">
        <div><span class="eyebrow">Knooppunt</span><h2>${esc(spec.label)}</h2></div>
        <span class="inspector-badge ${spec.kind}">${TASK_ROLE_LABELS[spec.kind] || "KAART"}</span>
      </div>
      <p class="inspector-sub">${esc(spec.description || "")}</p>
      <div class="inspector-fields">${args}${negate}${dwell}</div>
      <div class="inspector-log"><p class="eyebrow">Uitvoerlog</p>${log}</div>
      <div class="inspector-actions">
        <button class="secondary-btn compact" type="button" data-node-duplicate="${esc(node.id)}">Dupliceren</button>
        <button class="danger-btn compact" type="button" data-node-remove="${esc(node.id)}">Verwijderen</button>
      </div>
    </div>`;
}

function renderTaskSettings(host, draft) {
  const isEvent = draft.kind === "event";
  host.innerHTML = `
    <div class="inspector">
      <div class="inspector-head"><div><span class="eyebrow">Taak</span><h2>Instellingen</h2></div></div>
      <div class="inspector-fields">
        <label class="inspector-field"><span>Naam</span>
          <input data-task-field="name" value="${esc(draft.name || "")}" maxlength="80" placeholder="Naam van de regel">
        </label>
        <label class="inspector-field"><span>Soort</span>
          <select data-task-field="kind">
            <option value="policy" ${draft.kind === "policy" ? "selected" : ""}>Beleid (geldt zolang)</option>
            <option value="event" ${draft.kind === "event" ? "selected" : ""}>Gebeurtenis (eenmalig)</option>
          </select>
        </label>
        <label class="inspector-field"><span>Prioriteit</span>
          <input type="number" min="0" max="100" step="1" data-task-field="priority" value="${num(draft.priority, 0)}">
        </label>
        <label class="inspector-field"><span>Omschrijving</span>
          <input data-task-field="description" value="${esc(draft.description || "")}" maxlength="300" placeholder="Optioneel">
        </label>
        ${isEvent ? `<label class="inspector-field"><span>Min. tijd tussen gebeurtenissen (s)</span>
          <input type="number" min="0" max="3600" step="5" data-task-field="cooldown" value="${num(draft.cooldown_s, 0)}">
        </label>` : ""}
        <label class="task-check"><input type="checkbox" data-task-field="enabled" ${draft.enabled ? "checked" : ""}> taak is actief</label>
        <label class="task-check"><input type="checkbox" data-task-field="run_without_planner" ${draft.run_without_planner ? "checked" : ""}> ook actief als de planner uit staat</label>
      </div>
      <div class="inspector-actions">
        ${state.tasks.editorNew ? "" : `<button class="danger-btn compact" type="button" data-task-action="delete">Verwijderen</button>`}
      </div>
      <p class="form-note">${isEvent
        ? "Een gebeurtenis start bij de Als-kaart en vuurt één keer."
        : "Een beleid wordt elke ronde opnieuw gevolgd."} ${draft.run_without_planner
        ? "Deze taak stuurt ook als de planner op Uit staat."
        : "Staat de planner op Uit, dan doet deze taak niets."}</p>
    </div>`;
}

function renderTaskArg(card, arg) {
  const value = card.args && Object.prototype.hasOwnProperty.call(card.args, arg.name) ? card.args[arg.name] : arg.default;
  const label = `<span>${esc(arg.label)}${arg.unit ? ` (${esc(arg.unit)})` : ""}</span>`;
  const attrs = `data-card-id="${esc(card.id)}" data-card-arg="${esc(arg.name)}"`;
  if (arg.type === "enum") {
    const options = (arg.options || []).map((option) => `<option value="${esc(option.value)}" ${String(value) === String(option.value) ? "selected" : ""}>${esc(option.label)}</option>`).join("");
    return `<label class="task-arg">${label}<select ${attrs}>${options}</select></label>`;
  }
  if (arg.type === "asset") {
    const options = taskAssetOptions(arg).map((asset) => `<option value="${esc(asset.id)}" ${String(value) === String(asset.id) ? "selected" : ""}>${esc(asset.name)}</option>`).join("");
    return `<label class="task-arg">${label}<select ${attrs}>${options || '<option value="">Geen geschikt apparaat</option>'}</select></label>`;
  }
  if (arg.type === "time") {
    return `<label class="task-arg">${label}<input type="time" ${attrs} value="${esc(value || "00:00")}"></label>`;
  }
  if (arg.type === "weekdays") {
    const days = Array.isArray(value) ? value : TASK_DAY_ORDER;
    return `<div class="task-arg">${label}<div class="task-weekdays">${TASK_DAY_ORDER.map((day) => `
      <label><input type="checkbox" data-card-id="${esc(card.id)}" data-card-day="${day}" ${days.includes(day) ? "checked" : ""}> ${TASK_DAY_LABELS[day]}</label>`).join("")}</div></div>`;
  }
  if (arg.type === "boolean") {
    return `<label class="task-arg">${label}<input type="checkbox" ${attrs} ${value ? "checked" : ""}></label>`;
  }
  if (arg.type === "number" || arg.type === "integer") {
    const step = arg.type === "integer" ? "1" : "any";
    return `<label class="task-arg">${label}<input type="number" step="${step}" ${arg.min !== null && arg.min !== undefined ? `min="${arg.min}"` : ""} ${arg.max !== null && arg.max !== undefined ? `max="${arg.max}"` : ""} ${attrs} value="${value ?? ""}"></label>`;
  }
  return `<label class="task-arg">${label}<input type="text" ${attrs} value="${esc(value ?? "")}" maxlength="200"></label>`;
}

function defaultCardArgs(spec) {
  const args = {};
  for (const arg of spec.args || []) {
    if (arg.default !== undefined && arg.default !== null) args[arg.name] = arg.default;
    else if (arg.type === "number" || arg.type === "integer") args[arg.name] = arg.min ?? 0;
    else if (arg.type === "boolean") args[arg.name] = false;
    else if (arg.type === "enum") args[arg.name] = arg.options?.[0]?.value ?? "";
    else if (arg.type === "asset") args[arg.name] = taskAssetOptions(arg)[0]?.id ?? "";
    else if (arg.type === "time") args[arg.name] = "00:00";
    else if (arg.type === "weekdays") args[arg.name] = [...TASK_DAY_ORDER];
    else args[arg.name] = "";
  }
  return args;
}

function applyCanvasTransform() {
  const world = $("#taskCanvasWorld");
  if (!world) return;
  const view = state.tasks.view;
  world.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
}

function fitTaskCanvas() {
  const canvas = $("#taskCanvas");
  const draft = taskDraft();
  if (!canvas || !draft) return;
  const positions = (draft.nodes || []).map((node) => ({ x: node.x, y: node.y }));
  if (draft.kind === "policy") positions.push(taskStartPosition(draft));
  if (!positions.length) {
    state.tasks.view.scale = 1;
    state.tasks.view.x = 60;
    state.tasks.view.y = 40;
    applyCanvasTransform();
    return;
  }
  const minX = Math.min(...positions.map((item) => item.x));
  const minY = Math.min(...positions.map((item) => item.y));
  const maxX = Math.max(...positions.map((item) => item.x)) + TASK_NODE_WIDTH;
  const maxY = Math.max(...positions.map((item) => item.y)) + TASK_NODE_HEIGHT;
  const width = Math.max(240, maxX - minX);
  const height = Math.max(180, maxY - minY);
  const minScale = window.innerWidth < 700 ? 0.32 : 0.45;
  const scale = clamp(Math.min((canvas.clientWidth - 40) / width, (canvas.clientHeight - 60) / height), minScale, 1.05);
  const scaledWidth = width * scale;
  state.tasks.view.scale = scale;
  state.tasks.view.x = scaledWidth > canvas.clientWidth - 40
    ? 20 - minX * scale
    : (canvas.clientWidth - scaledWidth) / 2 - minX * scale;
  state.tasks.view.y = (canvas.clientHeight - height * scale) / 2 - minY * scale;
  applyCanvasTransform();
  const label = $("#taskZoomLabel");
  if (label) label.textContent = `${Math.round(scale * 100)}%`;
}

function zoomTaskCanvas(factor, originX, originY) {
  const view = state.tasks.view;
  const next = clamp(view.scale * factor, 0.35, 1.8);
  const ratio = next / view.scale;
  view.x = originX - (originX - view.x) * ratio;
  view.y = originY - (originY - view.y) * ratio;
  view.scale = next;
  applyCanvasTransform();
  const label = $("#taskZoomLabel");
  if (label) label.textContent = `${Math.round(next * 100)}%`;
}

function selectTaskNode(nodeId) {
  state.tasks.view.selected = nodeId;
  state.tasks.view.selectedEdge = null;
  $$(".task-node[data-node-id]").forEach((element) => {
    element.classList.toggle("selected", element.dataset.nodeId === nodeId);
  });
  renderTaskInspector();
}

function openTaskPicker(mode, source = "", port = "") {
  const draft = taskDraft();
  if (!draft) return;
  if (mode === "port" && taskPortHasEdge(draft, source, port)) {
    toast("Deze uitgang is al verbonden.", "err", 3000);
    return;
  }
  if (mode === "root" && draft.kind === "event" && draft.nodes.some((node) => taskSpec(node.type)?.kind === "trigger")) {
    toast("Een gebeurtenis heeft al een Als-kaart.", "err", 3000);
    return;
  }
  state.tasks.picker = { mode, source, port, search: "" };
  const input = $("#taskPickerSearch");
  if (input) input.value = "";
  const portLabel = port === "next" ? "Volgende" : (TASK_PORT_LABEL[port] || "");
  $("#taskPickerTitle").textContent = mode === "root" ? "Kaart toevoegen" : `Vertakking ${portLabel}`;
  $("#taskPickerSub").textContent = mode === "root"
    ? (draft.kind === "event" ? "Kies de gebeurtenis die de taak start." : "Kies een voorwaarde of actie.")
    : "Kies wat er na deze uitgang gebeurt.";
  renderTaskPicker();
  $("#taskPickerModal").classList.remove("hidden");
}

function taskCardGroup(spec) {
  const type = spec.type;
  if (type.startsWith("price")) return "Prijs";
  if (type.startsWith("ev_")) return "Auto";
  if (type.startsWith("battery")) return "Accu";
  if (type.startsWith("grid") || type === "pv_above") return "Net en zon";
  if (type.startsWith("schedule") || type === "time_window") return "Tijd";
  if (type.startsWith("plan") || type === "dlb_active") return "Planning";
  if (type === "notify") return "Meldingen";
  if (type.startsWith("hp_") || type.startsWith("asset_")) return "Apparaten";
  return "Overig";
}

function renderTaskPicker() {
  const draft = taskDraft();
  const body = $("#taskPickerBody");
  if (!draft || !body) return;
  const picker = state.tasks.picker;
  const search = (picker.search || "").toLowerCase();
  let cards = (state.tasks.catalog || []).filter((card) => (card.task_kinds || []).includes(draft.kind));
  if (picker.mode === "root") {
    if (draft.kind === "event") cards = cards.filter((card) => card.kind === "trigger");
    else cards = cards.filter((card) => card.kind !== "trigger");
  } else {
    cards = cards.filter((card) => card.kind !== "trigger");
  }
  cards = cards.filter((card) => card.available !== false)
    .filter((card) => !search || `${card.label} ${card.description}`.toLowerCase().includes(search));
  if (!cards.length) {
    body.innerHTML = '<div class="task-empty">Geen kaarten gevonden. Controleer of de benodigde apparaten zijn geconfigureerd.</div>';
    return;
  }
  const order = ["Prijs", "Auto", "Accu", "Net en zon", "Planning", "Tijd", "Apparaten", "Meldingen", "Overig"];
  const groups = {};
  for (const card of cards) {
    const group = taskCardGroup(card);
    (groups[group] = groups[group] || []).push(card);
  }
  body.innerHTML = order.filter((group) => groups[group]).map((group) => `
    <div class="task-picker-group">${group}</div>
    <div class="task-picker-list">
      ${groups[group].map((card) => `<button class="task-picker-item" type="button" data-pick="${esc(card.type)}">
        <strong>${esc(card.label)}</strong>
        <small>${esc(card.description || "")}</small>
      </button>`).join("")}
    </div>`).join("");
}

function addTaskCard(type) {
  const draft = taskDraft();
  const spec = taskSpec(type);
  if (!draft || !spec) return;
  const picker = state.tasks.picker;
  let x = 80;
  let y = 120;
  if (picker.mode === "port") {
    const source = draft.nodes.find((node) => node.id === picker.source);
    if (!source) return;
    x = source.x + 340;
    y = source.y + (picker.port === "true" ? -80 : picker.port === "false" ? 80 : picker.port === "error" ? 170 : 0);
  } else {
    const canvas = $("#taskCanvas");
    if (canvas && draft.kind === "policy") {
      x = Math.max(40, (canvas.clientWidth / 2 - state.tasks.view.x) / state.tasks.view.scale - TASK_NODE_WIDTH / 2);
      y = Math.max(40, (canvas.clientHeight / 2 - state.tasks.view.y) / state.tasks.view.scale - 60);
    }
  }
  x = Math.max(0, x);
  y = Math.max(0, y);
  while (draft.nodes.some((node) => Math.abs(node.x - x) < 40 && Math.abs(node.y - y) < 40)) {
    x += 60;
    y += 20;
  }
  const node = { id: nextCardId(), type: spec.type, args: defaultCardArgs(spec), x, y };
  draft.nodes.push(node);
  if (picker.mode === "port") {
    draft.edges.push({ source: picker.source, port: picker.port, target: node.id });
  }
  state.tasks.view.selected = node.id;
  state.tasks.view.selectedEdge = null;
  $("#taskPickerModal").classList.add("hidden");
  renderTaskCanvas();
  setTimeout(() => $("#taskInspector input, #taskInspector select")?.focus(), 60);
}

function duplicateTaskNode(nodeId) {
  const draft = taskDraft();
  if (!draft) return;
  const node = draft.nodes.find((item) => item.id === nodeId);
  if (!node) return;
  const copy = JSON.parse(JSON.stringify(node));
  copy.id = nextCardId();
  copy.x = clamp(Number(node.x) + 28, 0, 13700);
  copy.y = clamp(Number(node.y) + 28, 0, 3850);
  draft.nodes.push(copy);
  state.tasks.view.selected = copy.id;
  state.tasks.view.selectedEdge = null;
  renderTaskCanvas();
}

function removeTaskNode(nodeId) {
  const draft = taskDraft();
  if (!draft) return;
  draft.nodes = draft.nodes.filter((node) => node.id !== nodeId);
  draft.edges = draft.edges.filter((edge) => edge.source !== nodeId && edge.target !== nodeId);
  if (state.tasks.view.selected === nodeId) state.tasks.view.selected = null;
  state.tasks.view.selectedEdge = null;
  renderTaskCanvas();
}

function pruneTaskNodes() {
  const draft = taskDraft();
  if (!draft) return;
  const allowed = (node) => {
    const spec = taskSpec(node.type);
    if (!spec || !(spec.task_kinds || []).includes(draft.kind)) return false;
    if (spec.kind === "trigger") return draft.kind === "event";
    if (spec.kind === "action") {
      return draft.kind === "policy" ? spec.effect !== "event" : spec.effect === "event";
    }
    return true;
  };
  const kept = [];
  let triggerSeen = false;
  for (const node of draft.nodes) {
    if (!allowed(node)) continue;
    const spec = taskSpec(node.type);
    if (spec?.kind === "trigger") {
      if (triggerSeen) continue;
      triggerSeen = true;
    }
    kept.push(node);
  }
  const ids = new Set(kept.map((node) => node.id));
  draft.nodes = kept;
  draft.edges = draft.edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target));
  if (state.tasks.view.selected && !ids.has(state.tasks.view.selected)) {
    state.tasks.view.selected = null;
  }
}

function onEditorClick(event) {
  const add = event.target.closest("[data-canvas-add]");
  if (add) {
    state.tasks.suppressClick = false;
    openTaskPicker("root");
    return;
  }
  const zoom = event.target.closest("[data-canvas-zoom]");
  if (zoom) {
    state.tasks.suppressClick = false;
    const canvas = $("#taskCanvas");
    if (zoom.dataset.canvasZoom === "fit") {
      fitTaskCanvas();
    } else {
      const factor = zoom.dataset.canvasZoom === "in" ? 1.15 : 0.87;
      zoomTaskCanvas(factor, canvas ? canvas.clientWidth / 2 : 0, canvas ? canvas.clientHeight / 2 : 0);
    }
    return;
  }
  if (state.tasks.suppressClick) {
    state.tasks.suppressClick = false;
    // Alleen de synthetische klik binnen het canvas (na een poort- of
    // verbindingsactie) onderdrukken; knoppen in de toolbar moeten altijd
    // blijven werken.
    if (event.target.closest("#taskCanvas")) return;
  }
  const edgeHit = event.target.closest("[data-edge-index]");
  if (edgeHit) {
    event.preventDefault();
    state.tasks.view.selectedEdge = Number(edgeHit.dataset.edgeIndex);
    state.tasks.view.selected = null;
    renderTaskCanvas();
    return;
  }
  const port = event.target.closest("[data-port]");
  if (port) {
    event.preventDefault();
    const draft = taskDraft();
    if (draft && taskPortHasEdge(draft, port.dataset.portSource, port.dataset.port)) {
      toast("Deze uitgang is al verbonden.", "err", 3000);
      return;
    }
    openTaskPicker("port", port.dataset.portSource, port.dataset.port);
    return;
  }
  const duplicate = event.target.closest("[data-node-duplicate]");
  if (duplicate) { duplicateTaskNode(duplicate.dataset.nodeDuplicate); return; }
  const remove = event.target.closest("[data-node-remove]");
  if (remove) { removeTaskNode(remove.dataset.nodeRemove); return; }
  if (event.target.closest("[data-inspector-close]")) {
    selectTaskNode(null);
    renderTaskInspector();
    return;
  }
  const removeEdge = event.target.closest("[data-edge-remove]");
  if (removeEdge) {
    const draft = taskDraft();
    const index = state.tasks.view.selectedEdge;
    if (draft && index !== null && index !== undefined && draft.edges[index]) {
      draft.edges.splice(index, 1);
      state.tasks.view.selectedEdge = null;
      renderTaskCanvas();
    }
    return;
  }
  const action = event.target.closest("[data-task-action]")?.dataset.taskAction;
  if (action) {
    if (action === "cancel") { closeTaskEditor(); return; }
    if (action === "delete") {
      const draft = taskDraft();
      if (draft && !state.tasks.editorNew) {
        closeTaskEditor();
        deleteTaskById(draft.id);
      }
      return;
    }
    if (action === "save") { saveTaskDraft(); return; }
    if (action === "test") { testTaskDraft(); }
    return;
  }
  if (event.target.closest("#taskCanvas") && !event.target.closest(".task-node")) {
    state.tasks.view.selected = null;
    state.tasks.view.selectedEdge = null;
    renderTaskCanvas();
  }
}

function onEditorPointerDown(event) {
  if (event.button !== 0) return;
  const portElement = event.target.closest("[data-port]");
  if (portElement) {
    startPortConnection(event, portElement);
    return;
  }
  if (event.target.closest("button")) return;
  const nodeElement = event.target.closest(".task-node[data-node-id]");
  const canvas = $("#taskCanvas");
  if (!nodeElement || !canvas) {
    if (event.target.closest("#taskCanvas")) startCanvasPan(event);
    return;
  }
  const draft = taskDraft();
  const node = draft?.nodes.find((item) => item.id === nodeElement.dataset.nodeId);
  if (!draft || !node) return;
  event.preventDefault();
  const startX = event.clientX;
  const startY = event.clientY;
  const originX = node.x;
  const originY = node.y;
  let moved = false;
  const onMove = (moveEvent) => {
    const dx = (moveEvent.clientX - startX) / state.tasks.view.scale;
    const dy = (moveEvent.clientY - startY) / state.tasks.view.scale;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) moved = true;
    node.x = clamp(originX + dx, 0, 13700);
    node.y = clamp(originY + dy, 0, 3850);
    nodeElement.style.left = `${node.x}px`;
    nodeElement.style.top = `${node.y}px`;
    drawTaskEdges();
  };
  const onUp = () => {
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    if (!moved) selectTaskNode(node.id);
  };
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
}

function taskConnectionError(sourceId, port, targetId) {
  const draft = taskDraft();
  if (!draft) return "Geen taak.";
  const source = taskNodeAt(draft, sourceId);
  const target = taskNodeAt(draft, targetId);
  if (!source || !target) return "Onbekende kaart.";
  if (source.id === target.id) return "Een kaart kan niet naar zichzelf verwijzen.";
  const sourceSpec = taskSpec(source.type);
  const targetSpec = taskSpec(target.type);
  if (!sourceSpec || !targetSpec) return "Onbekende kaart.";
  if (sourceSpec.kind === "trigger" && port !== "next") return "De Als-kaart heeft alleen een volgende-uitgang.";
  if (sourceSpec.kind === "action" && port !== "next") return "Een actie heeft alleen een volgende-uitgang.";
  if (sourceSpec.kind === "condition" && !["true", "false", "error"].includes(port)) return "Ongeldige uitgang.";
  if (targetSpec.kind === "trigger") return "De Als-kaart kan geen inkomende verbinding hebben.";
  if (taskPortHasEdge(draft, sourceId, port)) return "Deze uitgang is al verbonden.";
  if ((draft.edges || []).some((edge) => edge.target === targetId)) return "Deze kaart heeft al een inkomende verbinding.";
  const visited = new Set();
  const stack = [targetId];
  while (stack.length) {
    const id = stack.pop();
    if (id === sourceId) return "Deze verbinding zou een lus maken.";
    if (visited.has(id)) continue;
    visited.add(id);
    for (const edge of draft.edges || []) if (edge.source === id) stack.push(edge.target);
  }
  return "";
}

function connectTaskNodes(sourceId, port, targetId) {
  const draft = taskDraft();
  if (!draft) return;
  const error = taskConnectionError(sourceId, port, targetId);
  if (error) { toast(error, "err", 3500); return; }
  draft.edges.push({ source: sourceId, port, target: targetId });
  state.tasks.view.selected = targetId;
  state.tasks.view.selectedEdge = null;
  renderTaskCanvas();
  toast("Verbinding gemaakt.");
}

function startPortConnection(event, portElement) {
  const draft = taskDraft();
  if (!draft) return;
  const source = portElement.dataset.portSource;
  const port = portElement.dataset.port;
  if (!source || !port) return;
  if (taskPortHasEdge(draft, source, port)) {
    state.tasks.suppressClick = true;
    setTimeout(() => { state.tasks.suppressClick = false; }, 250);
    toast("Deze uitgang is al verbonden.", "err", 3000);
    return;
  }
  event.preventDefault();
  const startPoint = canvasWorldPoint(event.clientX, event.clientY);
  state.tasks.connection = { source, port, x: startPoint.x, y: startPoint.y, moved: false };
  const startX = event.clientX;
  const startY = event.clientY;
  const onMove = (moveEvent) => {
    const dx = moveEvent.clientX - startX;
    const dy = moveEvent.clientY - startY;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
      state.tasks.connection.moved = true;
      $("#taskCanvas")?.classList.add("connecting");
    }
    const world = canvasWorldPoint(moveEvent.clientX, moveEvent.clientY);
    state.tasks.connection.x = world.x;
    state.tasks.connection.y = world.y;
    drawTaskEdges();
  };
  const onUp = (upEvent) => {
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    $("#taskCanvas")?.classList.remove("connecting");
    const moved = Boolean(state.tasks.connection?.moved);
    const targetElement = moved
      ? document.elementFromPoint(upEvent.clientX, upEvent.clientY)?.closest(".task-node[data-node-id]")
      : null;
    state.tasks.connection = null;
    state.tasks.suppressClick = true;
    setTimeout(() => { state.tasks.suppressClick = false; }, 250);
    if (!moved) {
      openTaskPicker("port", source, port);
      return;
    }
    if (!targetElement) {
      drawTaskEdges();
      toast("Sleep naar een kaart om te verbinden.", "err", 3000);
      return;
    }
    const error = taskConnectionError(source, port, targetElement.dataset.nodeId);
    if (error) {
      drawTaskEdges();
      toast(error, "err", 3500);
      return;
    }
    connectTaskNodes(source, port, targetElement.dataset.nodeId);
  };
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
  drawTaskEdges();
}

function startCanvasPan(event) {
  const canvas = $("#taskCanvas");
  if (!canvas) return;
  event.preventDefault();
  const startX = event.clientX;
  const startY = event.clientY;
  const originX = state.tasks.view.x;
  const originY = state.tasks.view.y;
  const onMove = (moveEvent) => {
    state.tasks.view.x = originX + (moveEvent.clientX - startX);
    state.tasks.view.y = originY + (moveEvent.clientY - startY);
    applyCanvasTransform();
  };
  const onUp = () => {
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
  };
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
}

function onEditorWheel(event) {
  if (!event.target.closest("#taskCanvas")) return;
  event.preventDefault();
  const canvas = $("#taskCanvas");
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  const originX = event.clientX - rect.left;
  const originY = event.clientY - rect.top;
  zoomTaskCanvas(event.deltaY < 0 ? 1.1 : 0.9, originX, originY);
}

function onEditorInput(event) {
  const draft = taskDraft();
  if (!draft) return;
  const field = event.target.closest("[data-task-field]")?.dataset.taskField;
  if (field === "name" || field === "description") {
    draft[field] = event.target.value;
    return;
  }
  const cardId = event.target.dataset.cardId;
  const arg = event.target.dataset.cardArg;
  if (cardId && arg) {
    updateTaskArg(cardId, arg, event.target);
  }
}

function onEditorChange(event) {
  const draft = taskDraft();
  if (!draft) return;
  const target = event.target;
  const field = target.closest("[data-task-field]")?.dataset.taskField;
  if (field) {
    if (field === "kind") {
      draft.kind = target.value;
      pruneTaskNodes();
      state.tasks.view.fitted = false;
      renderTaskEditor();
      return;
    }
    if (field === "priority") draft.priority = clamp(taskNumber(target.value, 50), 0, 100);
    else if (field === "cooldown") draft.cooldown_s = clamp(taskNumber(target.value, 0), 0, 3600);
    else if (field === "enabled") draft.enabled = target.checked;
    else if (field === "run_without_planner") draft.run_without_planner = target.checked;
    return;
  }
  const cardId = target.dataset.cardId;
  if (!cardId) return;
  const node = taskNodeAt(draft, cardId);
  if (!node) return;
  if (target.dataset.cardDay) {
    const day = target.dataset.cardDay;
    const days = Array.isArray(node.args.days) ? [...node.args.days] : [];
    node.args.days = target.checked ? [...new Set([...days, day])] : days.filter((item) => item !== day);
    updateTaskNodeSummary(cardId);
    return;
  }
  if (target.dataset.cardNegate !== undefined && target.dataset.cardNegate !== "") {
    node.negate = target.checked;
    updateTaskNodeSummary(cardId);
    return;
  }
  if (target.dataset.cardFor !== undefined && target.dataset.cardFor !== "") {
    const minutes = taskNumber(target.value, 0);
    node.for_s = minutes > 0 ? Math.round(minutes * 60) : null;
    updateTaskNodeSummary(cardId);
    return;
  }
  if (target.dataset.cardArg) {
    updateTaskArg(cardId, target.dataset.cardArg, target);
  }
}

function updateTaskArg(cardId, argName, target) {
  const draft = taskDraft();
  const node = draft ? taskNodeAt(draft, cardId) : null;
  if (!node) return;
  const spec = taskSpec(node.type);
  const argSpec = (spec?.args || []).find((item) => item.name === argName);
  if (!argSpec) return;
  if (!node.args) node.args = {};
  if (argSpec.type === "number" || argSpec.type === "integer") node.args[argName] = taskNumber(target.value, 0);
  else if (argSpec.type === "boolean") node.args[argName] = target.checked;
  else node.args[argName] = target.value;
  updateTaskNodeSummary(cardId);
}

function updateTaskNodeSummary(cardId) {
  const draft = taskDraft();
  const node = draft ? taskNodeAt(draft, cardId) : null;
  if (!node) return;
  const summary = document.querySelector(`.task-node[data-node-id="${CSS.escape(cardId)}"] .task-node-text small`);
  if (summary) summary.textContent = taskNodeSummary(node);
}

function taskPayload(task) {
  return {
    id: task.id,
    name: task.name,
    description: task.description || "",
    kind: task.kind,
    enabled: Boolean(task.enabled),
    run_without_planner: Boolean(task.run_without_planner),
    priority: taskNumber(task.priority, 50),
    nodes: (task.nodes || []).map((node) => ({
      id: node.id,
      type: node.type,
      args: node.args || {},
      x: taskNumber(node.x, 0),
      y: taskNumber(node.y, 0),
      for_s: node.for_s === null || node.for_s === undefined ? null : taskNumber(node.for_s, 0),
      negate: Boolean(node.negate),
    })),
    edges: (task.edges || []).map((edge) => ({ source: edge.source, port: edge.port, target: edge.target })),
    cooldown_s: taskNumber(task.cooldown_s, 0),
  };
}

async function saveTaskDraft() {
  const draft = taskDraft();
  if (!draft) return;
  draft.name = String(draft.name || "").trim();
  if (!draft.name) { showTaskEditorErrors(["Geef de taak een naam."]); return; }
  if (!draft.id) draft.id = uniqueTaskId(taskSlug(draft.name));
  const payload = taskPayload(draft);
  try {
    if (state.tasks.editorNew) await api("tasks", { method: "POST", body: payload });
    else await api(`tasks/${payload.id}`, { method: "PUT", body: payload });
    await loadTasks(true);
    if ((state.tasks.items || []).some((item) => item.id === payload.id)) openTaskEditor(payload.id, false);
    toast("Taak opgeslagen.");
  } catch (error) {
    showTaskEditorErrors(String(error.message || error).split("; "));
  }
}

function showTaskEditorErrors(errors) {
  const host = $("#taskEditorErrors");
  if (!host) return;
  host.innerHTML = errors.length
    ? `<div class="banner" style="margin-top:0"><div><strong>Niet opgeslagen:</strong><ul class="task-errors">${errors.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div></div>`
    : "";
}

async function testTaskDraft() {
  const draft = taskDraft();
  if (!draft) return;
  const payload = taskPayload(draft);
  if (!payload.id) payload.id = "concept";
  if (!payload.name) payload.name = "Concept";
  try {
    const data = await api("tasks/test", { method: "POST", body: { task: payload } });
    showTaskResult(data, draft.name || "Concept", null);
  } catch (error) {
    showTaskEditorErrors(String(error.message || error).split("; "));
  }
}

function taskPortLabel(port) {
  return TASK_PORT_LABEL[port] || port || "";
}

function showTaskResult(data, title, trace) {
  const body = $("#taskResultBody");
  if (!body) return;
  $("#taskResultTitle").textContent = title || "Uitleg";
  $("#taskResultSub").textContent = "Wat zou deze taak nu doen?";
  if (!data.valid) {
    body.innerHTML = `<div class="banner" style="margin-top:0"><div><strong>De taak is nog niet geldig:</strong><ul class="task-errors">${(data.errors || []).map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div></div>`;
    $("#taskResultModal").classList.remove("hidden");
    return;
  }
  const explanation = data.explanation || {};
  const nodeRows = (explanation.nodes || []).map((item) => {
    if (item.role === "trigger") {
      return `<div class="task-result-row"><span class="ok">als</span><div>${esc(item.label)}<small>gebeurtenis</small></div></div>`;
    }
    if (item.role === "condition") {
      const result = item.result;
      const cls = result === true ? "ok" : result === false ? "bad" : "unknown";
      const label = result === true ? "waar" : result === false ? "onwaar" : "onbekend";
      const port = item.port ? ` → ${taskPortLabel(item.port)}` : "";
      return `<div class="task-result-row"><span class="${cls}">${label}</span><div>${esc(item.label)}${esc(port)}</div></div>`;
    }
    if (item.role === "action") {
      return `<div class="task-result-row"><span class="ok">dan</span><div>${esc(item.label)}</div></div>`;
    }
    return `<div class="task-result-row"><span class="unknown">?</span><div>${esc(item.label)}</div></div>`;
  }).join("");
  const fallback = (explanation.conditions || []).map((condition) => {
    const result = condition.result;
    const cls = result === true ? "ok" : result === false ? "bad" : "unknown";
    const label = result === true ? "waar" : result === false ? "onwaar" : "onbekend";
    return `<div class="task-result-row"><span class="${cls}">${label}</span><div>${esc(condition.label)}</div></div>`;
  }).join("");
  const actions = (explanation.actions || []).map((action) => `<div class="task-result-row"><span class="${explanation.matched === true ? "ok" : "unknown"}">dan</span><div>${esc(action)}</div></div>`).join("");
  body.innerHTML = `
    <p class="form-note" style="margin-top:0">${explanation.matched === true
      ? "De taak is nu actief."
      : explanation.matched === false
        ? "De taak is nu niet actief."
        : "De taak kan nu niet worden beoordeeld; er ontbreken gegevens."}</p>
    <div class="task-result-list">${nodeRows || fallback}${actions}</div>
    ${trace ? `<p class="form-note">Laatste ronde: ${esc(taskTraceText(trace))}</p>` : ""}`;
  $("#taskResultModal").classList.remove("hidden");
}

function openTaskImport() {
  if (state.role !== "admin") return;
  const text = $("#taskImportText");
  if (text) text.value = "";
  const mode = $("#taskImportMode");
  if (mode) mode.value = "add";
  const result = $("#taskImportResult");
  if (result) result.innerHTML = "";
  const file = $("#taskImportFile");
  if (file) file.value = "";
  $("#taskImportModal").classList.remove("hidden");
  setTimeout(() => text?.focus(), 60);
}

function closeTaskImport() {
  $("#taskImportModal").classList.add("hidden");
}

async function loadTaskImportFile(event) {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  try {
    const text = await file.text();
    const field = $("#taskImportText");
    if (field) field.value = text;
    renderTaskImportResult({ info: `${file.name} geladen (${text.length} tekens).` }, true);
  } catch (error) {
    renderTaskImportResult({ errors: [`Bestand lezen mislukt: ${error.message}`] }, true);
  }
}

function renderTaskImportResult(data, dryRun) {
  const host = $("#taskImportResult");
  if (!host) return;
  const errors = data.errors || [];
  if (errors.length) {
    host.innerHTML = `<div class="banner" style="margin-top:0"><div><strong>Niet geïmporteerd:</strong><ul class="task-errors">${errors.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div></div>`;
    return;
  }
  if (data.info) {
    host.innerHTML = `<p class="task-inspector-hint">${esc(data.info)}</p>`;
    return;
  }
  const tasks = data.tasks || [];
  const names = tasks.map((task) => `<li><strong>${esc(task.name)}</strong> <span class="muted">(${esc(task.id)})</span></li>`).join("");
  host.innerHTML = `<div class="task-import-ok">
    <strong>${dryRun ? "Controle gelukt" : "Geïmporteerd"}: ${data.count || tasks.length} taak/taken.</strong>
    ${data.mode === "replace" && dryRun ? '<p class="form-note">Bij importeren worden alle bestaande taken vervangen.</p>' : ""}
    <ul>${names}</ul>
  </div>`;
}

async function runTaskImport(dryRun) {
  const text = $("#taskImportText")?.value || "";
  if (!text.trim()) {
    renderTaskImportResult({ errors: ["Plak eerst YAML of kies een bestand."] }, true);
    return;
  }
  const mode = $("#taskImportMode")?.value || "add";
  if (!dryRun && mode === "replace" && !window.confirm("Alle bestaande taken worden vervangen. Doorgaan?")) return;
  try {
    const data = await api("tasks/import", {
      method: "POST",
      body: { yaml: text, mode, dry_run: dryRun },
    });
    renderTaskImportResult(data, dryRun);
    if (!dryRun) {
      toast(`${data.count} taak/taken geïmporteerd.`);
      closeTaskImport();
      await loadTasks(true);
    }
  } catch (error) {
    renderTaskImportResult({ errors: String(error.message || error).split("; ") }, true);
  }
}

function exportTasksYaml() {
  downloadServerFile("tasks/export.yaml", "kd-energy-taken.yaml").catch((error) => toast(error.message, "err", 5000));
}

async function setTasksEnabled(enabled) {
  try {
    await api("tasks/enabled", { method: "POST", body: { enabled } });
    await loadTasks(true);
    toast(enabled ? "Taken aangezet." : "Taken uitgezet.");
  } catch (error) { toast(error.message, "err", 5000); }
}

function initTasks() {
  $("#taskNewBtn")?.addEventListener("click", () => openTaskEditor(null, true));
  $("#taskSaveBtn")?.addEventListener("click", () => {
    const draft = taskDraft();
    if (draft && $("#taskSaveBtn")?.textContent === "Activeren") draft.enabled = true;
    saveTaskDraft();
  });
  $("#taskSimulateBtn")?.addEventListener("click", testTaskDraft);
  $("#taskImportBtn")?.addEventListener("click", openTaskImport);
  $("#taskExportBtn")?.addEventListener("click", exportTasksYaml);
  $("#taskImportClose")?.addEventListener("click", closeTaskImport);
  $("#taskImportCancel")?.addEventListener("click", closeTaskImport);
  $("#taskImportCheck")?.addEventListener("click", () => runTaskImport(true));
  $("#taskImportSave")?.addEventListener("click", () => runTaskImport(false));
  $("#taskImportFile")?.addEventListener("change", loadTaskImportFile);
  $("#tasksEnableBtn")?.addEventListener("click", () => setTasksEnabled(true));
  $("#taskPickerClose")?.addEventListener("click", () => $("#taskPickerModal").classList.add("hidden"));
  $("#taskResultClose")?.addEventListener("click", () => $("#taskResultModal").classList.add("hidden"));
  $("#taskPickerSearch")?.addEventListener("input", (event) => {
    state.tasks.picker.search = event.target.value;
    renderTaskPicker();
  });
  $("#taskPickerBody")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-pick]");
    if (button) addTaskCard(button.dataset.pick);
  });
  $("#taskList")?.addEventListener("click", onTaskListClick);
  $("#taskList")?.addEventListener("change", onTaskListChange);
  $("#taskTemplates")?.addEventListener("click", onTemplateClick);
  const page = $("#tab-taken");
  page?.addEventListener("click", onEditorClick);
  page?.addEventListener("change", onEditorChange);
  page?.addEventListener("input", onEditorInput);
  page?.addEventListener("pointerdown", onEditorPointerDown);
  page?.addEventListener("wheel", onEditorWheel, { passive: false });
}

document.addEventListener("DOMContentLoaded", () => {
  initNav();
  initChartLegends();
  initPlanning();
  initCosts();
  initEv();
  initTasks();
  initSettings();
  boot();
  window.addEventListener("resize", () => {
    clearTimeout(window.__resizeTimer);
    window.__resizeTimer = setTimeout(() => {
      redrawCharts();
      fitEnergyHouseScene();
    }, 180);
  });
});
