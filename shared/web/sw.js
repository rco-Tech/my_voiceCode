// app.js registers this file as /sw.js?v=<version>, using the number in index.html.
const VERSION = new URL(self.location.href).searchParams.get("v")
const CACHE = "my-voicecode-v" + VERSION
const SHELL = [
  "/",
  "/app.js?v=" + VERSION,
  "/mic-worklet.js",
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
  // Only the app shell is cached. Everything else (target, files, tool calls)
  // must come from the running bridge, never from an old copy.
  if (!SHELL.includes(url.pathname + url.search) && !url.pathname.startsWith("/icons/")) return

  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone()
          caches.open(CACHE).then((cache) => cache.put(event.request, copy)).catch(() => {})
        }
        return response
      })
      .catch(() => caches.match(event.request).then((cached) => cached || Response.error())),
  )
})
