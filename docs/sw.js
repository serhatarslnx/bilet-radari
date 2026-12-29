/* Uygulama kabuğunu çevrimdışı açılabilsin diye önbelleğe alır. GitHub API isteklerine dokunmaz. */
const CACHE = "radar-v16";
const SHELL = ["./", "index.html", "style.css", "app.js", "locations.json", "manifest.webmanifest", "icon.svg", "icon-192.png",
  "vendor/leaflet/leaflet.js", "vendor/leaflet/leaflet.css"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())
));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // önce ağ, olmazsa önbellek: güncellemeler hemen görünsün
  e.respondWith(
    fetch(e.request).then((r) => { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); return r; })
      .catch(() => caches.match(e.request))
  );
});
