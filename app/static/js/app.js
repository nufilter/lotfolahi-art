// سامانه آموزشگاه — رفتارهای سمت کاربر
// ناوبری سریع: صفحه‌ها بدون بارگذاری کامل عوض می‌شوند (فقط محتوای اصلی جایگزین می‌شود)
// و با لمس لینک، صفحه‌ی بعد از قبل دریافت می‌شود.
(function () {
  'use strict';
  var bridge = window.AndroidBridge;
  if (bridge && bridge.print) { window.print = function () { bridge.print(); }; }

  function barColor() {
    if (!bridge || !bridge.setBarColor) return;
    var m = document.querySelector('meta[name=theme-color]');
    try { bridge.setBarColor(m ? m.content : '#2E4A23'); } catch (e) {}
  }
  barColor();

  // ---------- نوار پیشرفت ----------
  var bar = document.getElementById('nprog'), barT;
  function start() {
    if (!bar) return;
    clearTimeout(barT);
    bar.style.transition = 'none'; bar.style.width = '0'; bar.offsetWidth; // reflow
    bar.style.transition = ''; bar.classList.add('on'); bar.style.width = '70%';
  }
  function done() {
    if (!bar) return;
    bar.style.width = '100%';
    barT = setTimeout(function () { bar.classList.remove('on'); bar.style.width = '0'; }, 250);
  }

  // ---------- پیش‌دریافت ----------
  var pref = {};
  var canAjax = !!(window.fetch && window.DOMParser && history.pushState);

  function sameOrigin(u) { return u.origin === location.origin; }
  function eligibleLink(a) {
    if (!a || !a.href || a.target || a.hasAttribute('download') || a.hasAttribute('data-no-ajax')) return false;
    var raw = a.getAttribute('href') || '';
    if (raw.charAt(0) === '#' || /^(tel|mailto|sms|javascript|intent):/i.test(raw)) return false;
    var u = new URL(a.href, location.href);
    if (!sameOrigin(u)) return false;
    if (/\.(apk|gz|zip|pdf|png|jpg)$/i.test(u.pathname) || u.pathname.indexOf('/admin/backups/') === 0 ||
        u.pathname.indexOf('/static/') === 0) return false;
    return true;
  }
  function fetchPage(url, opts) {
    opts = opts || {};
    opts.credentials = 'same-origin';
    opts.headers = opts.headers || {};
    opts.headers['X-Requested-With'] = 'fetch';
    return fetch(url, opts);
  }
  function prefetch(url) {
    if (pref[url] && Date.now() - pref[url].t < 8000) return;
    pref[url] = { t: Date.now(), p: fetchPage(url, { headers: { 'X-Prefetch': '1' } }) };
  }
  function take(url) {
    var e = pref[url];
    delete pref[url];
    if (e && Date.now() - e.t < 8000) return e.p;
    return fetchPage(url);
  }

  // ---------- جایگزینی صفحه ----------
  var PARTS = ['main', '.bottomnav', '.sidebar', '.topbar', '.demo-banner'];
  function swap(html, url, push) {
    var doc = new DOMParser().parseFromString(html, 'text/html');
    if (!doc.querySelector('main') || doc.body.className !== document.body.className) return false;
    for (var i = 0; i < PARTS.length; i++) {
      if (!!doc.querySelector(PARTS[i]) !== !!document.querySelector(PARTS[i])) return false;
    }
    PARTS.forEach(function (sel) {
      var n = doc.querySelector(sel), o = document.querySelector(sel);
      if (n && o) o.parentNode.replaceChild(document.importNode(n, true), o);
    });
    document.title = doc.title;
    var th = doc.documentElement.getAttribute('data-theme');
    if (th) document.documentElement.setAttribute('data-theme', th);
    var nm = doc.querySelector('meta[name=theme-color]'), om = document.querySelector('meta[name=theme-color]');
    if (nm && om) om.setAttribute('content', nm.getAttribute('content'));
    if (push) history.pushState({ x: 1 }, '', url);
    var hash = url.split('#')[1], target = hash && document.getElementById(hash);
    if (target) target.scrollIntoView(); else window.scrollTo(0, 0);
    var main = document.querySelector('main');
    if (main) main.classList.add('swap');
    barColor();
    return true;
  }

  function handle(respPromise, fallbackUrl, push, hash) {
    start();
    return respPromise.then(function (r) {
      var ct = r.headers.get('content-type') || '';
      if (ct.indexOf('text/html') < 0) { location.href = fallbackUrl; return; }
      return r.text().then(function (html) {
        var url = r.url + (hash ? '#' + hash : '');
        if (!swap(html, url, push)) location.href = r.url || fallbackUrl;
        done();
      });
    }).catch(function () {
      done();
      location.href = fallbackUrl;
    });
  }

  function go(url, push) {
    var u = new URL(url, location.href), hash = u.hash.slice(1);
    u.hash = '';
    return handle(take(u.href), url, push, hash);
  }

  if (canAjax) {
    history.replaceState({ x: 1 }, '', location.href);
    document.addEventListener('click', function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var a = e.target.closest('a');
      if (!eligibleLink(a)) return;
      e.preventDefault();
      go(a.href, true);
    });
    var hover = function (e) {
      var a = e.target.closest && e.target.closest('a');
      if (eligibleLink(a)) { var u = new URL(a.href); u.hash = ''; prefetch(u.href); }
    };
    document.addEventListener('touchstart', hover, { passive: true });
    document.addEventListener('mouseover', hover);
    window.addEventListener('popstate', function () { go(location.href, false); });
  }

  // ---------- فرم‌ها ----------
  document.addEventListener('submit', function (e) {
    var f = e.target;
    var msg = f.getAttribute('data-confirm');
    if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
    var btn = f.querySelector('button[type=submit],button:not([type])');
    var method = (f.getAttribute('method') || 'get').toLowerCase();
    var action = f.getAttribute('action') || location.pathname + location.search;
    if (!canAjax || f.hasAttribute('data-no-ajax') || !sameOrigin(new URL(action, location.href))) {
      if (btn) setTimeout(function () { btn.disabled = true; btn.textContent = 'در حال ارسال…'; }, 0);
      return;
    }
    e.preventDefault();
    if (btn) { btn.disabled = true; btn.setAttribute('data-t', btn.innerHTML); btn.textContent = 'در حال ارسال…'; }
    var fd = new FormData(f);
    if (method === 'get') {
      var u = new URL(action, location.href);
      u.search = new URLSearchParams(fd).toString();
      go(u.href, true);
      return;
    }
    handle(fetchPage(action, { method: 'POST', body: fd }), location.href, true).then(function () {
      if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = btn.getAttribute('data-t'); }
    });
  });

  // ---------- ابزارهای کوچک ----------
  document.addEventListener('click', function (e) {
    var t = e.target.closest('[data-toggle-pw]');
    if (t) { var i = document.getElementById(t.getAttribute('data-toggle-pw')); i.type = i.type === 'password' ? 'text' : 'password'; }
    var a = e.target.closest('[data-att-all]');
    if (a) {
      var v = a.getAttribute('data-att-all');
      document.querySelectorAll('input[type=radio][value=' + v + ']').forEach(function (r) { r.checked = true; });
    }
  });
  // قالب‌بندی سه‌رقمی مبلغ‌ها هنگام تایپ
  document.addEventListener('input', function (e) {
    if (!e.target.matches('input[data-money]')) return;
    var fa = '۰۱۲۳۴۵۶۷۸۹';
    var s = e.target.value.replace(/[۰-۹]/g, function (d) { return fa.indexOf(d); }).replace(/[^\d]/g, '');
    e.target.value = s ? Number(s).toLocaleString('en-US') : '';
    var h = e.target.parentElement.querySelector('[data-money-hint]');
    if (h) h.textContent = s ? Number(s).toLocaleString('fa-IR') + ' تومان' : '';
  });

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () { navigator.serviceWorker.register('/sw.js').catch(function () {}); });
  }
})();
