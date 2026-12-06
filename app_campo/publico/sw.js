/* AGRAMORI Campo — guarda la app en el celular para que abra sin señal */
const CACHE = "agramori-campo-__VERSION__";
const ARCHIVOS = ["/", "/index.html", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png", "/marca.jpg"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ARCHIVOS)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;   // los datos nunca se guardan en caché
  // Primero la red (para tener siempre la última versión); sin señal, lo guardado
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copia = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copia)); }
    return r;
  }).catch(() => caches.match(e.request).then((r) => r || caches.match("/index.html"))));
});
