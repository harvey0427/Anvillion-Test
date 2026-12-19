// Anvillion PWA Service Worker (v16.19.39)
// Intentionally network-only so live builds & /api/event responses are NEVER stale,
// while still satisfying Chrome/Android/Desktop PWA installability + clean offline screen.
const SW_VERSION = 'anvillion-sw-16.19.39';

const OFFLINE_HTML = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Anvillion — Offline</title>
<style>
  html,body{margin:0;height:100%;background:#14080a;color:#FFF4E8;font-family:monospace;display:flex;align-items:center;justify-content:center;text-align:center;padding:24px;box-sizing:border-box}
  .card{max-width:380px;padding:24px 20px;background:#1e0f12;border:3px solid #FF9F1C;box-shadow:0 0 0 2px #0b0405,6px 6px 0 #080304}
  h1{margin:0 0 10px;font-size:20px;color:#FFD166;letter-spacing:1.5px}
  p{margin:0 0 18px;font-size:13px;line-height:1.6;color:#D6C4BC}
  button{background:#2d160c;color:#FFD166;border:3px solid #FF9F1C;padding:10px 18px;font:inherit;font-weight:700;cursor:pointer;letter-spacing:1px}
</style>
</head>
<body>
  <div class="card">
    <h1>THE FORGE IS OFFLINE</h1>
    <p>Anvillion needs an internet connection to heat the forge and sync Daily challenges.</p>
    <button onclick="location.reload()">RETRY CONNECTION</button>
  </div>
</body>
</html>`;

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (!req || req.method !== 'GET') return;
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(() => new Response(OFFLINE_HTML, {
        status: 503,
        headers: { 'Content-Type': 'text/html; charset=utf-8' },
      }))
    );
  }
});
