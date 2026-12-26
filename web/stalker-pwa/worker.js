// files and version are supplied by build.mjs. Scope is part of the cache
// identity because Cache Storage is shared across the origin.
const scope = self.registration.scope
const prefix = 'stalker-shell:' + encodeURIComponent(scope) + ':'
const nameForBuild = prefix + version
const index = new URL('index.html', scope).href
const shell = new Map(Object.entries(files).map(([path, integrity]) =>
  [new URL(path, scope).href, integrity]))

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(nameForBuild)
    try {
      await cache.addAll(Array.from(shell, ([url, integrity]) =>
        new Request(url, { credentials: 'omit', redirect: 'error', cache: 'no-store', integrity })))
    } catch (error) {
      await caches.delete(nameForBuild)
      throw error
    }
  })())
})

// Let the browser wait for old clients to close. Never reload an open draft.
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith(prefix) && key !== nameForBuild) await caches.delete(key)
    }
    await self.clients.claim()
  })())
})

self.addEventListener('fetch', event => {
  const request = event.request
  if (request.method !== 'GET' || request.headers.has('authorization') || request.headers.has('range')) return
  const url = new URL(request.url)
  url.hash = ''
  const key = url.href === scope ? index : url.href
  if (!shell.has(key)) return
  if (key === index ? request.mode !== 'navigate' : !['style', 'script', 'font', 'image', 'manifest'].includes(request.destination)) return
  // A late request from a closing client must not recreate a retired cache.
  event.respondWith(caches.match(key, { cacheName: nameForBuild })
    .then(response => response ?? fetch(request)))
})
