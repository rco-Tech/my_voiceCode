const CACHE = "gemini-live-v31"
const SHELL = [
  "/",
  "/app.js?v=31",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
]

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return
  const url = new URL(event.request.url)
  if (url.origin !== self.location.origin) return
  if (
    url.pathname === "/session" ||
    url.pathname === "/ask" ||
    url.pathname === "/open-url" ||
    url.pathname === "/open-app" ||
    url.pathname === "/open-maps" ||
    url.pathname === "/call" ||
    url.pathname === "/state" ||
    url.pathname === "/health" ||
    url.pathname === "/view" ||
    url.pathname === "/open-file"
  ) {
    return
  }

  event.respondWith(
    fetch(event.request)
      .then((response) => {
        const copy = response.clone()
        caches.open(CACHE).then((cache) => cache.put(event.request, copy)).catch(() => {})
        return response
      })
      .catch(() => caches.match(event.request).then((cached) => cached || caches.match("/"))),
  )
})
