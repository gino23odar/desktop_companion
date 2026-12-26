// Only public shell assets. No API requests, credentials or offline outbox.
const cacheName = 'svinka-phone-v1';
const assets = new Set(['./', './phone.css', './phone.mjs', './app.webmanifest',
  './svinka-192.png', './svinka-512.png', '../api.mjs', '../model.mjs',
  '../preview.mjs', '../artwork-model.mjs'].map(path => new URL(path, self.location).href));
self.addEventListener('install', event => {
  event.waitUntil(caches.open(cacheName).then(cache => cache.addAll([...assets])));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(names => Promise.all(names
    .filter(key => key.startsWith('svinka-phone-') && key !== cacheName)
    .map(key => caches.delete(key)))));
});
self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET' || req.headers.has('Authorization') || !assets.has(req.url)) return;
  event.respondWith(fetch(req).catch(() => caches.match(req, {cacheName})));
});
