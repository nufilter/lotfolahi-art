// فقط فایل‌های ثابت کش می‌شوند؛ صفحات و اطلاعات همیشه از سرور خوانده می‌شوند.
var C = 'art-static-v1';
var ASSETS = ['/static/css/app.css', '/static/js/app.js', '/static/fonts/Vazirmatn.woff2', '/static/img/logo-sm.png', '/static/img/icon-192.png'];
self.addEventListener('install', function (e) { e.waitUntil(caches.open(C).then(function (c) { return c.addAll(ASSETS); })); self.skipWaiting(); });
self.addEventListener('activate', function (e) { e.waitUntil(caches.keys().then(function (ks) { return Promise.all(ks.filter(function (k) { return k !== C; }).map(function (k) { return caches.delete(k); })); })); self.clients.claim(); });
self.addEventListener('fetch', function (e) {
  var u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  if (u.pathname.startsWith('/static/')) {
    e.respondWith(caches.match(e.request).then(function (r) { return r || fetch(e.request); }));
  } else if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).catch(function () {
      return new Response('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><body style="font-family:tahoma;direction:rtl;text-align:center;padding:40px;background:#FBF5E3;color:#2E4A23"><h2>اتصال اینترنت برقرار نیست</h2><p>لطفاً اتصال را بررسی کنید و دوباره تلاش کنید.</p></body>', { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
    }));
  }
});
