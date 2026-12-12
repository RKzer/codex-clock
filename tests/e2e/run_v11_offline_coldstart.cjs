/**
 * v1.1 Android PWA offline cold-start acceptance.
 *
 * Phase A: online install, service-worker controller, complete app-shell cache,
 *          token and business cache in localStorage.
 * Phase B: stop FastAPI/Caddy/Collector for real, close the browser, reopen the
 *          same persistent profile while the phone is still online, and verify
 *          the PWA starts from Cache Storage and renders localStorage data.
 * Phase C: offline sync fails quickly without deleting cache.
 * Phase D: services restart and sync works again.
 * Phase E: a controlled origin serves 502/503/hanging navigation responses;
 *          the cached shell must still start.
 *
 * This is a desktop Chromium/Edge emulation of the Android PWA. It never uses
 * context.setOffline(true) as a substitute for stopping the real services.
 */
"use strict";

const assert = require("assert");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");
const { spawnSync } = require("child_process");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..", "..");
const RESULT_DIR = path.join(ROOT, "docs", "test-results");
const SHOT_DIR = path.join(ROOT, "docs", "screenshots", "v11");
const RESULT = path.join(RESULT_DIR, "v11-offline-coldstart.json");
const PROFILE = path.join(ROOT, ".runtime", "v11-coldstart-profile");
const ERROR_PROFILE = path.join(ROOT, ".runtime", "v11-error-profile");
const TOKEN_KEY = "codex-clock.token.v3";
const CACHE_KEY = "codex-clock.cache.v3";
const SHELL_CACHE = "codex-clock-v18";
const SHELL_ASSETS = [
  "/",
  "/index.html",
  "/styles.css?v=18",
  "/i18n.js?v=18",
  "/app.js?v=18",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
];

function readEnv() {
  const values = {};
  for (const line of fs.readFileSync(path.join(ROOT, ".env"), "utf8").split(/\r?\n/)) {
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const index = line.indexOf("=");
    values[line.slice(0, index)] = line.slice(index + 1);
  }
  return values;
}

function readState() {
  try {
    return JSON.parse(fs.readFileSync(path.join(ROOT, ".runtime", "desktop-stack.json"), "utf8"));
  } catch {
    return {};
  }
}

function serviceBase() {
  const state = readState();
  if (process.env.V11_BASE) return process.env.V11_BASE.replace(/\/$/, "");
  if (state.lan_host) return `https://${state.lan_host}:${state.https_port || 8443}`;
  return "https://127.0.0.1:8443";
}

function runPowerShell(file) {
  const result = spawnSync(
    "powershell.exe",
    ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(ROOT, "scripts", file)],
    { cwd: ROOT, encoding: "utf8", timeout: 60000, windowsHide: true }
  );
  if (result.error) throw result.error;
  return { status: result.status, stdout: result.stdout || "", stderr: result.stderr || "" };
}

function portOpen(host, port) {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host, port });
    const done = (value) => {
      socket.destroy();
      resolve(value);
    };
    socket.setTimeout(700, () => done(false));
    socket.once("connect", () => done(true));
    socket.once("error", () => done(false));
  });
}

async function waitPort(host, port, open, timeoutMs = 30000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    if ((await portOpen(host, port)) === open) return true;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  return false;
}

function profileOptions() {
  return {
    channel: "msedge",
    headless: true,
    ignoreHTTPSErrors: true,
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    locale: "zh-CN",
    timezoneId: "Asia/Shanghai",
  };
}

async function launch(profile, fresh = true) {
  if (fresh) fs.rmSync(profile, { recursive: true, force: true });
  fs.mkdirSync(profile, { recursive: true });
  return chromium.launchPersistentContext(profile, profileOptions());
}

async function openPage(context, token) {
  await context.addInitScript(
    ({ key, value }) => localStorage.setItem(key, value),
    { key: TOKEN_KEY, value: token }
  );
  const page = await context.newPage();
  page.on("console", (message) => {
    if (message.type() === "error" && !/Failed to load resource|ERR_CONNECTION_REFUSED/.test(message.text())) {
      console.log("[browser console]", message.text());
    }
  });
  return page;
}

