"use strict";

const TOKEN_KEY = "codex-clock.token.v3";
const CACHE_KEY = "codex-clock.cache.v3";
const PROVIDERS_CACHE_KEY = "codex-clock.providers.v1";
const MORE_AI_KEY = "codex-clock.more-ai.v1";
const NOTIFY_KEY = "codex-clock.notify.v1";

const AI_PROVIDERS = {
  antigravity: { id: "antigravity", name: "Antigravity", supported: true },
  deepseek: { id: "deepseek", name: "DeepSeek", supported: false },
};

const I18N = window.CODEX_I18N || {
  t: (key) => key,
  getLang: () => "zh-CN",
  getLocale: () => "zh-CN",
  setLang: (lang) => lang,
  applyStaticTranslations: () => {},
};
const t = (key, vars) => I18N.t(key, vars);

const el = (id) => document.getElementById(id);
const DESKTOP = new URLSearchParams(location.search).get("desktop") === "1";
if (DESKTOP) document.body.classList.add("desktop");

const dom = {
  gate: el("token-gate"),
  gateForm: el("token-form"),
  gateInput: el("token-input"),
  gateError: el("gate-error"),
  app: el("app"),
  localPage: el("page-local"),
  morePage: el("page-more"),
  settingsPage: el("page-settings"),
  tabLocal: el("tab-local"),
  tabMore: el("tab-more"),
  tabSettings: el("tab-settings"),

  localState: el("local-state"),
  localSync: el("local-sync"),
  localStatusText: el("local-status-text"),
  refresh: el("refresh"),
  refreshHint: el("refresh-hint"),
  five: {
    card: el("card-five"),
    left: el("five-left"),
    countdown: el("five-countdown"),
    reset: el("five-reset"),
    bar: el("five-bar"),
    note: el("five-note"),
  },
  week: {
    card: el("card-week"),
    left: el("week-left"),
    countdown: el("week-countdown"),
    reset: el("week-reset"),
    bar: el("week-bar"),
    note: el("week-note"),
  },

  moreTitle: el("more-title"),
  moreState: el("more-state"),
  aiSwitcher: el("ai-switcher"),
  aiSwitcherBtn: el("ai-switcher-btn"),
  aiSwitcherIcon: el("ai-switcher-icon"),
  aiSwitcherLabel: el("ai-switcher-label"),
  aiSwitcherMenu: el("ai-switcher-menu"),
  moreViewAntigravity: el("more-view-antigravity"),
  moreViewDeepseek: el("more-view-deepseek"),
  agSync: el("ag-sync"),
  agStatusText: el("ag-status-text"),
  agRefresh: el("ag-refresh"),
  agRefreshHint: el("ag-refresh-hint"),
  agSourceNote: el("ag-source-note"),
  agFive: {
    card: el("ag-card-five"),
    left: el("ag-five-left"),
    countdown: el("ag-five-countdown"),
    reset: el("ag-five-reset"),
    bar: el("ag-five-bar"),
    note: el("ag-five-note"),
  },
  agWeek: {
    card: el("ag-card-week"),
    left: el("ag-week-left"),
    countdown: el("ag-week-countdown"),
    reset: el("ag-week-reset"),
    bar: el("ag-week-bar"),
    note: el("ag-week-note"),
  },
  dsOptionSub: el("ds-option-sub"),
  dsCardBalance: el("ds-card-balance"),
  dsCardDetail: el("ds-card-detail"),
  dsAvailTag: el("ds-avail-tag"),
  dsTotal: el("ds-total"),
  dsSubtitle: el("ds-subtitle"),
  dsBar: el("ds-bar"),
  dsNote: el("ds-note"),
  dsDetailTag: el("ds-detail-tag"),
  dsGranted: el("ds-granted"),
  dsTopped: el("ds-topped"),
  dsSourceNote: el("ds-source-note"),
  dsSync: el("ds-sync"),
  dsStatusText: el("ds-status-text"),
  dsRefresh: el("ds-refresh"),
  dsRefreshHint: el("ds-refresh-hint"),

  langSwitcher: el("lang-switcher"),
  langSwitcherBtn: el("lang-switcher-btn"),
  langSwitcherMenu: el("lang-switcher-menu"),

  notifyToggle: el("notify-toggle"),
  notifyOptions: el("notify-options"),
  notifyFive: el("notify-five"),
  notifyWeek: el("notify-week"),
  notifyPersistent: el("notify-persistent"),
  notifyNote: el("notify-note"),

  desktopResolutionCard: el("desktop-resolution-card"),
  desktopSettings: el("desktop-settings"),
  desktopSettingsNote: el("desktop-settings-note"),
  desktopResolution: el("desktop-resolution"),
  desktopResolutionApply: el("desktop-resolution-apply"),
  resolutionNote: el("resolution-note"),
};

const state = {
  token: null,
  status: null,
  providers: {},
  statusCached: false,
  providersCached: false,
  statusError: null,
  providersError: null,
  refreshing: false,
  agRefreshing: false,
  dsRefreshing: false,
  authFailed: false,
  timer: null,
  localModel: null,
  agModel: null,
  selectedAi: "antigravity",
  notify: { enabled: false, five_before: "5", week_before: "30", persistent_mobile: false },
  notifiedKeys: new Set(),
  lastPersistentMinute: "",
};

/* ------------------------------------------------------------------ utils */

function pad2(value) {
  return String(value).padStart(2, "0");
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function formatCountdown(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const hms = [hours, minutes, seconds].map(pad2).join(":");
  return days > 0 ? t("countdown.day", { days, hms }) : hms;
}

function formatDateTime(value, withSeconds = false) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const options = {
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  };
  if (withSeconds) options.second = "2-digit";
  return date.toLocaleString(I18N.getLocale(), options);
}

function formatUnix(seconds) {
  if (typeof seconds !== "number") return "—";
  return formatDateTime(new Date(seconds * 1000).toISOString());
}

function clampPercent(value) {
  if (typeof value !== "number" || Number.isNaN(value)) return null;
  return Math.min(100, Math.max(0, Math.round(value)));
}

