/* Bol Didi service worker: the app opens with no signal.
   App shell (page, words, styles, icons) is network-first with a cache fallback, so updates arrive
   whenever there is signal. Fonts are cache-first. /api/* is never cached: offline recordings are
   queued by the page itself in IndexedDB and sent when signal returns.
   VERSION must change whenever a shell file (anything in SHELL, or this file) changes: the new
   name makes the browser install a fresh cache and delete the old one. */
const VERSION = 'boldidi-v6';
const SHELL = ['/app', '/i18n.json', '/tokens.css', '/manifest.webmanifest', '/icon-192.png', '/icon-512.png', '/icon-maskable-512.png'];
const FONTS_CSS = 'https://fonts.googleapis.com/css2?family=Baloo+2:wght@500;700;800&family=Mukta:wght@400;500;600;700;800&family=Noto+Sans+Kannada:wght@400;600;800&family=Noto+Sans+Tamil:wght@400;600;800&family=Noto+Sans+Telugu:wght@400;600;800&family=Noto+Sans+Bengali:wght@400;600;800&display=swap';

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(VERSION);
    await c.addAll(SHELL);
    try { await c.add(new Request(FONTS_CSS, { mode: 'cors' })); } catch (err) { /* fonts are a nicety; the shell is not */ }
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k !== VERSION) await caches.delete(k);
    await self.clients.claim();
  })());
});

async function networkFirst(req, key) {
  const c = await caches.open(VERSION);
  try {
    const res = await fetch(req, { cache: 'no-cache' });   // revalidate with the server, never the HTTP cache's stale copy
    if (res.ok) c.put(key || req, res.clone());
    return res;
  } catch (err) {
    const hit = await c.match(key || req, { ignoreSearch: true });
    if (hit) return hit;
    throw err;
  }
}

async function cacheFirst(req) {
  const c = await caches.open(VERSION);
  const hit = await c.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok || res.type === 'opaque') c.put(req, res.clone());
  return res;
}

// The page sends the font files this phone actually used, so they open offline next time.
self.addEventListener('message', e => {
  const urls = (e.data && e.data.cacheFonts || []).filter(u => u.startsWith('https://fonts.gstatic.com/'));
  if (!urls.length) return;
  e.waitUntil(caches.open(VERSION).then(c => Promise.all(urls.map(u => c.match(u).then(hit => hit || c.add(new Request(u, { mode: 'cors' })).catch(() => {}))))));
});

self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET') return;
  if (url.origin === location.origin) {
    if (url.pathname.startsWith('/api/') || url.pathname === '/register') return;
    if (req.mode === 'navigate' && url.pathname === '/app') return e.respondWith(networkFirst(req, '/app'));
    if (SHELL.includes(url.pathname)) return e.respondWith(networkFirst(req, url.pathname));
    return;
  }
  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') e.respondWith(cacheFirst(req));
});