async function waitController(page, timeout = 15000) {
  await page.waitForFunction(() => navigator.serviceWorker.ready.then(() => true), { timeout });
  if (!(await page.evaluate(() => Boolean(navigator.serviceWorker.controller)))) {
    await page.reload({ waitUntil: "domcontentloaded", timeout: 15000 });
  }
  await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller), { timeout });
}

async function waitApp(page, timeout = 20000) {
  await page.waitForSelector("#page-local:not([hidden])", { timeout });
  await page.waitForFunction(
    () => {
      const state = document.querySelector("#local-state")?.textContent?.trim() || "";
      const countdowns = ["#five-countdown", "#week-countdown"]
        .map((selector) => document.querySelector(selector)?.textContent?.trim() || "")
        .filter((value) => value && value !== "--:--:--");
      const resetText = document.querySelector("#five-reset")?.textContent || "";
      return state && state !== "尚未同步" && state !== "读取中"
        && (countdowns.length > 0 || resetText.includes("未返回"));
    },
    { timeout }
  );
}

async function shellInfo(page) {
  return page.evaluate(async ({ cacheName, assets }) => {
    const names = await caches.keys();
    const cache = await caches.open(cacheName);
    const paths = (await cache.keys()).map((request) => new URL(request.url).pathname);
    return {
      controller: Boolean(navigator.serviceWorker.controller),
      scope: (await navigator.serviceWorker.getRegistration())?.scope || null,
      cacheNames: names,
      paths,
      complete: assets.every((asset) => paths.includes(asset)),
      tokenPresent: Boolean(localStorage.getItem("codex-clock.token.v3")),
      businessCache: Boolean(localStorage.getItem("codex-clock.cache.v3")),
    };
  }, { cacheName: SHELL_CACHE, assets: SHELL_ASSETS });
}

async function readVisibleState(page) {
  return {
    localVisible: await page.isVisible("#page-local"),
    localState: (await page.textContent("#local-state")).trim(),
    localSync: (await page.textContent("#local-sync")).trim(),
    countdown: ((await page.textContent("#five-countdown")) || (await page.textContent("#week-countdown"))).trim(),
    gateHidden: await page.isHidden("#token-gate"),
    tokenPresent: await page.evaluate((key) => Boolean(localStorage.getItem(key)), TOKEN_KEY),
    cachePresent: await page.evaluate((key) => Boolean(localStorage.getItem(key)), CACHE_KEY),
    controller: await page.evaluate(() => Boolean(navigator.serviceWorker.controller)),
  };
}

function writeJson(checks) {
  fs.mkdirSync(RESULT_DIR, { recursive: true });
  fs.writeFileSync(RESULT, JSON.stringify(checks, null, 2) + "\n", "utf8");
}

async function startStack() {
  const started = runPowerShell("start_desktop.ps1");
  const backend = await waitPort("127.0.0.1", 8787, true, 30000);
  const caddy = await waitPort(readState().lan_host || "127.0.0.1", 8443, true, 30000);
  return { started, backend, caddy, output: `${started.stdout}\n${started.stderr}`.trim() };
}

async function stopStack() {
  const stopped = runPowerShell("stop_desktop.ps1");
  const backend = await waitPort("127.0.0.1", 8787, false, 30000);
  const caddy = await waitPort(readState().lan_host || "127.0.0.1", 8443, false, 30000);
  return { stopped, backend, caddy, output: `${stopped.stdout}\n${stopped.stderr}`.trim() };
}