function storageGet(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function storageSet(key, value) {
  try { localStorage.setItem(key, value); return true; } catch { return false; }
}
function storageRemove(key) {
  try { localStorage.removeItem(key); } catch { /* ignore */ }
}

/* ------------------------------------------------------------------- auth */

class AuthError extends Error {}

class TimeoutError extends Error {}

async function fetchJson(path, options = {}, timeoutMs = 8000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, { ...options, signal: controller.signal });
    if (response.status === 401) throw new AuthError("unauthorized");
    if (!response.ok) {
      const error = new Error(`${path} -> HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    return await response.json();
  } catch (error) {
    if (error.name === "AbortError") throw new TimeoutError(`${path} timed out`);
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

async function apiGet(path, timeoutMs = 5000) {
  return fetchJson(path, {
    headers: { "X-View-Token": state.token, Accept: "application/json" },
    cache: "no-store",
  }, timeoutMs);
}

async function apiPost(path, body = null, timeoutMs = 8000) {
  const options = {
    method: "POST",
    headers: { "X-View-Token": state.token, Accept: "application/json" },
  };
  if (body !== null) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  return fetchJson(path, options, timeoutMs);
}

/* ------------------------------------------------------------------ cache */

function readCache() {
  const raw = storageGet(CACHE_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || !parsed.status) return null;
    return parsed;
  } catch {
    return null;
  }
}

function writeCache() {
  if (!state.status) return;
  storageSet(CACHE_KEY, JSON.stringify({
    saved_at: Date.now(),
    status: state.status,
  }));
}

function readProvidersCache() {
  const raw = storageGet(PROVIDERS_CACHE_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed.providers === "object" ? parsed.providers : null;
  } catch {
    return null;
  }
}

function writeProvidersCache() {
  if (!state.providers || !Object.keys(state.providers).length) return;
  storageSet(PROVIDERS_CACHE_KEY, JSON.stringify({
    saved_at: Date.now(),
    providers: state.providers,
  }));
}

function readSelectedAi() {
  const saved = storageGet(MORE_AI_KEY);
  return saved && AI_PROVIDERS[saved] ? saved : "antigravity";
}

function writeSelectedAi(providerId) {
  storageSet(MORE_AI_KEY, providerId);
}

/* --------------------------------------------------------- shared quota UI */

function windowModel(window) {
  if (!window || typeof window !== "object") return null;
  const used = clampPercent(window.used_percent);
  const resetsAt = typeof window.resets_at === "number" ? window.resets_at : null;
  return {
    used,
    remaining: used === null ? null : 100 - used,
    resetsAt,
    resetsMs: resetsAt === null ? null : resetsAt * 1000,
  };
}

function isAwaiting(model, now = Date.now()) {
  return Boolean(model && model.resetsMs !== null && model.resetsMs <= now);
}

function computeQuotaState(snapshot, modelPair, cached, now = Date.now()) {
  if (!snapshot || snapshot.status === "unavailable") {
    return { state: "unavailable", label: t("state.unavailable"), note: t("state.unavailable.note") };
  }
  const models = [modelPair?.five, modelPair?.week];
  if (cached) {
    return { state: "stale", label: t("state.cached"), note: t("state.cached.note") };
  }
  if (snapshot.status === "stale") {
    return { state: "stale", label: t("state.stale"), note: t("state.stale.note") };
  }
  if (models.some((model) => isAwaiting(model, now))) {
    return { state: "awaiting_confirmation", label: t("state.awaiting"), note: t("state.awaiting.note") };
  }
  return { state: "valid", label: t("state.valid"), note: "" };
}

function applyPill(element, dataState, label) {
  element.dataset.state = dataState;
  element.textContent = label;
}

function noteFor(model, pageState, cached) {
  if (!model) return "";
  if (model.resetsMs === null) return t("quota.reset.missing");
  if (isAwaiting(model)) return t("note.awaiting");
  if (cached) return t("note.cached");
  if (pageState.state === "stale") return t("note.stale");
  return "";
}

function renderQuotaCard(refs, model, pageState, cached) {
  refs.card.classList.toggle("is-awaiting", isAwaiting(model));
  refs.countdown.classList.remove("long");
  refs.countdown.hidden = false;
  refs.bar.className = "bar-fill";

  if (!model) {
    refs.left.textContent = "—";
    refs.countdown.hidden = true;
    refs.countdown.textContent = "";
    refs.reset.textContent = t("quota.window.empty");
    refs.bar.style.width = "0%";
    refs.note.textContent = "";
    return;
  }

  refs.left.textContent = model.remaining === null ? "—" : t("quota.left", { pct: model.remaining });
  refs.bar.style.width = `${model.remaining ?? 0}%`;
  if (model.remaining !== null) {
    if (model.remaining <= 10) refs.bar.classList.add("critical");
    else if (model.remaining <= 30) refs.bar.classList.add("low");
  }

  if (model.resetsMs === null) {
    refs.countdown.hidden = true;
    refs.countdown.textContent = "";
    refs.reset.textContent = t("quota.reset.missing");
    refs.note.textContent = "";
    return;
  }

  refs.reset.textContent = t("quota.reset.at", { time: formatUnix(model.resetsAt) });
  updateQuotaCountdown(refs, model, pageState, cached);
}

function updateQuotaCountdown(refs, model, pageState, cached) {
  if (model.resetsMs === null) {
    refs.countdown.hidden = true;
    refs.countdown.textContent = "";
    refs.note.textContent = "";
    return;
  }
  refs.countdown.hidden = false;
  const remaining = model.resetsMs - Date.now();
  if (remaining > 0) {
    const text = formatCountdown(remaining);
    refs.countdown.textContent = text;
    refs.countdown.classList.toggle("long", remaining >= 86400 * 1000);
    refs.card.classList.remove("is-awaiting");
  } else {
    refs.countdown.textContent = "00:00:00";
    refs.countdown.classList.remove("long");
    refs.card.classList.add("is-awaiting");
  }
  refs.note.textContent = noteFor(model, pageState, cached);
}

function renderQuotaSnapshotView(view, snapshot, cached, error) {
  const five = windowModel(snapshot?.windows?.five_hour);
  const week = windowModel(snapshot?.windows?.weekly);
  const modelPair = { five, week };
  const pageState = computeQuotaState(snapshot, modelPair, cached);

  if (view.pill) {
    applyPill(view.pill, pageState.state, pageState.label);
    view.pill.title = pageState.note;
  }

  renderQuotaCard(view.five, five, pageState, cached);
  renderQuotaCard(view.week, week, pageState, cached);

  const lastSuccess = snapshot?.meta?.last_success_at || snapshot?.updated_at;
  view.syncTime.textContent = formatDateTime(lastSuccess, true);

  if (!snapshot) {
    view.statusText.textContent = t("sync.status.none");
  } else if (cached) {
    view.statusText.textContent = t("sync.status.cached");
  } else if (pageState.state === "awaiting_confirmation") {
    view.statusText.textContent = t("sync.status.awaiting");
  } else if (snapshot.status === "stale") {
    view.statusText.textContent = t("sync.status.stale");
  } else if (snapshot.status === "unavailable") {
    view.statusText.textContent = t("sync.status.unavailable");
  } else {
    view.statusText.textContent = "";
  }

  if (error && !snapshot) {
    view.refreshHint.textContent = t("sync.err.read", { error });
  }
  return modelPair;
}

function tickQuotaSnapshotView(view, snapshot, modelPair, cached) {
  if (!modelPair) return;
  const pageState = computeQuotaState(snapshot, modelPair, cached);
  if (modelPair.five) updateQuotaCountdown(view.five, modelPair.five, pageState, cached);
  if (modelPair.week) updateQuotaCountdown(view.week, modelPair.week, pageState, cached);

  if (!cached && snapshot?.status === "valid" && view.pill) {
    const awaiting = isAwaiting(modelPair.five) || isAwaiting(modelPair.week);
    applyPill(view.pill, awaiting ? "awaiting_confirmation" : "valid", awaiting ? t("state.awaiting") : t("state.valid"));
  }
}

/* --------------------------------------------------------------- local page */

function renderLocal() {
  state.localModel = renderQuotaSnapshotView(
    {
      pill: dom.localState,
      five: dom.five,
      week: dom.week,
      syncTime: dom.localSync,
      statusText: dom.localStatusText,
      refreshHint: dom.refreshHint,
    },
    state.status,
    state.statusCached,
    state.statusError,
  );
}

/* ------------------------------------------------------------- more AI page */

function setSwitcherOpen(open) {
  if (!dom.aiSwitcher || !dom.aiSwitcherMenu || !dom.aiSwitcherBtn) return;
  dom.aiSwitcher.classList.toggle("is-open", open);
  dom.aiSwitcherMenu.hidden = !open;
  dom.aiSwitcherBtn.setAttribute("aria-expanded", String(open));
}

function renderSwitcherChrome() {
  const provider = AI_PROVIDERS[state.selectedAi] || AI_PROVIDERS.antigravity;
  if (dom.moreTitle) dom.moreTitle.textContent = provider.name;
  if (dom.aiSwitcherLabel) dom.aiSwitcherLabel.textContent = provider.name;

  if (dom.aiSwitcherMenu && dom.aiSwitcherIcon) {
    dom.aiSwitcherIcon.className = `ai-icon-slot ${provider.id}`;
    dom.aiSwitcherIcon.replaceChildren();
    for (const option of dom.aiSwitcherMenu.querySelectorAll(".ai-option")) {
      const selected = option.dataset.provider === provider.id;
      option.classList.toggle("is-selected", selected);
      option.setAttribute("aria-selected", String(selected));
      if (selected) {
        const iconSvg = option.querySelector(".ai-option-icon svg");
        if (iconSvg) dom.aiSwitcherIcon.appendChild(iconSvg.cloneNode(true));
      }
    }
  }

  const isAntigravity = provider.id === "antigravity";
  if (dom.moreViewAntigravity) dom.moreViewAntigravity.hidden = !isAntigravity;
  if (dom.moreViewDeepseek) dom.moreViewDeepseek.hidden = isAntigravity;
}

function formatCurrency(currency, amount) {
  if (amount === null || amount === undefined || amount === "") return "—";
  const code = String(currency || "").toUpperCase();
  if (code === "CNY" || code === "RMB") return `¥ ${amount}`;
  if (code === "USD") return `$ ${amount}`;
  return code ? `${code} ${amount}` : String(amount);
}

function renderDeepSeek() {
  const ds = state.providers?.deepseek || null;
  const balance = ds?.balance || null;
  const configured = Boolean(balance?.configured);

  if (dom.dsOptionSub) {
    dom.dsOptionSub.textContent = configured ? t("more.ds.sub.configured") : t("more.ds.sub.placeholder");
  }
  if (dom.dsCardBalance) dom.dsCardBalance.classList.toggle("placeholder-card", !configured);
  if (dom.dsCardDetail) dom.dsCardDetail.classList.toggle("placeholder-card", !configured);

  if (!configured) {
    applyPill(dom.moreState, "none", t("more.ds.pill.placeholder"));
    dom.moreState.title = t("more.ds.pill.placeholder.title");
    if (dom.dsAvailTag) dom.dsAvailTag.textContent = t("more.ds.avail.placeholder");
    if (dom.dsTotal) dom.dsTotal.textContent = "¥ --.--";
    if (dom.dsSubtitle) dom.dsSubtitle.textContent = t("more.ds.subtitle.placeholder");
    if (dom.dsBar) {
      dom.dsBar.className = "bar-fill";
      dom.dsBar.style.width = "0%";
    }
    if (dom.dsNote) dom.dsNote.textContent = t("more.ds.note.placeholder");
    if (dom.dsDetailTag) dom.dsDetailTag.textContent = t("more.ds.detail_tag.placeholder");
    if (dom.dsGranted) dom.dsGranted.textContent = "—";
    if (dom.dsTopped) dom.dsTopped.textContent = "—";
    if (dom.dsSourceNote) dom.dsSourceNote.textContent = t("more.ds.source.placeholder");
    if (dom.dsSync) dom.dsSync.textContent = "—";
    if (dom.dsStatusText) dom.dsStatusText.textContent = t("more.ds.pill.placeholder");
    if (dom.dsRefresh) dom.dsRefresh.disabled = true;
    return;
  }

  const cached = state.providersCached;
  const currency = balance.currency;
  const hasBalance = balance.total_balance !== null && balance.total_balance !== undefined;
  const available = balance.is_available;

  if (!hasBalance || ds?.status === "unavailable") {
    applyPill(dom.moreState, "unavailable", t("state.unavailable"));
    dom.moreState.title = ds?.meta?.last_error || t("more.ds.pill.unavailable.title");
  } else if (cached) {
    applyPill(dom.moreState, "stale", t("state.cached"));
    dom.moreState.title = t("more.ds.pill.cached.title");
  } else if (ds?.status === "stale") {
    applyPill(dom.moreState, "stale", t("state.stale"));
    dom.moreState.title = ds?.meta?.last_error || t("more.ds.pill.stale.title");
  } else if (available === false) {
    applyPill(dom.moreState, "unavailable", t("more.ds.pill.low"));
    dom.moreState.title = t("more.ds.pill.low.title");
  } else {
    applyPill(dom.moreState, "valid", t("more.ds.pill.valid"));
    dom.moreState.title = "";
  }

  if (dom.dsAvailTag) {
    dom.dsAvailTag.textContent = available === true
      ? t("more.ds.avail.ok")
      : available === false
        ? t("more.ds.avail.low")
        : t("more.ds.avail.waiting");
  }
  if (dom.dsTotal) {
    dom.dsTotal.textContent = hasBalance ? formatCurrency(currency, balance.total_balance) : "¥ --.--";
  }
  if (dom.dsSubtitle) {
    dom.dsSubtitle.textContent = currency
      ? t("more.ds.subtitle.currency", { currency })
      : t("more.ds.subtitle.ready");
  }
  if (dom.dsBar) {
    dom.dsBar.className = "bar-fill";
    if (!hasBalance) {
      dom.dsBar.style.width = "0%";
    } else if (available === false) {
      dom.dsBar.classList.add("critical");
      dom.dsBar.style.width = "8%";
    } else {
      dom.dsBar.style.width = "100%";
    }
  }

  const lastError = ds?.meta?.last_error || "";
  if (dom.dsNote) {
    if (lastError) dom.dsNote.textContent = t("more.ds.note.error", { error: String(lastError).slice(0, 140) });
    else if (cached) dom.dsNote.textContent = t("more.ds.note.cached");
    else dom.dsNote.textContent = "";
  }
  if (dom.dsDetailTag) dom.dsDetailTag.textContent = currency || t("more.ds.detail_tag.live");
  if (dom.dsGranted) dom.dsGranted.textContent = formatCurrency(currency, balance.granted_balance);
  if (dom.dsTopped) dom.dsTopped.textContent = formatCurrency(currency, balance.topped_up_balance);
  if (dom.dsSourceNote) {
    dom.dsSourceNote.textContent = t("more.ds.source.live");
  }

  const lastSuccess = ds?.meta?.last_success_at || ds?.updated_at;
  if (dom.dsSync) dom.dsSync.textContent = formatDateTime(lastSuccess, true);
  if (dom.dsStatusText) {
    if (!hasBalance) dom.dsStatusText.textContent = t("sync.status.unqueried");
    else if (cached) dom.dsStatusText.textContent = t("sync.status.cached");
    else if (ds?.status === "stale") dom.dsStatusText.textContent = t("sync.status.stale");
    else dom.dsStatusText.textContent = "";
  }
  if (dom.dsRefresh && !state.dsRefreshing) dom.dsRefresh.disabled = false;
}

function renderMore() {
  renderSwitcherChrome();
  const provider = AI_PROVIDERS[state.selectedAi] || AI_PROVIDERS.antigravity;

  if (dom.dsOptionSub) {
    const dsConfigured = Boolean(state.providers?.deepseek?.balance?.configured);
    dom.dsOptionSub.textContent = dsConfigured ? t("more.ds.sub.configured") : t("more.ds.sub.placeholder");
  }

  if (provider.id === "deepseek") {
    renderDeepSeek();
    return;
  }

  const agSnapshot = state.providers?.antigravity || null;
  state.agModel = renderQuotaSnapshotView(
    {
      pill: dom.moreState,
      five: dom.agFive,
      week: dom.agWeek,
      syncTime: dom.agSync,
      statusText: dom.agStatusText,
      refreshHint: dom.agRefreshHint,
    },
    agSnapshot,
    state.providersCached,
    state.providersError,
  );

  if (dom.agSourceNote) {
    const lastError = agSnapshot?.meta?.last_error || "";
    if (/agy_not_found/i.test(lastError)) {
      dom.agSourceNote.textContent = t("more.ag.missing");
    } else if (lastError && agSnapshot?.status === "unavailable") {
      dom.agSourceNote.textContent = t("more.ag.error", { error: String(lastError).slice(0, 140) });
    } else if (agSnapshot?.source) {
      dom.agSourceNote.textContent = t("more.ag.source", { source: agSnapshot.source });
    } else {
      dom.agSourceNote.textContent = t("more.ag.default");
    }
  }
}

function selectAiProvider(providerId) {
  if (!AI_PROVIDERS[providerId]) return;
  state.selectedAi = providerId;
  writeSelectedAi(providerId);
  setSwitcherOpen(false);
  renderMore();
}

function tickLocal() {
  if (state.localModel) {
    tickQuotaSnapshotView(
      { pill: dom.localState, five: dom.five, week: dom.week },
      state.status,
      state.localModel,
      state.statusCached,
    );
  }
  if (state.selectedAi === "antigravity" && state.agModel) {
    const agSnapshot = state.providers?.antigravity || null;
    tickQuotaSnapshotView(
      { pill: dom.moreState, five: dom.agFive, week: dom.agWeek },
      agSnapshot,
      state.agModel,
      state.providersCached,
    );
  }
  checkCountdownNotifications();
}

/* -------------------------------------------------------------------- tabs */

function switchTab(tab) {
  const isLocal = tab === "local";
  const isMore = tab === "more";
  const isSettings = tab === "settings";
  dom.localPage.hidden = !isLocal;
  if (dom.morePage) dom.morePage.hidden = !isMore;
  dom.settingsPage.hidden = !isSettings;
  for (const [button, active] of [
    [dom.tabLocal, isLocal],
    [dom.tabMore, isMore],
    [dom.tabSettings, isSettings],
  ]) {
    if (!button) continue;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  }
  setSwitcherOpen(false);
  if (isMore) renderMore();
  window.scrollTo({ top: 0, behavior: "auto" });
}

/* ------------------------------------------------------------------ loading */

function applyCache(cache, providersCache) {
  if (cache?.status) {
    state.status = cache.status;
    state.statusCached = true;
  }
  if (providersCache) {
    state.providers = providersCache;
    state.providersCached = true;
  }
}

async function loadData() {
  const [statusResult, providersResult] = await Promise.allSettled([
    apiGet("/api/v1/status"),
    apiGet("/api/v1/providers"),
  ]);

  if (
    (statusResult.status === "rejected" && statusResult.reason instanceof AuthError) ||
    (providersResult.status === "rejected" && providersResult.reason instanceof AuthError)
  ) {
    showGate(t("gate.err.invalid"));
    return;
  }

  if (statusResult.status === "fulfilled") {
    state.status = statusResult.value;
    state.statusCached = false;
    state.statusError = null;
  } else {
    state.statusError = statusResult.reason?.message || t("sync.err.network");
    if (state.status) state.statusCached = true;
  }

  if (providersResult.status === "fulfilled") {
    state.providers = providersResult.value?.providers || {};
    state.providersCached = false;
    state.providersError = null;
  } else {
    state.providersError = providersResult.reason?.message || t("sync.err.network");
    if (state.providers && Object.keys(state.providers).length) state.providersCached = true;
  }

  writeCache();
  writeProvidersCache();
  renderAll();
}

function renderAll() {
  renderLocal();
  renderMore();
}

/* ----------------------------------------------------------------- refresh */

async function readStatusOnce() {
  const status = await apiGet("/api/v1/status");
  state.status = status;
  state.statusCached = false;
  state.statusError = null;
  writeCache();
  renderLocal();
  return status;
}

async function readAntigravityStatusOnce() {
  const status = await apiGet("/api/v1/providers/antigravity/status");
  state.providers = { ...(state.providers || {}), antigravity: status };
  state.providersCached = false;
  state.providersError = null;
  writeProvidersCache();
  renderMore();
  return status;
}

const SYNC_TRACE_KEY = "codex-clock.sync.trace.v1";

function syncStage(meta, requestId, label = "Codex") {
  if (!meta) return t("sync.stage.waiting");
  if (meta.refresh_request_id && requestId && meta.refresh_request_id !== requestId) {
    return t("sync.stage.waiting");
  }
  if (meta.refresh_sqlite_committed_at) return t("sync.stage.saving");
  if (meta.refresh_codex_finished_at) return t("sync.stage.returned", { label });
  if (meta.refresh_codex_started_at) return t("sync.stage.reading", { label });
  if (meta.refresh_collector_started_at) return t("sync.stage.started");
  if (meta.refresh_received_at || meta.refresh_requested_at) return t("sync.stage.waiting");
  return t("sync.stage.waiting");
}

function newRequestId() {
  if (globalThis.crypto && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function isoNow() {
  return new Date().toISOString();
}

function waitForOnline(maxMs) {
  if (navigator.onLine) return Promise.resolve(true);
  return new Promise((resolve) => {
    let settled = false;
    const done = (value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      window.removeEventListener("online", onOnline);
      resolve(value);
    };
    const onOnline = () => done(true);
    const timer = setTimeout(() => done(false), Math.max(0, maxMs));
    window.addEventListener("online", onOnline);
  });
}

function saveSyncTrace(trace) {
  window.__codexClockLastSyncTrace = trace;
  try {
    localStorage.setItem(SYNC_TRACE_KEY, JSON.stringify(trace));
  } catch { /* diagnostics are best-effort */ }
  try {
    console.info("[sync-trace]", trace);
  } catch { /* ignore */ }
}

function refreshFailureText(error, request) {
  if (!navigator.onLine) return t("sync.err.offline_wait");
  if (error instanceof TimeoutError) return t("sync.err.timeout_service");
  if (error && error.status >= 500) return t("sync.err.http", { status: error.status });
  if (request && request.collector_online === false) return t("sync.err.collector_off");
  if (request && request.accepted === false) return request.message || t("sync.err.rejected");
  return t("sync.err.generic", { error: error?.message || t("sync.err.connect") });
}

async function requestRefreshFor(target) {
  if (target.isRefreshing()) return;
  if (!navigator.onLine) {
    target.hintEl.textContent = t("sync.err.offline");
    return;
  }

  target.setRefreshing(true);
  state.authFailed = false;
  target.buttonEl.disabled = true;
  target.buttonEl.textContent = t("sync.btn.requesting");
  target.hintEl.textContent = t("sync.hint.sent");

  const t0 = Date.now();
  const trace = {
    provider: target.providerLabel,
    request_id: newRequestId(),
    t0: isoNow(),
    t0_ms: t0,
    outcome: "running",
  };
  const baselineSuccess = target.getBaselineSuccess();
  let requestedAt = null;
  let finished = false;
  let finalMessage = "";
  let outcome = "timeout";

  try {
    const t1 = Date.now();
    trace.t1 = isoNow();
    trace.t1_ms = t1;
    const request = await apiPost(target.refreshPath, {
      request_id: trace.request_id,
      client_t0: trace.t0,
      client_t1: trace.t1,
    }, 8000);
    trace.t2_ms = Date.now();
    if (request.request_id) trace.request_id = request.request_id;
    trace.t2 = request.server_time || request.requested_at || null;
    trace.requested_at = request.requested_at || null;
    trace.phone_request_ms = trace.t2_ms - t1;
    trace.collector_online_at_request = request.collector_online;
    requestedAt = request.requested_at;

    if (request.accepted === false || request.collector_online === false) {
      outcome = "unavailable";
      finalMessage = refreshFailureText(null, request);
      target.hintEl.textContent = finalMessage;
      return;
    }

    if (request.throttled) {
      try {
        await target.pollStatus();
      } catch { /* keep cached view if transient error */ }
      outcome = "throttled";
      finalMessage = t("sync.hint.throttled");
      target.hintEl.textContent = finalMessage;
      return;
    }

    target.buttonEl.textContent = t("sync.btn.waiting");
    target.hintEl.textContent = t("sync.stage.waiting");

    let consecutiveOffline = 0;
    const deadline = t0 + 90000;

    while (!finished && !state.authFailed && Date.now() < deadline) {
      if (!navigator.onLine) {
        target.hintEl.textContent = t("sync.err.offline_resume");
        const online = await waitForOnline(Math.min(15000, deadline - Date.now()));
        if (!online) break;
      }
      await sleep(1000);
      if (Date.now() >= deadline) break;

      try {
        const status = await target.pollStatus();
        const meta = status?.meta || {};
        const successAt = meta.last_success_at;
        const committed = meta.refresh_sqlite_committed_at || meta.refresh_handled_at;
        const idMatches = !meta.refresh_request_id || meta.refresh_request_id === trace.request_id;
        const committedMs = committed ? Date.parse(committed) : NaN;
        const requestedMs = requestedAt ? Date.parse(requestedAt) : NaN;
        const handled = Boolean(committed && idMatches && !Number.isNaN(committedMs) && !Number.isNaN(requestedMs) && committedMs >= requestedMs);
        const updated = Boolean(successAt && successAt !== baselineSuccess);
        trace.t3 = meta.refresh_collector_started_at || trace.t3;
        trace.t4 = meta.refresh_codex_started_at || trace.t4;
        trace.t5 = meta.refresh_codex_finished_at || trace.t5;
        trace.t6 = committed || trace.t6;
        trace.collector_online = meta.collector_online;

        if (handled || updated) {
          trace.t7 = isoNow();
          trace.t7_ms = Date.now();
          if (meta.last_error) {
            outcome = "failed";
            finalMessage = t("sync.err.collect_failed", { error: String(meta.last_error).slice(0, 160) });
          } else if (updated) {
            outcome = "success";
            finalMessage = t("sync.hint.done_new");
          } else {
            outcome = "no_change";
            finalMessage = t("sync.hint.done_same");
          }
          target.hintEl.textContent = finalMessage;
          finished = true;
          break;
        }

        target.hintEl.textContent = syncStage(meta, trace.request_id, target.providerLabel);

        // A live collector updates its heartbeat every ~2s. If it is absent,
        // do not make the user wait the full 90s.
        if (meta.collector_online === false) {
          consecutiveOffline += 1;
          if (consecutiveOffline >= 2) {
            outcome = "collector_offline";
            finalMessage = t("sync.err.collector_off");
            target.hintEl.textContent = finalMessage;
            finished = true;
            break;
          }
        } else {
          consecutiveOffline = 0;
        }
      } catch (error) {
        if (error instanceof AuthError) {
          showGate(t("gate.err.invalid"));
          return;
        }
        if (!navigator.onLine) {
          target.hintEl.textContent = t("sync.err.offline_poll");
        }
      }
    }

    if (!finished && !state.authFailed) {
      outcome = "timeout";
      finalMessage = t("sync.err.wait_timeout");
      target.hintEl.textContent = finalMessage;
    }
  } catch (error) {
    if (error instanceof AuthError) {
      showGate(t("gate.err.invalid"));
    } else {
      outcome = "request_failed";
      finalMessage = refreshFailureText(error, null);
      target.hintEl.textContent = finalMessage;
    }
  } finally {
    trace.t8 = isoNow();
    trace.t8_ms = Date.now();
    trace.outcome = outcome;
    trace.message = finalMessage;
    const isoDelta = (start, end) => {
      const a = start ? Date.parse(start) : NaN;
      const b = end ? Date.parse(end) : NaN;
      return Number.isNaN(a) || Number.isNaN(b) ? null : Math.max(0, b - a);
    };
    trace.durations_ms = {
      phone_request: trace.phone_request_ms ?? null,
      backend_wait: isoDelta(trace.t2, trace.t3),
      codex_collection: isoDelta(trace.t4, trace.t5),
      database_write: isoDelta(trace.t5, trace.t6),
      server_total: isoDelta(trace.t2, trace.t6),
      phone_wait: trace.t7_ms ? trace.t7_ms - trace.t1_ms : null,
      total: trace.t8_ms - trace.t0_ms,
    };
    if (target.saveTrace) saveSyncTrace(trace);
    target.setRefreshing(false);
    target.buttonEl.disabled = false;
    target.buttonEl.textContent = t("sync.btn");
  }
}

function requestRefresh() {
  return requestRefreshFor({
    providerLabel: "Codex",
    refreshPath: "/api/v1/refresh",
    buttonEl: dom.refresh,
    hintEl: dom.refreshHint,
    isRefreshing: () => state.refreshing,
    setRefreshing: (val) => { state.refreshing = val; },
    getBaselineSuccess: () => state.status?.meta?.last_success_at || null,
    pollStatus: readStatusOnce,
    saveTrace: true,
  });
}

function requestAntigravityRefresh() {
  return requestRefreshFor({
    providerLabel: "Antigravity",
    refreshPath: "/api/v1/providers/antigravity/refresh",
    buttonEl: dom.agRefresh,
    hintEl: dom.agRefreshHint,
    isRefreshing: () => state.agRefreshing,
    setRefreshing: (val) => { state.agRefreshing = val; },
    getBaselineSuccess: () => state.providers?.antigravity?.meta?.last_success_at || null,
    pollStatus: readAntigravityStatusOnce,
    saveTrace: false,
  });
}

async function requestDeepSeekRefresh() {
  if (state.dsRefreshing || !dom.dsRefresh) return;
  if (!navigator.onLine) {
    if (dom.dsRefreshHint) dom.dsRefreshHint.textContent = t("more.ds.err.offline");
    return;
  }
  state.dsRefreshing = true;
  dom.dsRefresh.disabled = true;
  dom.dsRefresh.textContent = t("sync.btn.querying");
  if (dom.dsRefreshHint) dom.dsRefreshHint.textContent = t("more.ds.hint.querying");
  try {
    const result = await apiPost("/api/v1/providers/deepseek/refresh", { request_id: newRequestId() }, 12000);
    const status = await apiGet("/api/v1/providers/deepseek/status");
    state.providers = { ...(state.providers || {}), deepseek: status };
    state.providersCached = false;
    state.providersError = null;
    writeProvidersCache();
    renderMore();
    if (dom.dsRefreshHint) dom.dsRefreshHint.textContent = result?.throttled ? t("sync.hint.throttled") : t("more.ds.hint.updated");
  } catch (error) {
    if (error instanceof AuthError) {
      showGate(t("gate.err.invalid"));
      return;
    }
    if (dom.dsRefreshHint) dom.dsRefreshHint.textContent = refreshFailureText(error, null);
  } finally {
    state.dsRefreshing = false;
    dom.dsRefresh.textContent = t("sync.btn");
    const configured = Boolean(state.providers?.deepseek?.balance?.configured);
    dom.dsRefresh.disabled = !configured;
  }
}

/* ------------------------------------------------------- notifications */

function readNotifySettings() {
  const defaults = { enabled: false, five_before: "5", week_before: "30", persistent_mobile: false };
  const raw = storageGet(NOTIFY_KEY);
  if (!raw) return defaults;
  try {
    const parsed = JSON.parse(raw);
    const validChoices = new Set(["never", "5", "10", "30", "60"]);
    return {
      enabled: Boolean(parsed?.enabled),
      five_before: validChoices.has(String(parsed?.five_before)) ? String(parsed.five_before) : "5",
      week_before: validChoices.has(String(parsed?.week_before)) ? String(parsed.week_before) : "30",
      persistent_mobile: Boolean(parsed?.persistent_mobile),
    };
  } catch {
    return defaults;
  }
}

function writeNotifySettings() {
  storageSet(NOTIFY_KEY, JSON.stringify(state.notify));
}

function renderNotifySettings() {
  const cfg = state.notify;
  if (dom.notifyToggle) dom.notifyToggle.checked = Boolean(cfg.enabled);
  if (dom.notifyOptions) dom.notifyOptions.hidden = !cfg.enabled;
  if (dom.notifyFive) dom.notifyFive.value = cfg.five_before;
  if (dom.notifyWeek) dom.notifyWeek.value = cfg.week_before;
  if (dom.notifyPersistent) dom.notifyPersistent.checked = Boolean(cfg.persistent_mobile);

  if (!dom.notifyNote) return;
  if (!cfg.enabled) {
    dom.notifyNote.textContent = t("settings.notify.note.off");
    return;
  }
  if (!("Notification" in window)) {
    dom.notifyNote.textContent = t("settings.notify.note.unsupported");
    return;
  }
  if (Notification.permission === "denied") {
    dom.notifyNote.textContent = t("settings.notify.note.denied");
    return;
  }
  if (Notification.permission === "default") {
    dom.notifyNote.textContent = t("settings.notify.note.default");
    return;
  }
  dom.notifyNote.textContent = cfg.persistent_mobile && !DESKTOP
    ? t("settings.notify.note.on_persistent")
    : t("settings.notify.note.on");
}

async function sendLocalNotification(title, body, tag, silent = false) {
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  try {
    if ("serviceWorker" in navigator && !DESKTOP) {
      const reg = await navigator.serviceWorker.getRegistration();
      if (reg && typeof reg.showNotification === "function") {
        await reg.showNotification(title, {
          body,
          tag,
          renotify: !silent,
          silent,
          icon: "/icons/icon-192.png",
        });
        return;
      }
    }
    new Notification(title, { body, tag, silent });
  } catch { /* ignore notification host errors */ }
}

function checkCountdownNotifications() {
  if (!state.notify?.enabled) return;
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  const now = Date.now();
  const checks = [
    ["five", t("settings.notify.five_name"), state.localModel?.five, state.notify.five_before],
    ["week", t("settings.notify.week_name"), state.localModel?.week, state.notify.week_before],
  ];
  for (const [key, label, model, threshold] of checks) {
    if (!model || model.resetsMs === null || threshold === "never") continue;
    const mins = Number(threshold);
    if (!Number.isFinite(mins) || mins <= 0) continue;
    const remainingMs = model.resetsMs - now;
    if (remainingMs > 0 && remainingMs <= mins * 60 * 1000) {
      const dedupeKey = `${key}:${model.resetsAt}:${mins}`;
      if (!state.notifiedKeys.has(dedupeKey)) {
        state.notifiedKeys.add(dedupeKey);
        sendLocalNotification(
          t("settings.notify.fire.title", { label }),
          t("settings.notify.fire.body", { countdown: formatCountdown(remainingMs), time: formatUnix(model.resetsAt) }),
          `codex-clock-${key}`,
          false,
        );
      }
    }
  }

  if (!DESKTOP && state.notify.persistent_mobile && state.localModel?.five?.resetsMs) {
    const remainingMs = state.localModel.five.resetsMs - now;
    const minuteBucket = `${Math.floor(now / 60000)}:${state.localModel.five.resetsAt}`;
    if (remainingMs > 0 && minuteBucket !== state.lastPersistentMinute) {
      state.lastPersistentMinute = minuteBucket;
      sendLocalNotification(
        t("settings.notify.persist.title"),
        t("settings.notify.persist.body", { pct: state.localModel.five.remaining ?? "—", countdown: formatCountdown(remainingMs) }),
        "codex-clock-persistent",
        true,
      );
    }
  }
}

/* ------------------------------------------------------- desktop settings */

function updateDesktopScale() {
  if (!DESKTOP) return;
  const width = window.innerWidth || 1280;
  if (width < 900) {
    document.documentElement.style.removeProperty("--desktop-scale");
    return;
  }
  const scale = Math.min(1.45, Math.max(0.82, width / 1280));
  document.documentElement.style.setProperty("--desktop-scale", scale.toFixed(3));
}

function selectedDesktopCloseBehavior() {
  const selected = document.querySelector('input[name="desktop-close"]:checked');
  return selected ? selected.value : "tray";
}

async function loadDesktopSettings() {
  if (!DESKTOP || !dom.desktopSettings) return;
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || typeof bridge.get_desktop_settings !== "function") return;
  try {
    const settings = await bridge.get_desktop_settings();
    if (dom.desktopResolutionCard) dom.desktopResolutionCard.hidden = false;
    dom.desktopSettings.hidden = false;
    const value = settings.close_behavior === "quit" ? "quit" : "tray";
    for (const input of document.querySelectorAll('input[name="desktop-close"]')) {
      input.checked = input.value === value;
    }
    dom.desktopSettingsNote.textContent = t("settings.desktop.note.default");
    await loadResolutionOptions(bridge);
  } catch {
    if (dom.desktopResolutionCard) dom.desktopResolutionCard.hidden = true;
    dom.desktopSettings.hidden = true;
  }
}

async function loadResolutionOptions(bridge) {
  if (!bridge || typeof bridge.get_window_options !== "function" || !dom.desktopResolution) return;
  const info = await bridge.get_window_options();
  const current = `${info.current.width}x${info.current.height}`;
  dom.desktopResolution.replaceChildren();
  for (const option of info.options || []) {
    const element = document.createElement("option");
    element.value = `${option.width}x${option.height}`;
    element.textContent = `${option.width} × ${option.height} (${option.ratio})`;
    element.selected = element.value === current;
    dom.desktopResolution.appendChild(element);
  }
  dom.desktopResolution.disabled = false;
  dom.desktopResolutionApply.disabled = false;
  dom.resolutionNote.textContent = t("settings.res.screen", { w: info.screen.width, h: info.screen.height });
}

async function applyWindowSize() {
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || typeof bridge.set_window_size !== "function") return;
  const value = dom.desktopResolution.value;
  const match = /^(\d+)x(\d+)$/.exec(value);
  if (!match) return;
  const width = Number(match[1]);
  const height = Number(match[2]);
  dom.desktopResolutionApply.disabled = true;
  dom.desktopResolution.disabled = true;
  dom.resolutionNote.textContent = t("settings.res.applying");
  try {
    await bridge.set_window_size(width, height);
    dom.resolutionNote.textContent = t("settings.res.applied", { w: width, h: height });
    await loadResolutionOptions(bridge);
  } catch {
    dom.resolutionNote.textContent = t("settings.res.failed");
  } finally {
    dom.desktopResolutionApply.disabled = false;
    dom.desktopResolution.disabled = false;
  }
}

async function saveDesktopCloseBehavior(value) {
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || typeof bridge.set_close_behavior !== "function") return;
  try {
    await bridge.set_close_behavior(value);
    dom.desktopSettingsNote.textContent = t("settings.desktop.note.saved");
  } catch {
    dom.desktopSettingsNote.textContent = t("settings.desktop.note.failed");
  }
}

if (dom.desktopResolutionApply) {
  dom.desktopResolutionApply.addEventListener("click", applyWindowSize);
}

document.querySelectorAll('input[name="desktop-close"]').forEach((input) => {
  input.addEventListener("change", () => {
    if (input.checked) saveDesktopCloseBehavior(input.value);
  });
});

if (DESKTOP) {
  updateDesktopScale();
  window.addEventListener("resize", updateDesktopScale);
  window.addEventListener("pywebviewready", loadDesktopSettings);
  if (window.pywebview && window.pywebview.api) loadDesktopSettings();
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.getRegistrations()
      .then((registrations) => registrations.forEach((registration) => registration.unregister()))
      .catch(() => {});
  }
}

/* -------------------------------------------------------------- token flow */

function showGate(message) {
  state.authFailed = true;
  state.refreshing = false;
  state.agRefreshing = false;
  if (state.timer) {
    clearInterval(state.timer);
    state.timer = null;
  }
  storageRemove(TOKEN_KEY);
  state.token = null;
  dom.app.hidden = true;
  dom.gate.hidden = false;
  dom.gateError.textContent = message || "";
  dom.gateInput.value = "";
  dom.gateInput.focus();
}

async function startWithToken(token) {
  state.token = token;
  state.authFailed = false;
  storageSet(TOKEN_KEY, token);
  dom.gate.hidden = true;
  dom.app.hidden = false;
  dom.refreshHint.textContent = "";
  if (dom.agRefreshHint) dom.agRefreshHint.textContent = "";

  const cache = readCache();
  const providersCache = readProvidersCache();
  if (cache || providersCache) {
    applyCache(cache, providersCache);
  }
  renderAll();

  if (state.timer) clearInterval(state.timer);
  state.timer = setInterval(tickLocal, 1000);
  await loadData();
}

function boot() {
  I18N.applyStaticTranslations(document);
  state.selectedAi = readSelectedAi();
  state.notify = readNotifySettings();
  renderNotifySettings();
  const params = new URLSearchParams(location.search);
  const initialAi = params.get("ai");
  if (initialAi && AI_PROVIDERS[initialAi]) state.selectedAi = initialAi;
  const initialTab = params.get("tab");
  if (["local", "more", "settings"].includes(initialTab)) switchTab(initialTab);
  const token = storageGet(TOKEN_KEY);
  if (!token) {
    showGate("");
    return;
  }
  startWithToken(token);
}

/* -------------------------------------------------------------------- init */

function setLangMenuOpen(open) {
  if (!dom.langSwitcher || !dom.langSwitcherMenu || !dom.langSwitcherBtn) return;
  dom.langSwitcher.classList.toggle("is-open", open);
  dom.langSwitcherMenu.hidden = !open;
  dom.langSwitcherBtn.setAttribute("aria-expanded", String(open));
}

if (dom.langSwitcherBtn && dom.langSwitcherMenu) {
  dom.langSwitcherBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    setLangMenuOpen(dom.langSwitcherMenu.hidden);
  });
  dom.langSwitcherMenu.addEventListener("click", (event) => {
    const option = event.target.closest(".lang-option");
    if (!option || !option.dataset.lang) return;
    I18N.setLang(option.dataset.lang);
    setLangMenuOpen(false);
    renderAll();
    renderNotifySettings();
    if (DESKTOP && window.pywebview && window.pywebview.api) loadDesktopSettings();
  });
  document.addEventListener("click", (event) => {
    if (dom.langSwitcher && !dom.langSwitcher.contains(event.target)) {
      setLangMenuOpen(false);
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setLangMenuOpen(false);
  });
}

dom.gateForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const token = dom.gateInput.value.trim();
  if (!token) {
    dom.gateError.textContent = t("gate.err.empty");
    return;
  }
  startWithToken(token);
});

dom.tabLocal.addEventListener("click", () => switchTab("local"));
if (dom.tabMore) dom.tabMore.addEventListener("click", () => switchTab("more"));
dom.tabSettings.addEventListener("click", () => switchTab("settings"));
dom.refresh.addEventListener("click", requestRefresh);
if (dom.agRefresh) dom.agRefresh.addEventListener("click", requestAntigravityRefresh);
if (dom.dsRefresh) dom.dsRefresh.addEventListener("click", requestDeepSeekRefresh);

if (dom.notifyToggle) {
  dom.notifyToggle.addEventListener("change", async () => {
    const enabled = dom.notifyToggle.checked;
    state.notify.enabled = enabled;
    writeNotifySettings();
    if (enabled && "Notification" in window && Notification.permission === "default") {
      try {
        await Notification.requestPermission();
      } catch { /* ignore */ }
    }
    renderNotifySettings();
  });
}
if (dom.notifyFive) {
  dom.notifyFive.addEventListener("change", () => {
    state.notify.five_before = dom.notifyFive.value;
    writeNotifySettings();
    state.notifiedKeys.clear();
  });
}
if (dom.notifyWeek) {
  dom.notifyWeek.addEventListener("change", () => {
    state.notify.week_before = dom.notifyWeek.value;
    writeNotifySettings();
    state.notifiedKeys.clear();
  });
}
if (dom.notifyPersistent) {
  dom.notifyPersistent.addEventListener("change", () => {
    state.notify.persistent_mobile = dom.notifyPersistent.checked;
    writeNotifySettings();
    state.lastPersistentMinute = "";
    renderNotifySettings();
  });
}

if (dom.aiSwitcherBtn && dom.aiSwitcherMenu) {
  dom.aiSwitcherBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    const open = dom.aiSwitcherMenu.hidden;
    setSwitcherOpen(open);
  });
  dom.aiSwitcherMenu.addEventListener("click", (event) => {
    const option = event.target.closest(".ai-option");
    if (!option || !option.dataset.provider) return;
    selectAiProvider(option.dataset.provider);
  });
  document.addEventListener("click", (event) => {
    if (dom.aiSwitcher && !dom.aiSwitcher.contains(event.target)) {
      setSwitcherOpen(false);
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setSwitcherOpen(false);
  });
}

window.addEventListener("online", () => {
  loadData();
});
window.addEventListener("offline", () => {
  dom.refreshHint.textContent = t("sync.err.offline_cached");
  if (dom.agRefreshHint) dom.agRefreshHint.textContent = t("sync.err.offline_cached");
});

if ("serviceWorker" in navigator && !DESKTOP) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* offline support is best-effort */
    });
  });
}

boot();
