// XENIO's notifications in a browser, for a phone without XENIO Mobile: sealed on the Mac, opened only here. It keeps no copy of anything XENIO shows, only its own X:
// while the Mac is off the phone could not fetch that, and Android puts a bell there. (Until 2026-12-25 this also made the page an app of its own. XENIO Mobile is the app now.)
const ICON = "/icon-192.png", BADGE = "/badge.png", KEPT = [ICON, BADGE], CACHE = "xenio-notes-1";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(KEPT.map((u) => new Request(u, { cache: "reload" })))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((all) => Promise.all(all.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

const PAGES = { inbox: "approvals", chat: "chat", today: "today", home: "home", mail: "mail", reminders: "schedules", practice: "practice" };
const CLOUD = /^https:\/\/xenio-cloud[a-z0-9-]*\.[a-z0-9.-]+\.ts\.net\/$/;
const macAnswers = () => fetch("/favicon.svg", { cache: "no-store", signal: AbortSignal.timeout(2500) }).then((r) => r.ok, () => false);
/** A picture of this app out of the phone's own copy, as an address that needs no network. */
async function picture(what) {
  try {
    const kept = await caches.match(what);
    if (!kept) return what;
    const bytes = new Uint8Array(await kept.arrayBuffer());
    let text = "";
    for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
    return `data:image/png;base64,${btoa(text)}`;
  } catch { return what; }
}
self.addEventListener("push", (e) => {
  e.waitUntil((async () => {
    let note = {};
    try { note = e.data.json(); } catch { /* shown without words rather than not at all */ }
    const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (open.some((c) => c.visibilityState === "visible" && c.focused)) return; // you are looking at XENIO: it is on the page already
    const [icon, badge] = await Promise.all([picture(ICON), picture(BADGE)]);
    await self.registration.showNotification(note.title || "XENIO", {
      body: note.body || "", icon, badge, data: { page: PAGES[note.page] || "home", cloud: CLOUD.test(note.url || "") ? note.url : "" },
      ...(note.tag ? { tag: note.tag, renotify: true } : {}), vibrate: note.tag === "approval" ? [40, 80, 40, 80, 80] : [30, 60, 30],
    });
  })());
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const { page = "home", cloud = "" } = e.notification.data || {};
  e.waitUntil((async () => {
    if (cloud && !(await macAnswers())) { await self.clients.openWindow(cloud); return; } // told by XENIO Cloud, and the Mac is off
    const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (open[0]) { await open[0].focus(); open[0].postMessage({ page }); return; }
    await self.clients.openWindow(`/#/${page}`);
  })());
});