/* A tiny controlled origin for 502 / 503 / hanging navigation. */
async function controlledOrigin(modeRef) {
  const mime = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
  };
  const statusPayload = {
    updated_at: new Date().toISOString(),
    source: "v11-test",
    status: "valid",
    windows: {
      five_hour: { used_percent: 15, resets_at: Math.floor(Date.now() / 1000) + 7200, window_minutes: 300 },
      weekly: { used_percent: 22, resets_at: Math.floor(Date.now() / 1000) + 86400 * 5, window_minutes: 10080 },
    },
    meta: { last_attempt_at: new Date().toISOString(), last_success_at: new Date().toISOString(), last_error: null },
  };
  const providersPayload = {
    providers: {
      antigravity: {
        provider: "antigravity",
        display_name: "Antigravity",
        kind: "quota",
        supported: true,
        updated_at: new Date().toISOString(),
        source: "antigravity_cli",
        status: "valid",
        windows: {
          five_hour: { used_percent: 20, resets_at: Math.floor(Date.now() / 1000) + 5400, window_minutes: 300 },
          weekly: { used_percent: 10, resets_at: Math.floor(Date.now() / 1000) + 86400 * 4, window_minutes: 10080 },
        },
        balance: null,
        meta: { last_attempt_at: new Date().toISOString(), last_success_at: new Date().toISOString(), last_error: null },
      },
      deepseek: {
        provider: "deepseek",
        display_name: "DeepSeek",
        kind: "balance",
        supported: false,
        updated_at: null,
        source: "placeholder",
        status: "unavailable",
        windows: { five_hour: null, weekly: null },
        balance: { configured: false, is_available: null, currency: "CNY", total_balance: null, granted_balance: null, topped_up_balance: null, balance_infos: [] },
        meta: { last_error: "placeholder_not_configured" },
      },
    },
  };
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, "http://127.0.0.1");
    const mode = modeRef.value;
    if (url.pathname === "/sw.js") {
      response.writeHead(200, { "Content-Type": mime[".js"], "Cache-Control": "no-store" });
      response.end(fs.readFileSync(path.join(ROOT, "pwa", "sw.js")));
      return;
    }
    if (url.pathname.startsWith("/api/v1/status")) {
      response.writeHead(mode === "normal" ? 200 : mode === "503" ? 503 : 502, { "Content-Type": "application/json" });
      response.end(mode === "normal" ? JSON.stringify(statusPayload) : "{}");
      return;
    }
    if (url.pathname.startsWith("/api/v1/providers")) {
      response.writeHead(mode === "normal" ? 200 : mode === "503" ? 503 : 502, { "Content-Type": "application/json" });
      response.end(mode === "normal" ? JSON.stringify(providersPayload) : "{}");
      return;
    }
    if (url.pathname === "/" || url.pathname === "/index.html") {
      if (mode !== "normal") {
        if (mode === "timeout") return; // deliberately leave the navigation hanging
        response.writeHead(mode === "503" ? 503 : 502, { "Content-Type": "text/plain" });
        response.end(mode);
        return;
      }
      response.writeHead(200, { "Content-Type": mime[".html"] });
      response.end(fs.readFileSync(path.join(ROOT, "pwa", "index.html")));
      return;
    }
    const target = path.join(ROOT, "pwa", decodeURIComponent(url.pathname));
    if (target.startsWith(path.join(ROOT, "pwa")) && fs.existsSync(target) && fs.statSync(target).isFile()) {
      response.writeHead(200, { "Content-Type": mime[path.extname(target)] || "application/octet-stream" });
      response.end(fs.readFileSync(target));
      return;
    }
    response.writeHead(404);
    response.end();
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return { server, port: server.address().port, statusPayload, providersPayload };
}

