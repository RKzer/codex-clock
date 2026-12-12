"use strict";

/*
 * Codex Clock PWA application shell.
 *
 * The phone PWA must be able to cold-start when the Windows host (FastAPI,
 * Caddy and Collector) is completely offline. Navigation is therefore
 * Cache First + background refresh. Business data remains in localStorage;
 * this worker never caches /api/ responses.
 */

const CACHE = "codex-clock-v18";
const CACHE_PREFIX = "codex-clock-";
const NAV_TIMEOUT_MS = 2000;
const ASSETS = [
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

const OFFLINE_HTML = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f3ede3">
  <title>Codex Clock · 离线</title>
  <style>
    html,body{height:100%;margin:0;background:#f3ede3;color:#3d3732;
      font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
    body{display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box}
    main{max-width:340px;background:#fbf7ef;border:1px solid #e2d6c5;border-radius:20px;
      padding:28px 24px;box-shadow:0 10px 30px rgba(85,63,42,.08)}
    h1{margin:0 0 10px;font-family:Georgia,"Songti SC",serif;font-size:24px}
    p{margin:8px 0;font-size:14px;line-height:1.65;color:#6d6258}
    button{margin-top:14px;padding:10px 16px;border:1px solid #bf5b3d;border-radius:10px;
      background:#bf5b3d;color:#fffaf4;font-size:14px;font-weight:600}
  </style>
</head>
<body><main>
  <h1>Codex Clock</h1>
  <p>这台手机还没有缓存应用外壳，或缓存已被系统清理。</p>
  <p>请先在电脑 Codex Clock 运行时打开一次本应用，等待页面完整出现；之后即使电脑关闭，也可以从这里查看上次缓存。</p>
  <button onclick="location.reload()">重试</button>
</main></body></html>`;

function offlineResponse() {
  return new Response(OFFLINE_HTML, {
    status: 200,
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
  });
}

function fetchWithTimeout(request, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  return fetch(request, { signal: controller.signal }).finally(() => clearTimeout(timer));
}

async function putShell(cache, response) {
  if (response && response.ok && response.status === 200) {
    await cache.put("/index.html", response.clone());
  }
}

async function refreshShell(request) {
  try {
    const response = await fetchWithTimeout(
      new Request(request.url, { cache: "no-store", credentials: "same-origin" }),
      NAV_TIMEOUT_MS
    );
    if (!response.ok) return; // 5xx/4xx must never replace a good shell.
    const cache = await caches.open(CACHE);
    await putShell(cache, response);
  } catch {
    // Network is down or timed out. Keep the cached shell.
  }
}

async function navigationResponse(request) {
  const cache = await caches.open(CACHE);
  const cached = (await cache.match("/index.html")) || (await cache.match("/"));
  if (cached) return cached;

  try {
    const response = await fetchWithTimeout(request, NAV_TIMEOUT_MS);
    if (response.ok) {
      await putShell(cache, response);
      return response;
    }
  } catch {
    // Fall through to the explicit offline page.
  }
  return offlineResponse();
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      try {
        await cache.addAll(ASSETS);
      } catch (error) {
        // A partial shell is worse than no new shell. The previous active
        // worker/cache remains in place because activation never runs.
        await caches.delete(CACHE);
        throw error;
      }
      const missing = [];
      for (const asset of ASSETS) {
        if (!(await cache.match(asset))) missing.push(asset);
      }
      if (missing.length) {
        await caches.delete(CACHE);
        throw new Error(`PWA shell incomplete: ${missing.join(", ")}`);
      }
      await self.skipWaiting();
    })()
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // The Windows desktop shell must never be pinned to an old PWA cache.
  if (url.searchParams.get("desktop") === "1") return;
  // Personal data is cached in localStorage by the app, never by the SW.
  if (url.pathname.startsWith("/api/")) return;

  if (request.mode === "navigate") {
    // Serve the cached shell immediately, then refresh it in the background.
    event.waitUntil(refreshShell(request));
    event.respondWith(navigationResponse(request));
    return;
  }

  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE);
      const cached = await cache.match(request);
      if (cached) return cached;
      try {
        const response = await fetch(request);
        if (response.ok) await cache.put(request, response.clone());
        return response;
      } catch {
        return new Response("", { status: 504, statusText: "Offline" });
      }
    })()
  );
});
