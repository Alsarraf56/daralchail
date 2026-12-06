/* Dar Al Chail service worker: app install, fast repeat visits, offline page, and ready for push notifications.
   Never caches personal or transactional pages (account, cart, checkout, orders, invoices, back office, API). */
const VERSION = "dac-v4";
const STATIC_CACHE = VERSION + "-static";
const OFFLINE_URL = "/offline.html";
const PRECACHE = [
  OFFLINE_URL, "/static/css/store.css", "/static/css/theme-apple.css", "/static/css/theme-bold.css", "/static/js/store.js", "/static/img/logo-mark.svg", "/static/img/sadu-band.svg", "/static/img/brand/logo-horizontal-color.svg",
  "/static/pwa/icon-192.png", "/static/fonts/inter-latin-400-normal.woff2", "/static/fonts/inter-latin-700-normal.woff2",
  "/static/fonts/noto-kufi-arabic-arabic-400-normal.woff2", "/static/fonts/noto-kufi-arabic-arabic-600-normal.woff2",
];
const PRIVATE = /^\/(admin-panel|django-admin|api)\/|\/(cart|checkout|account|order|invoice)\/|sandbox-gateway/;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(STATIC_CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => !k.startsWith(VERSION)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (req.mode === "navigate") {
    // Pages always come from the network (prices and stock must be live); offline → friendly page.
    e.respondWith(fetch(req).catch(() => caches.match(OFFLINE_URL)));
    return;
  }
  if (PRIVATE.test(url.pathname)) return;
  if (url.pathname.startsWith("/static/")) {
    // Stale-while-revalidate for CSS, JS, fonts and images.
    e.respondWith(
      caches.open(STATIC_CACHE).then((cache) =>
        cache.match(req).then((hit) => {
          const net = fetch(req).then((res) => { if (res.ok) cache.put(req, res.clone()); return res; }).catch(() => hit);
          return hit || net;
        })
      )
    );
  }
});

// Push notifications (sent by the server once a push provider/keys are configured).
self.addEventListener("push", (e) => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch (_) { data = { body: e.data && e.data.text() }; }
  const title = data.title || "Dar Al Chail — دار الچيل";
  e.waitUntil(self.registration.showNotification(title, {
    body: data.body || "", icon: "/static/pwa/icon-192.png", badge: "/static/pwa/favicon-32.png",
    data: { url: data.url || "/" }, dir: "auto", lang: data.lang || "ar", tag: data.tag,
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const target = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
      for (const w of wins) { if (new URL(w.url).pathname === target && "focus" in w) return w.focus(); }
      return self.clients.openWindow(target);
    })
  );
});