(async () => {
  fs.mkdirSync(SHOT_DIR, { recursive: true });
  const checks = { base: serviceBase(), real_services_stopped: false, phases: {}, started_at: new Date().toISOString() };
  const env = readEnv();
  const token = env.VIEW_TOKEN;
  assert(token, "VIEW_TOKEN missing from .env");
  let context;
  let recoveryContext;
  let controlled;

  try {
    // Complete services for phase A.
    const boot = await startStack();
    assert(boot.backend && boot.caddy, `services did not start: ${boot.output}`);
    checks.phases.online_start = boot;

    // Phase A: install shell + localStorage.
    context = await launch(PROFILE);
    let page = await openPage(context, token);
    const tOnline = Date.now();
    await page.goto(serviceBase() + "/", { waitUntil: "domcontentloaded", timeout: 20000 });
    await waitController(page);
    await waitApp(page);
    const onlineState = await readVisibleState(page);
    const onlineShell = await shellInfo(page);
    checks.phases.online = {
      elapsed_ms: Date.now() - tOnline,
      state: onlineState,
      shell: onlineShell,
    };
    assert(onlineState.localState === "数据正常" || onlineState.localState === "缓存数据", onlineState.localState);
    assert(onlineState.tokenPresent, "token not persisted online");
    assert(onlineState.cachePresent, "business cache not persisted online");
    assert(onlineShell.controller, "service worker has no controller online");
    assert(onlineShell.scope && onlineShell.scope.endsWith("/"), `bad SW scope ${onlineShell.scope}`);
    assert(onlineShell.complete, `shell incomplete: ${onlineShell.paths.join(", ")}`);
    await page.screenshot({ path: path.join(SHOT_DIR, "online-cache.png"), fullPage: true });
    const syncBefore = onlineState.localSync;
    await context.close();
    context = null;

    // Phase B: stop the real services, close PWA, reopen the same profile.
    const stopped = await stopStack();
    assert(stopped.backend && stopped.caddy, `services still listening: ${stopped.output}`);
    assert(!(await portOpen("127.0.0.1", 8787)), "FastAPI port 8787 still open");
    assert(!(await portOpen(readState().lan_host || "127.0.0.1", 8443)), "Caddy port 8443 still open");
    checks.phases.stopped = { ...stopped, backend_port_closed: true, caddy_port_closed: true };
    checks.real_services_stopped = true;

    context = await launch(PROFILE, false);
    page = await openPage(context, token);
    const tOffline = Date.now();
    await page.goto(serviceBase() + "/", { waitUntil: "domcontentloaded", timeout: 12000 });
    await waitApp(page);
    await waitController(page);
    const offlineState = await readVisibleState(page);
    const offlineShell = await shellInfo(page);
    checks.phases.offline_coldstart = {
      elapsed_ms: Date.now() - tOffline,
      state: offlineState,
      shell: offlineShell,
      same_sync_as_online: offlineState.localSync === syncBefore,
    };
    assert(offlineState.localVisible, "local page did not render offline");
    assert(offlineState.gateHidden, "token gate was shown offline");
    assert(offlineState.tokenPresent, "token was lost offline");
    assert(offlineState.cachePresent, "business cache was lost offline");
    assert(offlineState.localState === "缓存数据" || offlineState.localState === "数据过期", offlineState.localState);
    assert(offlineState.localSync === syncBefore, "cached last sync time changed offline");
    assert(offlineState.countdown && offlineState.countdown !== "--:--:--", "countdown did not resume offline");
    assert(offlineState.controller, "service worker did not control cold start");
    assert(offlineShell.complete, "cached shell incomplete offline");
    await page.screenshot({ path: path.join(SHOT_DIR, "offline-coldstart.png"), fullPage: true });

    // More AI tab renders cleanly offline.
    await page.click("#tab-more");
    await page.waitForTimeout(300);
    const moreState = {
      visible: await page.isVisible("#page-more"),
      switcherVisible: await page.isVisible("#ai-switcher-btn"),
    };
    checks.phases.offline_more = moreState;
    assert(moreState.visible && moreState.switcherVisible, "more AI page did not render offline");

    // Phase C: manual sync must fail quickly and preserve both caches.
    const syncPage = page;
    const tSync = Date.now();
    await syncPage.click("#tab-local");
    await syncPage.click("#refresh");
    await syncPage.waitForFunction(() => !document.querySelector("#refresh").disabled, { timeout: 15000 });
    const syncElapsed = Date.now() - tSync;
    const syncHint = (await syncPage.textContent("#refresh-hint")).trim();
    const afterSync = await readVisibleState(syncPage);
    checks.phases.offline_sync = {
      elapsed_ms: syncElapsed,
      hint: syncHint,
      state: afterSync.localState,
      token_present: afterSync.tokenPresent,
      cache_present: afterSync.cachePresent,
      local_sync: afterSync.localSync,
    };
    assert(syncElapsed < 15000, `offline sync waited ${syncElapsed}ms`);
    assert(/失败|不可用|超时|请求/.test(syncHint), `unexpected offline sync hint: ${syncHint}`);
    assert(afterSync.tokenPresent && afterSync.cachePresent, "offline sync cleared localStorage");
    assert(afterSync.localSync === syncBefore, "offline sync changed cached last sync time");
    await syncPage.screenshot({ path: path.join(SHOT_DIR, "offline-sync.png"), fullPage: true });

    // Phase D: services recover, reload, and sync.
    const recovered = await startStack();
    assert(recovered.backend && recovered.caddy, `services did not recover: ${recovered.output}`);
    await syncPage.reload({ waitUntil: "domcontentloaded", timeout: 20000 });
    await waitApp(syncPage);
    await syncPage.waitForTimeout(4000); // Collector heartbeat/app startup
    await syncPage.waitForFunction(
      () => !document.querySelector("#refresh").disabled,
      { timeout: 20000 }
    );
    await syncPage.click("#refresh");
    await syncPage.waitForFunction(
      () => {
        const text = document.querySelector("#refresh-hint")?.textContent || "";
        return text.includes("已同步") || text.includes("电脑已响应");
      },
      { timeout: 30000 }
    );
    const recoveredState = await readVisibleState(syncPage);
    checks.phases.recovered = { output: recovered.output, state: recoveredState };
    assert(recoveredState.localState === "数据正常", `recovered state: ${recoveredState.localState}`);
    await context.close();
    context = null;

    // Phase E: controlled origin: cached shell survives 502, 503, and hanging navigation.
    const modeRef = { value: "normal" };
    controlled = await controlledOrigin(modeRef);
    const errorBase = `http://127.0.0.1:${controlled.port}`;
    recoveryContext = await launch(ERROR_PROFILE);
    let errorPage = await openPage(recoveryContext, token);
    await errorPage.goto(errorBase + "/", { waitUntil: "domcontentloaded", timeout: 20000 });
    await waitController(errorPage);
    await errorPage.waitForSelector("#page-local:not([hidden])", { timeout: 20000 });
    await recoveryContext.close();
    recoveryContext = null;

    checks.phases.error_responses = {};
    for (const mode of ["502", "503", "timeout"]) {
      modeRef.value = mode;
      recoveryContext = await launch(ERROR_PROFILE, false);
      errorPage = await openPage(recoveryContext, token);
      const t = Date.now();
      await errorPage.goto(errorBase + "/", { waitUntil: "domcontentloaded", timeout: 8000 });
      await errorPage.waitForSelector("#page-local:not([hidden])", { timeout: 8000 });
      await errorPage.waitForFunction(() => Boolean(navigator.serviceWorker.controller), { timeout: 8000 });
      const state = await readVisibleState(errorPage);
      checks.phases.error_responses[mode] = {
        elapsed_ms: Date.now() - t,
        local_visible: state.localVisible,
        controller: state.controller,
      };
      assert(state.localVisible && state.controller, `cached shell failed on ${mode}`);
      await errorPage.screenshot({ path: path.join(SHOT_DIR, `error-${mode}.png`) });
      await recoveryContext.close();
      recoveryContext = null;
    }

    checks.status = "PASS";
    checks.finished_at = new Date().toISOString();
    writeJson(checks);
    console.log(JSON.stringify(checks, null, 2));
  } catch (error) {
    checks.status = "FAIL";
    checks.error = error.stack || String(error);
    checks.finished_at = new Date().toISOString();
    writeJson(checks);
    console.error(error.stack || error);
    process.exitCode = 1;
  } finally {
    if (context) await context.close().catch(() => {});
    if (recoveryContext) await recoveryContext.close().catch(() => {});
    if (controlled?.server) await new Promise((resolve) => controlled.server.close(resolve));
    // Restore the normal desktop stack after a passed or failed real-service phase.
    try {
      const restored = await startStack();
      checks.restored_after_test = restored;
    } catch (error) {
      checks.restored_after_test = { error: String(error) };
    }
    writeJson(checks);
  }
})();
