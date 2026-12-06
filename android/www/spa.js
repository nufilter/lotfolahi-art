/* اپ آموزشگاه هنرهای تجسمی مهدیه لطف‌اللهی — همه‌ی صفحات داخل خود اپ هستند و فقط داده از سرور می‌آید. */
(function () {
  'use strict';
  var CFG = window.APP_CONFIG || {};
  var API = (CFG.api || '').replace(/\/$/, '');
  var bridge = window.AndroidBridge || null;
  var S = { token: null, user: null, me: null };
  var CACHE = {};
  var $ = function (s) { return document.querySelector(s); };

  // ---------------- ابزارها ----------------
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function fa(s) { return String(s == null ? '' : s).replace(/\d/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'[d]; }); }
  function money(v) { var n = Math.abs(Number(v || 0)); return fa(n.toLocaleString('en-US')).replace(/,/g, '٬'); }
  function ic(n) { return '<svg class="i"><use href="#' + n + '"/></svg>'; }
  function pill(t, c) { return '<span class="pill ' + (c || '') + '">' + esc(t) + '</span>'; }
  function demo(o) { return o && o.is_demo ? ' <span class="pill demo">آزمایشی</span>' : ''; }
  function empty(t) { return '<div class="empty"><img src="/static/img/logo-sm.png" alt=""><div>' + esc(t) + '</div></div>'; }
  function m(v, neg) { return '<span class="money ' + (neg && v > 0 ? 'neg' : '') + '">' + money(v) + ' <small>تومان</small></span>'; }
  function finPill(st, lbl) { return pill(lbl || { debtor: 'بدهکار', settled: 'تسویه ✓', creditor: 'بستانکار' }[st] || '—', { debtor: 'r', settled: '', creditor: 'y' }[st] || 'g'); }
  function attPill(st, lbl) { return pill(lbl, { present: '', absent: 'r', late: 'y', excused: 'g', canceled: 'g' }[st] || 'g'); }
  function ratePill(r) { return r == null ? '' : pill('حضور ' + fa(r) + '٪', r >= 85 ? '' : (r >= 70 ? 'y' : 'r')); }
  function attBadges(a) {
    a = a || {};
    var h = pill(fa(a.present || 0) + ' حاضر');
    if (a.late) h += ' ' + pill(fa(a.late) + ' تأخیر', 'y');
    if (a.absent) h += ' ' + pill(fa(a.absent) + ' غایب', 'r');
    if (a.excused) h += ' ' + pill(fa(a.excused) + ' موجه', 'g');
    return h;
  }
  function card(inner, cls) { return '<div class="card ' + (cls || '') + '">' + inner + '</div>'; }
  function head(t, extra) { return '<div class="card-head"><h2>' + t + '</h2>' + (extra || '') + '</div>'; }
  function li(opts) {
    var inner = '<div class="avatar ' + (opts.ac || '') + '">' + (opts.av || '') + '</div><div class="grow"><div class="t">' + (opts.t || '') + '</div>' +
      (opts.s ? '<div class="s">' + opts.s + '</div>' : '') + '</div>';
    return '<li>' + (opts.href ? '<a class="rowlink" href="' + opts.href + '">' + inner + '</a>' : inner) + (opts.end || '') + '</li>';
  }
  function field(label, input, hint) { return '<div class="field"><label>' + label + '</label>' + input + (hint ? '<div class="hint">' + hint + '</div>' : '') + '</div>'; }
  function inp(name, val, extra) { return '<input name="' + name + '" value="' + esc(val == null ? '' : val) + '" ' + (extra || '') + '>'; }
  function sel(name, opts, cur, extra) {
    return '<select name="' + name + '" ' + (extra || '') + '>' + opts.map(function (o) {
      return '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(cur) ? ' selected' : '') + '>' + esc(o[1]) + '</option>';
    }).join('') + '</select>';
  }
  function moneyInp(name, val, extra) { return '<input name="' + name + '" data-money inputmode="numeric" dir="ltr" value="' + (val ? Number(val).toLocaleString('en-US') : '') + '" ' + (extra || '') + '><div class="hint" data-money-hint></div>'; }
  function role() { return S.user ? S.user.role : ''; }
  function isAdmin() { return role() === 'admin'; }

  var toastT;
  function toast(msg, kind) {
    var t = $('#toast');
    t.textContent = msg; t.className = 'toast on ' + (kind || '');
    clearTimeout(toastT); toastT = setTimeout(function () { t.className = 'toast'; }, 3200);
  }

  // ---------------- ارتباط با سرور ----------------
  function req(method, path, body, form) {
    var h = {};
    if (S.token) h.Authorization = 'Bearer ' + S.token;
    var b;
    if (form) b = form;
    else if (body !== undefined) { h['Content-Type'] = 'application/json'; b = JSON.stringify(body); }
    return fetch(API + '/api/v1' + path, { method: method, headers: h, body: b, cache: 'no-store' })
      .catch(function () { throw new Error('اتصال به سرور برقرار نشد. اینترنت را بررسی کنید.'); })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (r.status === 401 && path !== '/login') { logout(true); throw new Error(j.error || 'لطفاً دوباره وارد شوید.'); }
          if (!r.ok) throw new Error(j.error || 'خطا در انجام درخواست');
          return j;
        });
      });
  }
  function post(path, body, form) { return req('POST', path, body, form).then(function (j) { CACHE = {}; return j; }); }
  function del(path) { return req('DELETE', path).then(function (j) { CACHE = {}; return j; }); }

  function saveSession() {
    try {
      localStorage.setItem('art_token', S.token || '');
      localStorage.setItem('art_user', JSON.stringify(S.user || null));
      localStorage.setItem('art_me', JSON.stringify(S.me || null));
    } catch (e) {}
  }
  function loadSession() {
    try {
      S.token = localStorage.getItem('art_token') || null;
      S.user = JSON.parse(localStorage.getItem('art_user') || 'null');
      S.me = JSON.parse(localStorage.getItem('art_me') || 'null');
    } catch (e) {}
  }
  function logout(silent) {
    if (S.token && !silent) req('POST', '/logout').catch(function () {});
    S.token = null; S.user = null; S.me = null; CACHE = {};
    saveSession();
    location.hash = '#/login';
    if (silent) route();
  }
  function applyTheme(t) {
    t = t || (S.user && S.user.theme) || 'leaf';
    document.documentElement.setAttribute('data-theme', t);
    var bar = (S.me && S.me.themes && S.me.themes[t]) ? S.me.themes[t].bar : '#2E4A23';
    if (bridge && bridge.setBarColor) { try { bridge.setBarColor(bar); } catch (e) {} }
  }
  function refreshMe() {
    return req('GET', '/me').then(function (j) { S.me = j; S.user = j.user; saveSession(); applyTheme(); return j; });
  }

  // ---------------- ناوبری ----------------
  var NAV = {
    admin: [['/home', 'خانه', 'home'], ['/students', 'هنرجویان', 'users'], ['/classes', 'کلاس‌ها', 'palette'], ['/finance', 'مالی', 'wallet'], ['/more', 'بیشتر', 'grid']],
    secretary: [['/home', 'خانه', 'home'], ['/students', 'هنرجویان', 'users'], ['/classes', 'کلاس‌ها', 'palette'], ['/attendance', 'حضور', 'check'], ['/more', 'بیشتر', 'grid']],
    teacher: [['/home', 'خانه', 'home'], ['/classes', 'کلاس‌ها', 'palette'], ['/attendance', 'حضور', 'check'], ['/calendar', 'تقویم', 'cal'], ['/more', 'بیشتر', 'grid']],
    student: [['/home', 'پرونده', 'home'], ['/classes', 'کلاس‌ها', 'palette'], ['/attendance', 'حضور', 'check'], ['/calendar', 'تقویم', 'cal'], ['/more', 'بیشتر', 'grid']]
  };
  function setNav(path) {
    var n = $('#nav');
    if (!S.user) { n.innerHTML = ''; n.style.display = 'none'; return; }
    n.style.display = '';
    n.innerHTML = (NAV[role()] || []).map(function (x) {
      var on = path === x[0] || (x[0] !== '/home' && path.indexOf(x[0]) === 0);
      return '<a href="#' + x[0] + '" class="' + (on ? 'on' : '') + '">' + ic(x[2]) + x[1] + '</a>';
    }).join('');
  }
  function topLevel(path) { return (NAV[role()] || []).some(function (x) { return x[0] === path; }); }

  var V = {};
  var ROUTES = [];
  function R(p, v) { ROUTES.push([p.split('/'), v]); }
  function match(path) {
    var xs = path.split('/');
    for (var i = 0; i < ROUTES.length; i++) {
      var ps = ROUTES[i][0], ok = ps.length === xs.length, prm = {};
      for (var j = 0; ok && j < ps.length; j++) {
        if (ps[j].charAt(0) === ':') prm[ps[j].slice(1)] = decodeURIComponent(xs[j]);
        else if (ps[j] !== xs[j]) ok = false;
      }
      if (ok) return [ROUTES[i][1], prm];
    }
    return null;
  }

  var seq = 0, CUR = null;
  function parseHash() {
    var h = location.hash.slice(1) || '/home';
    var i = h.indexOf('?'), path = i < 0 ? h : h.slice(0, i), q = {};
    if (i >= 0) new URLSearchParams(h.slice(i + 1)).forEach(function (v, k) { q[k] = v; });
    return { path: path, q: q };
  }
  function route() {
    var my = ++seq, h = parseHash(), path = h.path, q = h.q;
    if (!S.token) { if (path !== '/login') { location.hash = '#/login'; return; } }
    else if (S.user && S.user.must_change && path !== '/password') { location.hash = '#/password'; return; }
    else if (path === '/login') { location.hash = '#/home'; return; }
    var mm = match(path) || [V.home, {}], v = mm[0], p = mm[1];
    CUR = { v: v, p: p, q: q, path: path };
    document.body.classList.toggle('auth', v === V.login);
    setNav(path);
    $('#back').style.visibility = (S.user && !topLevel(path) && v !== V.login && v !== V.password) ? 'visible' : 'hidden';
    var paths = v.data ? v.data(p, q) : [];
    var cached = paths.map(function (x) { return CACHE[x]; });
    var hasCache = paths.length && cached.every(Boolean);
    if (!paths.length) { paint(v, [], p, q, true); return; }
    if (hasCache) paint(v, cached, p, q, true);
    else { $('#view').innerHTML = '<div class="loader"><i></i><i></i><i></i></div>'; setTitle(v.title || ''); }
    Promise.all(paths.map(function (x) { return req('GET', x); })).then(function (fresh) {
      paths.forEach(function (x, i) { CACHE[x] = fresh[i]; });
      if (my !== seq) return;
      if (!hasCache || JSON.stringify(fresh) !== JSON.stringify(cached)) paint(v, fresh, p, q, !hasCache);
    }).catch(function (e) {
      if (my !== seq) return;
      if (!hasCache) $('#view').innerHTML = card('<div class="empty"><b>' + esc(e.message) + '</b><br><br><button class="btn" data-act="reload">تلاش دوباره</button></div>');
      else toast(e.message, 'err');
    });
  }
  function setTitle(t) { $('#title').textContent = t || ((S.me && S.me.brand && S.me.brand.short) || 'آموزشگاه لطف‌اللهی'); }
  function paint(v, d, p, q, first) {
    var y = window.scrollY;
    setTitle(typeof v.title === 'function' ? v.title(d, p, q) : v.title);
    $('#view').innerHTML = v.render(d, p, q);
    if (first) window.scrollTo(0, 0); else window.scrollTo(0, y);
    if (v.mount) v.mount(d, p, q);
  }
  function go(h) { if (location.hash === h) route(); else location.hash = h; }
  function reload() { CACHE = {}; route(); }

  // ---------------- رویدادها ----------------
  var ACT = {}, FORM = {};
  document.addEventListener('click', function (e) {
    var a = e.target.closest('[data-act]');
    if (a) { e.preventDefault(); var fn = ACT[a.getAttribute('data-act')]; if (fn) fn(a); return; }
    var x = e.target.closest('a[href]');
    if (x) {
      var href = x.getAttribute('href');
      if (/^(https?:|tel:|mailto:|sms:)/.test(href)) { e.preventDefault(); openExternal(href); }
    }
  });
  function collect(f) {
    var o = {};
    new FormData(f).forEach(function (v, k) {
      if (v instanceof File) return;
      if (f.querySelector('[name="' + k + '"][data-money]')) v = String(v).replace(/[^\d۰-۹]/g, '');
      if (k in o) { if (!Array.isArray(o[k])) o[k] = [o[k]]; o[k].push(v); } else o[k] = v;
    });
    f.querySelectorAll('input[type=checkbox][data-list]').forEach(function (c) { if (!(c.name in o)) o[c.name] = []; else if (!Array.isArray(o[c.name])) o[c.name] = [o[c.name]]; });
    return o;
  }
  document.addEventListener('submit', function (e) {
    var f = e.target, name = f.getAttribute('data-form');
    if (!name || !FORM[name]) return;
    e.preventDefault();
    var c = f.getAttribute('data-confirm');
    var run = function () {
      var btn = f.querySelector('button[type=submit],button:not([type])');
      var bt = btn ? btn.innerHTML : '';
      if (btn) { btn.disabled = true; btn.textContent = 'در حال ارسال…'; }
      Promise.resolve().then(function () { return FORM[name](collect(f), f); }).catch(function (err) {
        toast(err.message, 'err');
      }).then(function () { if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = bt; } });
    };
    if (c) confirmBox(c, run); else run();
  });
  document.addEventListener('input', function (e) {
    if (!e.target.matches('input[data-money]')) return;
    var s = e.target.value.replace(/[۰-۹]/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'.indexOf(d); }).replace(/[^\d]/g, '');
    e.target.value = s ? Number(s).toLocaleString('en-US') : '';
    var h = e.target.parentElement.querySelector('[data-money-hint]');
    if (h) h.textContent = s ? money(s) + ' تومان' : '';
  });
  function confirmBox(msg, yes) {
    var d = $('#dlg');
    d.innerHTML = '<div class="dlg-box"><p>' + esc(msg) + '</p><div class="actions" style="justify-content:flex-end"><button class="btn sec" data-dlg="0">انصراف</button><button class="btn" data-dlg="1">تأیید</button></div></div>';
    d.className = 'dlg on';
    d.onclick = function (e) {
      var b = e.target.closest('[data-dlg]');
      if (!b && e.target !== d) return;
      d.className = 'dlg'; d.onclick = null;
      if (b && b.getAttribute('data-dlg') === '1') yes();
    };
  }
  function promptBox(msg, def, yes) {
    var d = $('#dlg');
    d.innerHTML = '<div class="dlg-box"><p>' + esc(msg) + '</p><input id="dlgin" value="' + esc(def) + '"><div class="actions" style="justify-content:flex-end;margin-top:10px"><button class="btn sec" data-dlg="0">انصراف</button><button class="btn" data-dlg="1">تأیید</button></div></div>';
    d.className = 'dlg on';
    d.onclick = function (e) {
      var b = e.target.closest('[data-dlg]');
      if (!b) return;
      var v = $('#dlgin').value;
      d.className = 'dlg'; d.onclick = null;
      if (b.getAttribute('data-dlg') === '1') yes(v);
    };
  }
  function openExternal(url) {
    if (bridge && bridge.openExternal) bridge.openExternal(url); else window.open(url, '_blank');
  }
  function copyText(t) {
    if (bridge && bridge.copy) { bridge.copy(t); toast('کپی شد.'); return; }
    if (navigator.clipboard) navigator.clipboard.writeText(t).then(function () { toast('کپی شد.'); });
  }
  ACT.reload = reload;
  ACT.back = function () { history.back(); };
  ACT.copy = function (el) { copyText(el.getAttribute('data-text')); };
  ACT.logout = function () { confirmBox('از حساب خارج می‌شوید؟', function () { logout(false); }); };
  window.addEventListener('hashchange', route);

  // ---------------- پیام از سیم‌کارت گوشی ----------------
  // list: [{phone, text}] — در اپ با سیم‌کارت خود گوشی ارسال می‌شود.
  function sendSms(list) {
    return new Promise(function (resolve) {
      if (bridge && bridge.sendSms) {
        window.__smsResult = function (j) { try { resolve(JSON.parse(j)); } catch (e) { resolve({}); } };
        bridge.sendSms(JSON.stringify(list));
      } else {
        var nums = list.map(function (x) { return x.phone; }).join(',');
        location.href = 'sms:' + nums + '?body=' + encodeURIComponent(list[0] ? list[0].text : '');
        resolve({ mode: 'app' });
      }
    });
  }
  function smsReport(r) {
    if (r.mode === 'sim') toast('پیام از سیم‌کارت گوشی ارسال شد: ' + fa(r.sent || 0) + ' موفق' + (r.failed ? '، ' + fa(r.failed) + ' ناموفق' : ''), r.failed ? 'err' : '');
    else if (r.mode === 'app') toast('برنامه‌ی پیامک گوشی باز شد؛ «ارسال» را بزنید.');
    else if (r.error) toast(r.error, 'err');
  }
  function credsBox(j, title) {
    var text = j.sms_text || ('نام کاربری: ' + j.username + '\nرمز موقت: ' + j.password);
    var d = $('#dlg');
    d.innerHTML = '<div class="dlg-box"><h3>' + esc(title || 'اطلاعات ورود') + '</h3><div class="alert secret" style="margin-top:8px">نام کاربری: <b dir="ltr">' + esc(j.username) +
      '</b><br>رمز موقت: <b dir="ltr">' + esc(j.password) + '</b></div><div class="actions">' +
      (j.phone ? '<button class="btn" data-cred="sms">' + ic('sms') + ' ارسال پیامک از گوشی</button>' : '') +
      '<button class="btn sec" data-cred="copy">کپی</button><button class="btn sec" data-cred="close">بستن</button></div></div>';
    d.className = 'dlg on';
    d.onclick = function (e) {
      var b = e.target.closest('[data-cred]');
      if (!b) return;
      var k = b.getAttribute('data-cred');
      if (k === 'sms') sendSms([{ phone: j.phone, text: text }]).then(smsReport);
      if (k === 'copy') copyText(text);
      if (k === 'close') { d.className = 'dlg'; d.onclick = null; }
    };
  }

  // =====================================================================
  //                               صفحات
  // =====================================================================

  // ---------- ورود ----------
  V.login = {
    title: 'ورود',
    render: function () {
      var b = (S.me && S.me.brand) || {};
      return '<div class="auth-box"><div class="auth-brand"><img src="/static/img/logo-sm.png" alt=""><div class="k">آموزشگاه هنرهای تجسمی</div><h1>مهدیه لطف‌اللهی</h1></div>' +
        '<div class="auth-card"><form data-form="login" autocomplete="on">' +
        field('نام کاربری یا شماره موبایل', '<input name="username" dir="ltr" autocapitalize="off" autocorrect="off" required>') +
        field('رمز عبور', '<div class="pw-wrap"><input id="pw" type="password" name="password" dir="ltr" required><button type="button" class="iconbtn" data-act="togglepw" aria-label="نمایش رمز">👁</button></div>') +
        '<button class="btn block" type="submit">ورود</button></form>' +
        '<p class="muted" style="font-size:.8rem;margin-top:12px;text-align:center">رمز خود را فراموش کرده‌اید؟ با دفتر آموزشگاه تماس بگیرید.</p></div>' +
        '<div class="auth-foot">«هنر، آغازی برای دیدن زیبایی جهان»</div></div>';
    }
  };
  ACT.togglepw = function () { var i = $('#pw'); i.type = i.type === 'password' ? 'text' : 'password'; };
  FORM.login = function (o) {
    return req('POST', '/login', o).then(function (j) {
      S.token = j.token; S.user = j.user; saveSession();
      return refreshMe().then(function () { go(S.user.must_change ? '#/password' : '#/home'); });
    });
  };

  V.password = {
    title: 'تغییر رمز عبور',
    render: function () {
      return (S.user && S.user.must_change ? '<div class="alert warning">برای امنیت حساب، رمز موقت را به یک رمز شخصی تغییر دهید.</div>' : '') +
        card('<form data-form="password">' + field('رمز فعلی (یا رمز موقت)', '<input type="password" name="current" dir="ltr" required>') +
          field('رمز جدید', '<input type="password" name="new" dir="ltr" minlength="8" required>', 'حداقل ۸ کاراکتر، ترکیب حرف و عدد') +
          field('تکرار رمز جدید', '<input type="password" name="repeat" dir="ltr" minlength="8" required>') +
          '<button class="btn block">ذخیره</button></form>') +
        (S.user && S.user.must_change ? '<button class="btn sec block" data-act="logout">خروج</button>' : '');
    }
  };
  FORM.password = function (o) {
    if (o.new !== o.repeat) throw new Error('رمز جدید و تکرار آن یکسان نیستند.');
    return post('/me/password', { current: o.current, new: o.new }).then(function (j) {
      toast(j.message); return refreshMe().then(function () { go('#/home'); });
    });
  };

  // ---------- خانه ----------
  V.home = {
    title: function () { return (S.me && S.me.brand && S.me.brand.short) || 'خانه'; },
    data: function () { return ['/home']; },
    render: function (d) {
      d = d[0];
      if (role() === 'student') return homeStudent(d);
      var h = '<div class="page-head"><div><h1>سلام، ' + esc(S.user.name) + '</h1><div class="sub">' + esc(d.today_long) + '</div></div></div>';
      if (d.stats) {
        h += '<div class="stats"><div class="stat"><div class="v">' + fa(d.stats.students) + '</div><div class="l">هنرجوی فعال</div></div>' +
          '<div class="stat y"><div class="v">' + fa(d.stats.classes) + '</div><div class="l">کلاس جاری</div></div>';
        if (d.finance) h += '<a class="stat o" href="#/finance"><div class="v">' + money(d.finance.month) + '</div><div class="l">دریافتی این ماه (تومان)</div></a>' +
          '<a class="stat r" href="#/finance?status=debtor"><div class="v">' + money(d.finance.debt) + '</div><div class="l">بدهی (' + fa(d.finance.debtors) + ' نفر)</div></a>';
        else h += '<div class="stat o"><div class="v">' + fa(d.today_classes.length) + '</div><div class="l">کلاس امروز</div></div><div class="stat p"><div class="v">' + fa(d.reminders.length) + '</div><div class="l">یادآوری امروز</div></div>';
        h += '</div>';
      }
      if (d.finance && d.finance.pending_claims) h += '<a class="alert warning" style="display:block" href="#/claims">' + fa(d.finance.pending_claims) + ' پرداخت کارت‌به‌کارت منتظر تأیید شماست ←</a>';
      if (d.reports_unseen) h += '<a class="alert success" style="display:block" href="#/daily">' + fa(d.reports_unseen) + ' گزارش روزانه‌ی خوانده‌نشده از کارکنان ←</a>';
      if (d.report_today !== undefined) {
        h += d.report_today ? '<a class="alert success" style="display:block" href="#/daily">گزارش امروز ارسال شده' + (d.report_today === 'seen' ? ' و مدیر آن را خوانده است ✓' : '') + '</a>'
          : '<a class="alert warning" style="display:block" href="#/daily">✍ گزارش روزانه‌ی امروز را هنوز ننوشته‌اید ←</a>';
      }
      if (d.stats) h += '<div class="actions" style="margin-bottom:14px"><a class="btn warm" href="#/students/new">' + ic('plus') + ' هنرجوی جدید</a><a class="btn sec" href="#/messages">' + ic('sms') + ' ارسال پیام</a></div>';
      h += card(head('کلاس‌های امروز') + '<ul class="list">' + (d.today_classes.length ? d.today_classes.map(function (k) {
        return li({ av: ic('clock'), t: esc(k.title) + demo(k), s: esc(k.schedule) + (k.room ? ' · ' + esc(k.room) : '') + (k.teacher && role() !== 'teacher' ? ' · ' + esc(k.teacher) : ''),
          href: '#/class/' + k.id, end: '<a class="btn sm" href="#/attendance/' + k.id + '">' + ic('check') + ' حضور</a>' });
      }).join('') : '<li>' + empty('امروز کلاسی برنامه‌ریزی نشده است.') + '</li>') + '</ul>');
      h += remCard(d.reminders);
      if (d.classes) h += '<h2 style="margin:14px 0 10px">کلاس‌های من</h2>' + d.classes.map(classCard).join('');
      h += newsCard(d.news);
      return h;
    }
  };
  function remCard(rem) {
    if (!rem || !rem.length) return '';
    return card(head('یادآوری‌های امروز', '<a href="#/calendar">تقویم</a>') + '<ul class="list">' + rem.map(function (r) {
      return li({ av: ic('bell'), ac: 'o', t: esc(r.title), s: (r.time ? fa(r.time) + ' · ' : '') + esc(r.scope_label) });
    }).join('') + '</ul>');
  }
  function newsCard(news) {
    if (!news || !news.length) return '';
    return card(head('اطلاعیه‌ها', '<a href="#/announcements">همه</a>') + '<ul class="list">' + news.map(function (a) {
      return li({ av: ic('bell'), t: esc(a.title), s: esc(a.date) });
    }).join('') + '</ul>');
  }
  function classCard(k) {
    return '<a class="card" href="#/class/' + k.id + '" style="display:block;color:inherit;text-decoration:none"><div class="card-head" style="margin-bottom:2px"><h3>' + esc(k.title) + demo(k) + '</h3>' +
      pill(k.status_label, { open: 'y', running: '', finished: 'g', canceled: 'r' }[k.status]) + '</div><small class="muted">' + esc(k.schedule) +
      (k.teacher && role() !== 'teacher' ? ' · ' + esc(k.teacher) : '') + ' · ' + fa(k.active_count) + ' هنرجو</small></a>';
  }
  function homeStudent(d) {
    var f = d.finance;
    var h = '<div class="page-head"><div><h1>سلام، ' + esc(d.student.first_name) + ' 🎨</h1><div class="sub">' + esc(d.today_long) + '</div></div></div>';
    h += '<a class="card" href="#/myfinance" style="display:flex;align-items:center;gap:12px;text-decoration:none;color:inherit"><div class="avatar ' + (f.balance > 0 ? 'o' : '') + '">' + ic('wallet') + '</div>' +
      '<div style="flex:1"><b>وضعیت مالی من</b><br><small class="muted">' + (f.balance > 0 ? 'مانده: ' + money(f.balance) + ' تومان' : (f.balance < 0 ? 'بستانکار: ' + money(f.balance) + ' تومان' : 'حساب شما تسویه است')) + '</small>' +
      (f.charged ? '<div class="progress" style="margin-top:6px"><i style="width:' + Math.min(100, Math.round(f.paid * 100 / f.charged)) + '%"></i></div>' : '') + '</div>' + finPill(f.status, f.status_label) + '</a>';
    h += remCard(d.reminders) + newsCard(d.news);
    h += '<h2 style="margin:14px 0 10px">📒 پرونده‌ی آموزشی</h2>' + recordHtml(d.record, false);
    return h;
  }
  function recordHtml(days, canDel) {
    if (!days || !days.length) return card(empty('هنوز چیزی در پرونده ثبت نشده است.'));
    return days.map(function (day) {
      return '<div class="rec-day"><div class="rec-date">' + esc(day.date_j) + '</div>' + day.items.map(function (it) {
        if (it.kind === 'note') return '<div class="rec-item note"><div class="rec-ic">✍</div><div class="grow"><div class="rec-text">' + esc(it.text) + '</div><small class="muted">' + esc(it.author) + (it.cls ? ' · ' + esc(it.cls) : '') + '</small></div>' +
          ((canDel && (isAdmin() || it.author_id === S.user.id)) ? '<button class="iconbtn" data-act="delnote" data-id="' + it.id + '" aria-label="حذف">✕</button>' : '') + '</div>';
        if (it.kind === 'evaluation') return '<div class="rec-item eval"><div class="rec-ic">★</div><div class="grow"><b>' + esc(it.title || 'ارزشیابی') + '</b>' + (it.score != null ? ' ' + pill(fa(it.score) + ' از ۲۰') : '') +
          (it.text ? '<div class="rec-text">' + esc(it.text) + '</div>' : '') + '<small class="muted">' + esc(it.author) + (it.cls ? ' · ' + esc(it.cls) : '') + '</small></div></div>';
        return '<div class="rec-item att"><div class="rec-ic">' + ic('check') + '</div><div class="grow">' + esc(it.cls) + (it.topic ? ' · <small>' + esc(it.topic) + '</small>' : '') + (it.text ? '<div class="s muted">' + esc(it.text) + '</div>' : '') + '</div>' +
          attPill(it.canceled ? 'canceled' : it.status, it.status_label) + '</div>';
      }).join('') + '</div>';
    }).join('');
  }
  ACT.delnote = function (el) {
    confirmBox('این نوشته حذف شود؟', function () { del('/notes/' + el.getAttribute('data-id')).then(function () { toast('حذف شد.'); route(); }).catch(function (e) { toast(e.message, 'err'); }); });
  };

  // ---------- هنرجویان ----------
  V.students = {
    title: 'هنرجویان',
    data: function (p, q) { return ['/students?q=' + encodeURIComponent(q.q || '') + '&status=' + (q.status || '')]; },
    render: function (d, p, q) {
      var items = d[0].items;
      return '<form class="search" data-form="ssearch"><input name="q" value="' + esc(q.q || '') + '" placeholder="جستجو: نام، موبایل، کد ملی"><button class="btn sec">' + ic('search') + '</button></form>' +
        (role() !== 'teacher' ? '<div class="tabs">' + [['', 'همه'], ['active', 'فعال'], ['inactive', 'غیرفعال']].map(function (t) {
          return '<a href="#/students?status=' + t[0] + '&q=' + encodeURIComponent(q.q || '') + '" class="' + ((q.status || '') === t[0] ? 'on' : '') + '">' + t[1] + '</a>';
        }).join('') + '</div>' : '') +
        card('<ul class="list">' + (items.length ? items.map(function (s) {
          return li({ av: esc(s.first_name.charAt(0)), t: esc(s.name) + demo(s), s: fa(s.phone) + (s.status === 'inactive' ? ' · ' + pill('غیرفعال', 'r') : ''), href: '#/student/' + s.id });
        }).join('') : '<li>' + empty('هنرجویی پیدا نشد.') + '</li>') + '</ul>') +
        (role() !== 'teacher' ? '<a class="fab" href="#/students/new" aria-label="ثبت هنرجو">' + ic('plus') + '</a>' : '');
    }
  };
  FORM.ssearch = function (o) { go('#/students?q=' + encodeURIComponent(o.q || '')); };

  V.student = {
    title: function (d) { return d[0].student.name; },
    data: function (p) { return ['/students/' + p.id]; },
    render: function (d) {
      d = d[0];
      var s = d.student, inf = d.info, h = '';
      h += '<div class="page-head"><div style="display:flex;align-items:center;gap:12px"><div class="avatar" style="width:50px;height:50px;font-size:1.2rem">' + esc(s.first_name.charAt(0)) + '</div><div><h1>' + esc(s.name) + demo(s) + '</h1><div class="sub">' +
        (s.status === 'active' ? 'فعال' : 'غیرفعال') + '</div></div></div>' + (inf ? '<a class="btn sec sm" href="#/student/' + s.id + '/edit">ویرایش</a>' : '') + '</div>';
      h += '<div class="actions" style="margin-bottom:12px"><a class="btn sec sm" href="tel:' + esc(s.phone) + '">☎ تماس</a><button class="btn sec sm" data-act="smsone" data-phone="' + esc(s.phone) + '" data-name="' + esc(s.name) + '">' + ic('sms') + ' پیامک</button>' +
        (d.can_note ? '<a class="btn sm" href="#/note/' + s.id + '">✍ نوشته برای امروز</a>' : '') + '</div>';
      if (d.ledger) {
        var L = d.ledger;
        h += '<a class="card" href="#/ledger/' + s.id + '" style="display:flex;gap:12px;align-items:center;text-decoration:none;color:inherit"><div class="avatar ' + (L.balance > 0 ? 'o' : '') + '">' + ic('wallet') + '</div><div style="flex:1"><b>تراز مالی</b><br><small class="muted">شهریه ' +
          money(L.charged) + ' · پرداختی ' + money(L.paid) + '</small></div><div style="text-align:left">' + finPill(L.status, L.status_label) + (L.balance ? '<div class="money ' + (L.balance > 0 ? 'neg' : '') + '">' + money(L.balance) + '</div>' : '') + '</div></a>';
      }
      if (inf) {
        var kv = [['موبایل', fa(inf.phone)], inf.guardian_name || inf.guardian_phone ? ['ولی', esc(inf.guardian_name) + ' ' + fa(inf.guardian_phone)] : null,
          inf.birth_date ? ['تاریخ تولد', fa(inf.birth_date)] : null, inf.national_code ? ['کد ملی', fa(inf.national_code)] : null,
          inf.address ? ['آدرس', esc(inf.address)] : null, inf.notes ? ['یادداشت', esc(inf.notes)] : null,
          ['حساب ورود', inf.account ? '<span dir="ltr">' + esc(inf.account) + '</span>' + (inf.account_pending ? ' ' + pill('هنوز وارد نشده', 'y') : '') : 'ندارد']].filter(Boolean);
        h += card('<dl class="kv">' + kv.map(function (x) { return '<dt>' + x[0] + '</dt><dd>' + x[1] + '</dd>'; }).join('') + '</dl>' +
          '<div class="actions" style="margin-top:12px"><button class="btn sec sm" data-act="account" data-id="' + s.id + '">' + ic('key') + (inf.account ? ' رمز جدید' : ' ساخت حساب ورود') + '</button>' +
          '<button class="btn sec sm" data-act="sstatus" data-id="' + s.id + '">' + (s.status === 'active' ? 'غیرفعال کردن' : 'فعال کردن') + '</button></div>');
      }
      h += '<h2 style="margin:16px 0 10px">کلاس‌ها</h2>';
      h += d.enrollments.length ? d.enrollments.map(function (e) {
        var x = '<div class="card-head"><div><h3><a href="#/class/' + e.class.id + '">' + esc(e.class.title) + '</a></h3><small class="muted">' + esc(e.class.schedule) + '</small></div>' + pill(e.status_label, { active: '', withdrawn: 'r', completed: 'g' }[e.status]) + '</div>' +
          '<div style="margin-bottom:6px">' + attBadges(e.att) + '</div>';
        if (e.fee !== undefined) {
          x += '<dl class="kv"><dt>شهریه</dt><dd>' + money(e.fee) + (e.discount ? ' − تخفیف ' + money(e.discount) : '') + ' تومان</dd><dt>پرداختی</dt><dd>' + money(e.paid) + ' تومان</dd><dt>مانده</dt><dd>' + m(e.balance, true) + '</dd></dl>' +
            '<div class="actions" style="margin-top:10px">' + (e.balance > 0 ? '<a class="btn warm sm" href="#/pay/' + e.id + '?s=' + s.id + '">' + ic('wallet') + ' ثبت پرداخت</a>' : '') +
            '<a class="btn sec sm" href="#/enrollment/' + e.id + '?s=' + s.id + '&fee=' + e.fee + '&discount=' + e.discount + '&status=' + e.status + '">ویرایش ثبت‌نام</a></div>';
        } else if (inf) x += '<div class="actions"><a class="btn sec sm" href="#/enrollment/' + e.id + '?s=' + s.id + '&status=' + e.status + '">ویرایش ثبت‌نام</a></div>';
        return card(x);
      }).join('') : card(empty('در کلاسی ثبت‌نام نشده است.'));
      if (d.open_classes && s.status === 'active') {
        h += card('<h3 style="margin-bottom:8px">ثبت‌نام در کلاس</h3>' + (d.open_classes.length ? '<form data-form="enroll"><input type="hidden" name="student_id" value="' + s.id + '">' +
          field('کلاس', sel('class_id', d.open_classes.map(function (k) { return [k.id, k.title + (k.fee !== undefined ? ' — ' + money(k.fee) + ' تومان' : '')]; }))) +
          (isAdmin() ? '<div class="row c2">' + field('شهریه (خالی = شهریه کلاس)', moneyInp('fee')) + field('تخفیف', moneyInp('discount')) + '</div>' : '') +
          '<button class="btn">ثبت‌نام</button></form>' : '<p class="muted">کلاس باز دیگری نیست.</p>'));
      }
      h += '<h2 style="margin:16px 0 10px">📒 پرونده‌ی آموزشی</h2>' + recordHtml(d.record, true);
      return h;
    }
  };
  ACT.account = function (el) {
    confirmBox('حساب ورود ساخته / رمز جدید صادر شود؟', function () {
      post('/students/' + el.getAttribute('data-id') + '/account').then(function (j) { credsBox(j, 'اطلاعات ورود هنرجو'); route(); }).catch(function (e) { toast(e.message, 'err'); });
    });
  };
  ACT.sstatus = function (el) {
    confirmBox('وضعیت هنرجو تغییر کند؟', function () { post('/students/' + el.getAttribute('data-id') + '/status').then(function () { toast('انجام شد.'); route(); }).catch(function (e) { toast(e.message, 'err'); }); });
  };
  ACT.smsone = function (el) { go('#/messages?phone=' + encodeURIComponent(el.getAttribute('data-phone')) + '&name=' + encodeURIComponent(el.getAttribute('data-name'))); };
  FORM.enroll = function (o) { return post('/enroll', o).then(function (j) { toast(j.message); route(); }); };

  V.studentForm = {
    title: function (d, p) { return p.id ? 'ویرایش هنرجو' : 'ثبت هنرجو'; },
    data: function (p) { return p.id ? ['/students/' + p.id] : []; },
    render: function (d, p) {
      var i = (d[0] && d[0].info) || {};
      return card('<form data-form="student" data-id="' + (p.id || '') + '">' +
        '<div class="row c2">' + field('نام *', inp('first_name', i.first_name, 'required maxlength="60"')) + field('نام خانوادگی *', inp('last_name', i.last_name, 'required maxlength="60"')) + '</div>' +
        '<div class="row c2">' + field('موبایل *', inp('phone', i.phone, 'required inputmode="tel" dir="ltr" placeholder="09xxxxxxxxx"')) + field('تاریخ تولد', inp('birth_date', i.birth_date, 'dir="ltr" inputmode="numeric" placeholder="1390/05/20"')) + '</div>' +
        '<div class="row c2">' + field('نام ولی', inp('guardian_name', i.guardian_name)) + field('موبایل ولی', inp('guardian_phone', i.guardian_phone, 'inputmode="tel" dir="ltr"')) + '</div>' +
        field('کد ملی', inp('national_code', i.national_code, 'inputmode="numeric" dir="ltr" maxlength="10"')) + field('آدرس', inp('address', i.address)) +
        field('یادداشت', '<textarea name="notes">' + esc(i.notes || '') + '</textarea>') +
        (p.id ? '' : '<label class="check"><input type="checkbox" name="create_account" value="1" checked> ساخت حساب ورود (نام کاربری = موبایل)</label>') +
        '<button class="btn block" style="margin-top:8px">' + (p.id ? 'ذخیره' : 'ثبت هنرجو') + '</button></form>');
    }
  };
  FORM.student = function (o, f) {
    var id = f.getAttribute('data-id');
    return post(id ? '/students/' + id : '/students', o).then(function (j) {
      toast('ذخیره شد.');
      if (j.account) credsBox(j.account ? { username: j.account.username, password: j.account.password, phone: o.phone } : j, 'اطلاعات ورود هنرجو');
      go('#/student/' + (id || j.id));
    });
  };

  V.enrollment = {
    title: 'ویرایش ثبت‌نام',
    render: function (d, p, q) {
      return card('<form data-form="enrollment" data-id="' + p.id + '" data-s="' + esc(q.s) + '">' +
        (isAdmin() ? '<div class="row c2">' + field('شهریه', moneyInp('fee', q.fee)) + field('تخفیف', moneyInp('discount', q.discount)) + '</div>' : '') +
        field('وضعیت', sel('status', [['active', 'فعال'], ['withdrawn', 'انصراف'], ['completed', 'پایان دوره']], q.status)) +
        field('یادداشت', inp('note', '')) + '<button class="btn block">ذخیره</button></form>');
    }
  };
  FORM.enrollment = function (o, f) { return post('/enrollments/' + f.getAttribute('data-id'), o).then(function () { toast('ذخیره شد.'); history.back(); }); };

  // ---------- نوشته روزانه ----------
  V.note = {
    title: 'نوشته برای هنرجو',
    data: function (p) { return ['/students/' + p.id]; },
    render: function (d) {
      d = d[0];
      var classes = d.note_classes || d.enrollments.filter(function (e) { return e.status === 'active'; }).map(function (e) { return { id: e.class.id, title: e.class.title }; });
      return '<div class="page-head"><div><h1>' + esc(d.student.name) + '</h1><div class="sub">نوشته در پرونده‌ی آموزشی — هنرجو آن را در صفحه‌ی خانه می‌بیند</div></div></div>' +
        card('<form data-form="note" data-s="' + d.student.id + '">' + field('تاریخ', inp('date', (S.me && S.me.today_j) || '', 'dir="ltr" inputmode="numeric"')) +
          (classes.length ? field('کلاس', sel('class_id', [['', '—']].concat(classes.map(function (k) { return [k.id, k.title]; })), classes.length === 1 ? classes[0].id : '')) : '') +
          field('متن', '<textarea name="text" required maxlength="3000" style="min-height:130px" placeholder="مثلاً: امروز ترکیب‌بندی را خیلی خوب کار کرد؛ برای جلسه‌ی بعد مداد ۶B بیاورد."></textarea>') +
          '<button class="btn block">ثبت در پرونده</button></form>');
    }
  };
  FORM.note = function (o, f) {
    o.student_id = f.getAttribute('data-s');
    return post('/notes', o).then(function (j) { toast(j.message); history.back(); });
  };

  // ---------- کلاس‌ها ----------
  V.classes = {
    title: function () { return role() === 'student' ? 'کلاس‌های من' : 'کلاس‌ها'; },
    data: function (p, q) { return ['/classes?status=' + (q.status || 'current')]; },
    render: function (d, p, q) {
      var st = q.status || 'current';
      return (role() === 'admin' || role() === 'secretary' ? '<div class="tabs">' + [['current', 'جاری'], ['finished', 'پایان‌یافته'], ['canceled', 'لغوشده'], ['all', 'همه']].map(function (t) {
        return '<a href="#/classes?status=' + t[0] + '" class="' + (st === t[0] ? 'on' : '') + '">' + t[1] + '</a>';
      }).join('') + '</div>' : '') +
        (d[0].items.length ? d[0].items.map(classCard).join('') : card(empty('کلاسی نیست.'))) +
        (role() === 'admin' || role() === 'secretary' ? '<div class="actions"><a class="btn sec" href="#/courses">' + ic('book') + ' درس‌ها</a></div><a class="fab" href="#/classes/new" aria-label="کلاس جدید">' + ic('plus') + '</a>' : '');
    }
  };

  V.klass = {
    title: function (d) { return d[0].class.title; },
    data: function (p) { return ['/classes/' + p.id]; },
    render: function (d) {
      d = d[0];
      var k = d.class, h = '';
      h += '<div class="page-head"><div><h1>' + esc(k.title) + demo(k) + '</h1><div class="sub">' + esc(k.schedule) + (k.room ? ' · ' + esc(k.room) : '') + '</div></div>' +
        (d.can_manage ? '<a class="btn sec sm" href="#/classes/' + k.id + '/edit">ویرایش</a>' : '') + '</div>';
      if (role() === 'student') {
        h += card('<dl class="kv"><dt>استاد</dt><dd>' + esc(k.teacher || '—') + '</dd><dt>شروع</dt><dd>' + fa(k.start_j || '—') + '</dd><dt>پایان</dt><dd>' + fa(k.end_j || '—') + '</dd></dl>');
        if (d.evaluations.length) h += card(head('ارزشیابی استاد') + '<ul class="list">' + d.evaluations.map(function (e) {
          return li({ av: '★', t: esc(e.title || 'ارزشیابی') + (e.score != null ? ' ' + pill(fa(e.score) + ' از ۲۰') : ''), s: esc(e.comment) + ' · ' + fa(e.date_j) });
        }).join('') + '</ul>');
        h += card(head('حضور و غیاب') + '<ul class="list">' + (d.sessions.length ? d.sessions.map(function (x) {
          return li({ av: ic('cal'), t: esc(x.date), s: esc(x.topic || ''), end: attPill(x.status, x.label) });
        }).join('') : '<li>' + empty('هنوز جلسه‌ای ثبت نشده است.') + '</li>') + '</ul>');
        return h;
      }
      h += '<div class="stats"><div class="stat"><div class="v">' + fa(k.active_count) + ' از ' + fa(k.capacity) + '</div><div class="l">ظرفیت (نفر)</div></div><div class="stat y"><div class="v">' + fa(k.held) + ' از ' + fa(k.sessions_count) + '</div><div class="l">جلسه برگزار شده</div></div></div>';
      h += '<div class="actions" style="margin-bottom:12px"><a class="btn" href="#/attendance/' + k.id + '">' + ic('check') + ' حضور و غیاب</a><a class="btn sec" href="#/matrix/' + k.id + '">' + ic('list') + ' کارنامه حضور</a>' +
        '<button class="btn sec" data-act="smsclass" data-id="' + k.id + '">' + ic('sms') + ' پیام به کلاس</button></div>';
      h += card(head('هنرجویان (' + fa(d.roster.filter(function (e) { return e.status === 'active'; }).length) + ')') + '<ul class="list">' + (d.roster.length ? d.roster.map(function (e) {
        return li({ av: esc(e.student.first_name.charAt(0)), t: esc(e.student.name) + demo(e.student) + (e.status !== 'active' ? ' ' + pill(e.status_label, 'r') : ''), s: attBadges(e.att), href: '#/student/' + e.student.id,
          end: (d.can_note && e.status === 'active' ? '<a class="btn sec sm" href="#/note/' + e.student.id + '" aria-label="نوشته">✍</a>' : '') + (e.balance !== undefined && e.balance > 0 ? ' <span class="money neg" style="font-size:.8rem">' + money(e.balance) + '</span>' : '') });
      }).join('') : '<li>' + empty('هنوز هنرجویی ثبت‌نام نکرده است.') + '</li>') + '</ul>' +
        (d.can_note && d.roster.length ? '<a class="btn sec block" style="margin-top:8px" href="#/classnote/' + k.id + '">✍ نوشته برای همه‌ی کلاس</a>' : ''));
      if (d.candidates) h += card('<details><summary>افزودن هنرجو به این کلاس</summary><form data-form="enroll" style="margin-top:10px"><input type="hidden" name="class_id" value="' + k.id + '">' +
        (d.candidates.length ? field('هنرجو', sel('student_id', d.candidates.map(function (s) { return [s.id, s.name + ' — ' + fa(s.phone)]; }))) +
          (isAdmin() ? '<div class="row c2">' + field('شهریه (خالی = شهریه کلاس)', moneyInp('fee')) + field('تخفیف', moneyInp('discount')) + '</div>' : '') + '<button class="btn">ثبت‌نام</button>' : '<p class="muted">هنرجوی دیگری نیست.</p>') + '</form></details>');
      if (role() === 'teacher' || isAdmin()) {
        var act = d.roster.filter(function (e) { return e.status === 'active'; });
        if (act.length) h += card('<details><summary>ثبت ارزشیابی</summary><form data-form="evaluation" data-k="' + k.id + '" style="margin-top:10px">' +
          '<div class="row c2">' + field('هنرجو', sel('student_id', act.map(function (e) { return [e.student.id, e.student.name]; }))) + field('نمره (از ۲۰، اختیاری)', inp('score', '', 'inputmode="numeric" dir="ltr"')) + '</div>' +
          field('عنوان', inp('title', '', 'maxlength="120"')) + field('توضیح', '<textarea name="comment" maxlength="2000"></textarea>') + '<button class="btn">ثبت</button></form></details>');
      }
      if (d.sessions.length) h += card(head('جلسات اخیر') + '<ul class="list">' + d.sessions.map(function (x) {
        return li({ av: ic('cal'), t: esc(x.date_long), s: esc(x.topic || '—'), href: '#/attendance/' + k.id + '?date=' + encodeURIComponent(x.date), end: x.canceled ? pill('لغو', 'r') : '' });
      }).join('') + '</ul>');
      return h;
    }
  };
  FORM.evaluation = function (o, f) { return post('/classes/' + f.getAttribute('data-k') + '/evaluations', o).then(function (j) { toast(j.message); route(); }); };
  ACT.smsclass = function (el) { go('#/messages?target=class&class_id=' + el.getAttribute('data-id')); };

  V.classnote = {
    title: 'نوشته برای کلاس',
    data: function (p) { return ['/classes/' + p.id]; },
    render: function (d) {
      d = d[0];
      var act = d.roster.filter(function (e) { return e.status === 'active'; });
      return '<div class="page-head"><div><h1>' + esc(d.class.title) + '</h1><div class="sub">این نوشته در پرونده‌ی هر هنرجوی انتخاب‌شده ثبت می‌شود</div></div></div>' +
        card('<form data-form="classnote" data-k="' + d.class.id + '">' + field('تاریخ', inp('date', (S.me && S.me.today_j) || '', 'dir="ltr" inputmode="numeric"')) +
          '<div class="field"><label>هنرجویان</label>' + act.map(function (e) {
            return '<label class="check"><input type="checkbox" name="student_ids" value="' + e.student.id + '" checked data-list> ' + esc(e.student.name) + '</label>';
          }).join('') + '</div>' + field('متن', '<textarea name="text" required maxlength="3000" style="min-height:120px"></textarea>') + '<button class="btn block">ثبت در پرونده‌ها</button></form>');
    }
  };
  FORM.classnote = function (o, f) {
    o.class_id = f.getAttribute('data-k');
    if (!Array.isArray(o.student_ids)) o.student_ids = o.student_ids ? [o.student_ids] : [];
    if (!o.student_ids.length) throw new Error('دست‌کم یک هنرجو را انتخاب کنید.');
    return post('/notes', o).then(function (j) { toast(j.message); history.back(); });
  };

  V.classForm = {
    title: function (d, p) { return p.id ? 'ویرایش کلاس' : 'کلاس جدید'; },
    data: function (p) { return p.id ? ['/classes/form', '/classes/' + p.id] : ['/classes/form']; },
    render: function (d, p) {
      var F = d[0], k = d[1] ? d[1].class : {};
      if (!F.courses.length) return card('<p>ابتدا باید دست‌کم یک درس تعریف کنید.</p><a class="btn" href="#/courses/new">تعریف درس</a>');
      var days = (k.weekdays || '').split(',');
      var wd = ['شنبه', 'یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه', 'پنجشنبه', 'جمعه'];
      return card('<form data-form="klass" data-id="' + (p.id || '') + '">' +
        '<div class="row c2">' + field('درس *', sel('course_id', F.courses.map(function (c) { return [c.id, c.title]; }), k.course_id)) +
        field('استاد', sel('teacher_id', [['', '— بعداً —']].concat(F.teachers.map(function (t) { return [t.id, t.name]; })), k.teacher_id)) + '</div>' +
        field('عنوان کلاس (خالی = عنوان درس)', inp('title', k.title, 'maxlength="160"')) +
        '<div class="field"><label>روزهای کلاس</label><div class="days">' + wd.map(function (w, i) {
          return '<label><input type="checkbox" name="weekdays" data-list value="' + i + '"' + (days.indexOf(String(i)) >= 0 ? ' checked' : '') + '><span>' + w + '</span></label>';
        }).join('') + '</div></div>' +
        '<div class="row c2">' + field('ساعت شروع', inp('start_time', k.start_time, 'type="time" dir="ltr"')) + field('ساعت پایان', inp('end_time', k.end_time, 'type="time" dir="ltr"')) + '</div>' +
        '<div class="row c2">' + field('تاریخ شروع', inp('start_date', k.start_date, 'dir="ltr" inputmode="numeric" placeholder="1405/09/15"')) + field('تاریخ پایان', inp('end_date', k.end_date, 'dir="ltr" inputmode="numeric"')) + '</div>' +
        '<div class="row c3">' + (isAdmin() ? field('شهریه (خالی = شهریه درس)', moneyInp('fee', k.fee)) : '') + field('ظرفیت', inp('capacity', k.capacity || 10, 'inputmode="numeric" dir="ltr"')) +
        field('تعداد جلسات', inp('sessions_count', k.sessions_count || '', 'inputmode="numeric" dir="ltr"')) + '</div>' +
        '<div class="row c2">' + field('محل', inp('room', k.room)) + field('وضعیت', sel('status', Object.keys(F.statuses).map(function (x) { return [x, F.statuses[x]]; }), k.status || 'open')) + '</div>' +
        '<button class="btn block">ذخیره</button></form>');
    }
  };
  FORM.klass = function (o, f) {
    var id = f.getAttribute('data-id');
    if (!Array.isArray(o.weekdays)) o.weekdays = o.weekdays ? [o.weekdays] : [];
    return post(id ? '/classes/' + id : '/classes', o).then(function (j) { toast('ذخیره شد.'); go('#/class/' + (id || j.id)); });
  };

  V.courses = {
    title: 'درس‌ها',
    data: function () { return ['/courses']; },
    render: function (d) {
      return card('<ul class="list">' + (d[0].items.length ? d[0].items.map(function (c) {
        return li({ av: ic('book'), t: esc(c.title) + demo(c) + (c.is_active ? '' : ' ' + pill('غیرفعال', 'g')), s: esc(c.category || '—') + ' · ' + fa(c.default_sessions) + ' جلسه', href: '#/courses/' + c.id,
          end: c.default_fee !== undefined ? m(c.default_fee) : '' });
      }).join('') : '<li>' + empty('هنوز درسی تعریف نشده است.') + '</li>') + '</ul>') + '<a class="fab" href="#/courses/new">' + ic('plus') + '</a>';
    }
  };
  V.courseForm = {
    title: 'درس',
    data: function () { return ['/courses']; },
    render: function (d, p) {
      var c = d[0].items.filter(function (x) { return String(x.id) === String(p.id); })[0] || {};
      return card('<form data-form="course" data-id="' + (p.id && p.id !== 'new' ? p.id : '') + '">' + field('عنوان درس *', inp('title', c.title, 'required maxlength="120"')) +
        '<div class="row c2">' + field('دسته', inp('category', c.category)) + field('سطح', inp('level', c.level)) + '</div>' +
        '<div class="row c2">' + (isAdmin() ? field('شهریه پیش‌فرض', moneyInp('default_fee', c.default_fee)) : '') + field('تعداد جلسات', inp('default_sessions', c.default_sessions || 8, 'inputmode="numeric" dir="ltr"')) + '</div>' +
        field('توضیحات', '<textarea name="description">' + esc(c.description || '') + '</textarea>') + field('وضعیت', sel('is_active', [['1', 'فعال'], ['0', 'غیرفعال']], c.is_active === false ? '0' : '1')) +
        '<button class="btn block">ذخیره</button></form>');
    }
  };
  FORM.course = function (o, f) { var id = f.getAttribute('data-id'); return post(id ? '/courses/' + id : '/courses', o).then(function () { toast('ذخیره شد.'); go('#/courses'); }); };

  // ---------- حضور و غیاب ----------
  V.attendance = {
    title: function () { return role() === 'student' ? 'حضور و غیاب من' : 'حضور و غیاب'; },
    data: function () { return ['/attendance']; },
    render: function (d) {
      d = d[0];
      if (role() === 'student') {
        return (d.classes.length ? d.classes.map(function (x) {
          return card('<div class="card-head" style="margin-bottom:6px"><h3>' + esc(x.title) + '</h3>' + ratePill(x.rate) + '</div>' + attBadges(x.counts) + (x.rate != null ? '<div class="progress" style="margin-top:8px"><i style="width:' + x.rate + '%"></i></div>' : ''));
        }).join('') : card(empty('هنوز در کلاسی ثبت‌نام نشده‌اید.'))) +
          (d.recent.length ? card(head('جلسات اخیر') + '<ul class="list">' + d.recent.map(function (r) { return li({ av: ic('cal'), t: esc(r.date), s: esc(r.class) + (r.topic ? ' · ' + esc(r.topic) : '') + (r.note ? ' · ' + esc(r.note) : ''), end: attPill(r.status, r.label) }); }).join('') + '</ul>') : '');
      }
      return card(head('کلاس‌های امروز') + '<ul class="list">' + (d.today.length ? d.today.map(function (k) {
        return li({ av: ic('clock'), t: esc(k.title), s: esc(k.schedule), end: '<a class="btn sm" href="#/attendance/' + k.id + '">' + ic('check') + ' ثبت</a>' });
      }).join('') : '<li>' + empty('امروز کلاسی نیست.') + '</li>') + '</ul>') +
        '<h2 style="margin:14px 0 10px">کلاس‌های جاری</h2>' + (d.classes.length ? d.classes.map(function (k) {
          return card('<div class="card-head" style="margin-bottom:4px"><h3>' + esc(k.title) + demo(k) + '</h3>' + ratePill(k.rate) + '</div><small class="muted">' + esc(k.schedule) + ' · ' + fa(k.active_count) + ' هنرجو · ' + fa(k.held) + ' جلسه</small>' +
            (k.rate != null ? '<div class="progress" style="margin:8px 0"><i style="width:' + k.rate + '%"></i></div>' : '') +
            '<div class="actions" style="margin-top:8px"><a class="btn sm" href="#/attendance/' + k.id + '">' + ic('check') + ' ثبت حضور</a><a class="btn sec sm" href="#/matrix/' + k.id + '">' + ic('list') + ' کارنامه</a></div>');
        }).join('') : card(empty('کلاس جاری نیست.')));
    }
  };
  V.sheet = {
    title: 'ثبت حضور و غیاب',
    data: function (p, q) { return ['/attendance/' + p.id + (q.date ? '?date=' + encodeURIComponent(q.date) : '')]; },
    render: function (d, p) {
      d = d[0];
      var labels = { present: 'حاضر', late: 'تأخیر', absent: 'غایب', excused: 'موجه' };
      return '<div class="page-head"><div><h1>' + esc(d.class.title) + '</h1><div class="sub">' + esc(d.date_long) + '</div></div></div>' +
        '<form class="search" data-form="sheetdate" data-k="' + p.id + '"><input name="date" value="' + esc(d.date) + '" dir="ltr" inputmode="numeric"><button class="btn sec">' + ic('cal') + ' روز دیگر</button></form>' +
        (!d.is_class_day ? '<div class="alert warning">این روز در برنامه‌ی هفتگی کلاس نیست (جلسه‌ی جبرانی؟).</div>' : '') +
        (d.saved ? '<div class="alert success">قبلاً ثبت شده؛ می‌توانید ویرایش کنید.</div>' : '') +
        '<form class="card" data-form="sheet" data-k="' + p.id + '"><input type="hidden" name="date" value="' + esc(d.date) + '">' +
        field('موضوع جلسه', inp('topic', d.topic, 'maxlength="200" placeholder="مثلاً: سایه‌روشن با زغال"')) +
        '<label class="check"><input type="checkbox" name="canceled" value="1"' + (d.canceled ? ' checked' : '') + '> این جلسه برگزار نشد</label>' +
        (d.roster.length ? '<div class="actions" style="margin:10px 0"><button type="button" class="btn sec sm" data-act="attall" data-v="present">همه حاضر</button><button type="button" class="btn sec sm" data-act="attall" data-v="absent">همه غایب</button></div>' +
          d.roster.map(function (r) {
            return '<div class="att-row"><b>' + esc(r.name) + '</b>' + demo(r) + '<div class="att" style="margin-top:6px">' + Object.keys(labels).map(function (k) {
              return '<label><input type="radio" name="st_' + r.student_id + '" value="' + k + '"' + (r.status === k ? ' checked' : '') + '><span class="' + k + '">' + labels[k] + '</span></label>';
            }).join('') + '</div><input name="note_' + r.student_id + '" value="' + esc(r.note) + '" placeholder="یادداشت (اختیاری)" style="margin-top:6px;min-height:38px;padding:6px 10px"></div>';
          }).join('') : empty('هنرجوی فعالی در این کلاس نیست.')) +
        '<button class="btn block" style="margin-top:14px">' + ic('check') + ' ذخیره</button></form>';
    }
  };
  ACT.attall = function (el) { document.querySelectorAll('input[type=radio][value=' + el.getAttribute('data-v') + ']').forEach(function (r) { r.checked = true; }); };
  FORM.sheetdate = function (o, f) { go('#/attendance/' + f.getAttribute('data-k') + '?date=' + encodeURIComponent(o.date)); };
  FORM.sheet = function (o, f) {
    var marks = {};
    Object.keys(o).forEach(function (k) {
      if (k.indexOf('st_') === 0) { var sid = k.slice(3); marks[sid] = marks[sid] || {}; marks[sid].status = o[k]; }
      if (k.indexOf('note_') === 0) { var s2 = k.slice(5); marks[s2] = marks[s2] || {}; marks[s2].note = o[k]; }
    });
    return post('/attendance/' + f.getAttribute('data-k'), { date: o.date, topic: o.topic, canceled: !!o.canceled, marks: marks }).then(function (j) { toast(j.message); history.back(); });
  };
  V.matrix = {
    title: 'کارنامه حضور',
    data: function (p) { return ['/attendance/' + p.id + '/matrix']; },
    render: function (d) {
      d = d[0];
      var sym = { present: '✓', late: '⏱', absent: '✗', excused: 'م', canceled: '—', '': '·' };
      if (!d.sessions.length || !d.rows.length) return card(empty('هنوز جلسه‌ای ثبت نشده است.'));
      return '<h2 style="margin-bottom:8px">' + esc(d.class.title) + '</h2><div class="cal-legend" style="margin-bottom:10px"><span><b class="am present">✓</b> حاضر</span><span><b class="am late">⏱</b> تأخیر</span><span><b class="am absent">✗</b> غایب</span><span><b class="am excused">م</b> موجه</span></div>' +
        card('<div class="table-wrap"><table class="att-matrix"><tr><th style="position:sticky;right:0;background:var(--paper)">هنرجو</th>' + d.sessions.map(function (s) { return '<th>' + s.day + '<br><small>' + esc(s.month) + '</small></th>'; }).join('') + '<th>٪</th></tr>' +
          d.rows.map(function (r) {
            return '<tr><td style="position:sticky;right:0;background:var(--paper);white-space:nowrap">' + esc(r.name) + '</td>' + r.marks.map(function (x) { return '<td><b class="am ' + (x === 'canceled' || !x ? 'off' : x) + '">' + sym[x] + '</b></td>'; }).join('') +
              '<td>' + (r.rate != null ? fa(r.rate) : '') + '</td></tr>';
          }).join('') + '</table></div>');
    }
  };

  // ---------- تقویم ----------
  V.calendar = {
    title: 'تقویم',
    data: function (p, q) { return ['/calendar?y=' + (q.y || '') + '&m=' + (q.m || '') + '&d=' + (q.d || '')]; },
    render: function (d) {
      d = d[0];
      var link = function (y, mm, dd) { return '#/calendar?y=' + y + '&m=' + mm + (dd ? '&d=' + dd : ''); };
      var h = '<div class="card cal"><div class="cal-head"><a class="iconbtn" href="' + link(d.prev[0], d.prev[1]) + '">' + ic('back') + '</a><b>' + esc(d.title) + '</b>' +
        '<a class="iconbtn" href="' + link(d.next[0], d.next[1]) + '" style="transform:scaleX(-1)">' + ic('back') + '</a></div><div class="cal-grid">' +
        ['ش', 'ی', 'د', 'س', 'چ', 'پ', 'ج'].map(function (w, i) { return '<div class="cal-wd ' + (i === 6 ? 'fri' : '') + '">' + w + '</div>'; }).join('') +
        d.cells.map(function (c) {
          if (!c) return '<div></div>';
          return '<a class="cal-day ' + (c.today ? 'today ' : '') + (c.d === d.d_sel ? 'sel ' : '') + (c.fri || c.holiday ? 'off' : '') + '" href="' + link(d.y, d.m, c.d) + '"><span>' + fa(c.d) + '</span><i class="dots">' +
            (c.cls ? '<em class="dc"></em>' : '') + (c.rem ? '<em class="dr"></em>' : '') + '</i></a>';
        }).join('') + '</div><div class="cal-legend"><span><em class="dc"></em> کلاس</span><span><em class="dr"></em> یادآوری</span>' + (d.is_current ? '' : '<a href="#/calendar">امروز</a>') + '</div></div>';
      var items = d.sel_classes.map(function (k) {
        return li({ av: ic('palette'), t: esc(k.title), s: esc(k.schedule) + (k.room ? ' · ' + esc(k.room) : ''), end: role() !== 'student' ? '<a class="btn sec sm" href="#/attendance/' + k.id + '?date=' + encodeURIComponent(d.sel_date) + '">حضور</a>' : '' });
      }).concat(d.sel_rems.map(function (r) {
        return li({ av: ic('bell'), ac: 'o', t: esc(r.title), s: (r.time ? fa(r.time) + ' · ' : '') + esc(r.scope_label) + (!r.mine ? ' · از ' + esc(r.owner) : '') + (r.note ? '<br>' + esc(r.note) : ''),
          end: r.can_delete ? '<button class="btn danger sm" data-act="delrem" data-id="' + r.id + '">✕</button>' : '' });
      }));
      h += card(head(esc(d.sel_long), d.sel_holiday ? pill(d.sel_holiday, 'r') : '') + '<ul class="list">' + (items.length ? items.join('') : '<li>' + empty('برنامه‌ای برای این روز نیست.') + '</li>') + '</ul>' +
        '<details style="margin-top:10px"' + (items.length ? '' : ' open') + '><summary>افزودن یادآوری</summary><form data-form="reminder" style="margin-top:10px">' +
        field('عنوان', inp('title', '', 'required maxlength="160" placeholder="مثلاً: خرید بوم و رنگ"')) +
        '<div class="row c2">' + field('تاریخ', inp('date', d.sel_date, 'dir="ltr" inputmode="numeric"')) + field('ساعت', inp('time', '', 'type="time" dir="ltr"')) + '</div>' +
        field('توضیح', '<textarea name="note" style="min-height:60px"></textarea>') +
        (Object.keys(d.scopes).length > 1 ? '<div class="row c2">' + field('چه کسانی ببینند؟', sel('scope', Object.keys(d.scopes).map(function (k) { return [k, d.scopes[k]]; }))) +
          field('کلاس (برای «یک کلاس»)', sel('class_id', [['', '—']].concat(d.share_classes.map(function (k) { return [k.id, k.title]; })))) + '</div>' : '') +
        '<button class="btn warm">' + ic('plus') + ' ثبت یادآوری</button></form></details>');
      if (d.upcoming.length) h += card(head('دو هفته‌ی آینده') + '<ul class="list">' + d.upcoming.map(function (r) { return li({ av: ic('bell'), ac: 'o', t: esc(r.title), s: esc(r.date_long) + (r.time ? ' · ' + fa(r.time) : '') }); }).join('') + '</ul>');
      return h;
    }
  };
  FORM.reminder = function (o) { return post('/reminders', o).then(function (j) { toast('یادآوری ثبت شد.'); go('#/calendar?y=' + j.y + '&m=' + j.m + '&d=' + j.d); }); };
  ACT.delrem = function (el) { confirmBox('یادآوری حذف شود؟', function () { del('/reminders/' + el.getAttribute('data-id')).then(function () { toast('حذف شد.'); route(); }); }); };

  // ---------- اطلاعیه‌ها ----------
  V.announcements = {
    title: 'اطلاعیه‌ها',
    data: function () { return ['/announcements']; },
    render: function (d) {
      d = d[0];
      var h = '';
      if (d.can_post) h += card('<details><summary>اطلاعیه‌ی جدید</summary><form data-form="ann" style="margin-top:10px">' + field('عنوان', inp('title', '', 'required maxlength="160"')) +
        field('متن', '<textarea name="body"></textarea>') + '<div class="row c2">' + (role() !== 'teacher' ? field('مخاطب', sel('audience', Object.keys(d.audiences).map(function (k) { return [k, d.audiences[k]]; }))) : '<input type="hidden" name="audience" value="class">') +
        field('کلاس', sel('class_id', [['', '—']].concat(d.classes.map(function (k) { return [k.id, k.title]; })))) + '</div><button class="btn">انتشار</button></form></details>');
      h += d.items.length ? d.items.map(function (a) {
        return card('<div class="card-head" style="margin-bottom:4px"><h3>' + esc(a.title) + demo(a) + '</h3>' + pill(a.audience) + '</div>' + (a.body ? '<p style="white-space:pre-line">' + esc(a.body) + '</p>' : '') +
          '<div style="display:flex;justify-content:space-between;align-items:center"><small class="muted">' + esc(a.date) + (a.author ? ' · ' + esc(a.author) : '') + '</small>' +
          (a.can_delete ? '<button class="btn danger sm" data-act="delann" data-id="' + a.id + '">حذف</button>' : '') + '</div>');
      }).join('') : card(empty('اطلاعیه‌ای نیست.'));
      return h;
    }
  };
  FORM.ann = function (o) { return post('/announcements', o).then(function () { toast('منتشر شد.'); route(); }); };
  ACT.delann = function (el) { confirmBox('اطلاعیه حذف شود؟', function () { del('/announcements/' + el.getAttribute('data-id')).then(function () { route(); }); }); };

  // ---------- مالی (مدیر) ----------
  V.finance = {
    title: 'وضعیت مالی',
    data: function (p, q) { return ['/finance?status=' + (q.status || '') + '&q=' + encodeURIComponent(q.q || '')]; },
    render: function (d, p, q) {
      d = d[0];
      var t = d.totals, st = q.status || '';
      return '<div class="stats"><div class="stat o"><div class="v">' + money(d.month) + '</div><div class="l">دریافتی این ماه</div></div><div class="stat r"><div class="v">' + money(t.debt) + '</div><div class="l">بدهی‌ها (' + fa(t.debtor) + ' نفر)</div></div>' +
        '<div class="stat"><div class="v">' + money(t.paid) + '</div><div class="l">کل دریافتی</div></div><div class="stat y"><div class="v">' + money(t.credit) + '</div><div class="l">بستانکاری</div></div></div>' +
        '<div class="actions" style="margin-bottom:12px"><a class="btn ' + (d.pending_claims ? 'warm' : 'sec') + '" href="#/claims">کارت‌به‌کارت‌ها' + (d.pending_claims ? ' (' + fa(d.pending_claims) + ')' : '') + '</a><a class="btn sec" href="#/card">💳 کارت آموزشگاه</a><a class="btn sec" href="#/reports">' + ic('chart') + ' گزارش</a></div>' +
        '<form class="search" data-form="fsearch" data-st="' + st + '"><input name="q" value="' + esc(q.q || '') + '" placeholder="جستجوی نام یا موبایل"><button class="btn sec">' + ic('search') + '</button></form>' +
        '<div class="tabs">' + [['', 'همه'], ['debtor', 'بدهکار (' + fa(t.debtor) + ')'], ['settled', 'تسویه (' + fa(t.settled) + ')'], ['creditor', 'بستانکار (' + fa(t.creditor) + ')']].map(function (x) {
          return '<a href="#/finance?status=' + x[0] + '" class="' + (st === x[0] ? 'on' : '') + '">' + x[1] + '</a>';
        }).join('') + '</div>' +
        card('<ul class="list">' + (d.rows.length ? d.rows.map(function (r) {
          return li({ av: esc(r.student.first_name.charAt(0)), ac: r.status === 'debtor' ? 'o' : '', t: esc(r.student.name) + demo(r.student), s: 'شهریه ' + money(r.charged) + ' · پرداختی ' + money(r.paid) +
            (r.charged ? '<div class="progress" style="margin-top:4px;height:5px"><i style="width:' + Math.min(100, Math.round(r.paid * 100 / r.charged)) + '%"></i></div>' : ''), href: '#/ledger/' + r.student.id,
            end: '<div style="text-align:left">' + finPill(r.status, r.status_label) + (r.balance ? '<div class="money ' + (r.balance > 0 ? 'neg' : '') + '" style="font-size:.85rem">' + money(r.balance) + '</div>' : '') + '</div>' });
        }).join('') : '<li>' + empty('موردی نیست.') + '</li>') + '</ul>');
    }
  };
  FORM.fsearch = function (o, f) { go('#/finance?status=' + f.getAttribute('data-st') + '&q=' + encodeURIComponent(o.q || '')); };
  function ledgerHtml(L) {
    return '<div class="stats"><div class="stat"><div class="v">' + money(L.charged) + '</div><div class="l">جمع شهریه</div></div><div class="stat y"><div class="v">' + money(L.paid) + '</div><div class="l">جمع پرداختی</div></div>' +
      '<div class="stat ' + (L.balance > 0 ? 'r' : '') + '"><div class="v">' + money(L.balance) + '</div><div class="l">' + (L.balance > 0 ? 'مانده بدهی' : (L.balance < 0 ? 'بستانکار' : 'مانده')) + '</div></div><div class="stat p"><div class="v" style="font-size:1rem">' + finPill(L.status, L.status_label) + '</div><div class="l">وضعیت</div></div></div>' +
      card(head('تراز مالی (دفتر حساب)') + (L.rows.length ? '<ul class="list ledger-list">' + L.rows.slice().reverse().map(function (r) {
        return '<li><div class="avatar ' + (r.credit ? '' : 'o') + '">' + (r.credit ? '↓' : '↑') + '</div><div class="grow"><div class="t" style="white-space:normal">' + esc(r.desc) + '</div><div class="s">' + fa(r.date_j) +
          ' · مانده ' + money(r.balance) + (r.balance < 0 ? ' (بستانکار)' : '') + '</div></div><div class="money ' + (r.credit ? 'pos' : 'neg') + '" style="font-size:.9rem">' + (r.credit ? '+' + money(r.credit) : '−' + money(r.debit)) + '</div></li>';
      }).join('') + '</ul>' : empty('هنوز شهریه یا پرداختی ثبت نشده است.')));
  }
  V.ledger = {
    title: 'تراز مالی',
    data: function (p) { return ['/students/' + p.id]; },
    render: function (d) {
      d = d[0];
      var ens = d.enrollments.filter(function (e) { return e.status !== 'withdrawn' && e.balance > 0; });
      return '<div class="page-head"><h1><a href="#/student/' + d.student.id + '">' + esc(d.student.name) + '</a></h1></div>' + ledgerHtml(d.ledger) +
        (ens.length ? card(head('ثبت پرداخت') + '<ul class="list">' + ens.map(function (e) { return li({ av: ic('wallet'), t: esc(e.class.title), s: 'مانده ' + money(e.balance) + ' تومان', end: '<a class="btn warm sm" href="#/pay/' + e.id + '?s=' + d.student.id + '">پرداخت</a>' }); }).join('') + '</ul>') : '') +
        '<button class="btn sec" data-act="remind" data-phone="' + esc(d.student.phone) + '" data-name="' + esc(d.student.name) + '" data-bal="' + d.ledger.balance + '">' + ic('sms') + ' یادآوری بدهی با پیامک</button>';
    }
  };
  ACT.remind = function (el) {
    var b = (S.me && S.me.brand) || {};
    var text = el.getAttribute('data-name') + ' عزیز، مانده‌ی شهریه‌ی شما ' + money(el.getAttribute('data-bal')) + ' تومان است.\n' + (b.short || '');
    sendSms([{ phone: el.getAttribute('data-phone'), text: text }]).then(smsReport);
  };
  V.pay = {
    title: 'ثبت پرداخت',
    render: function (d, p, q) {
      return card('<form data-form="pay" data-e="' + p.id + '" data-s="' + esc(q.s || '') + '">' + field('مبلغ (تومان) *', moneyInp('amount', '', 'required style="font-size:1.2rem;font-weight:800"')) +
        '<div class="row c2">' + field('روش', sel('method', [['cash', 'نقدی'], ['card', 'کارت به کارت'], ['pos', 'کارتخوان'], ['transfer', 'واریز بانکی']])) + field('تاریخ', inp('date', (S.me && S.me.today_j) || '', 'dir="ltr" inputmode="numeric"')) + '</div>' +
        field('شماره پیگیری', inp('reference', '', 'dir="ltr"')) + field('یادداشت', inp('note', '')) +
        '<label class="check"><input type="checkbox" name="allow_over" value="1"> پرداخت بیش از بدهی (پیش‌پرداخت)</label><button class="btn warm block" style="margin-top:10px">ثبت پرداخت</button></form>');
    }
  };
  FORM.pay = function (o, f) { return post('/enrollments/' + f.getAttribute('data-e') + '/payments', o).then(function (j) { toast(j.message); history.back(); }); };

  V.claims = {
    title: 'پرداخت‌های کارت‌به‌کارت',
    data: function (p, q) { return ['/claims?status=' + (q.status || 'pending')]; },
    render: function (d, p, q) {
      var st = q.status || 'pending';
      return '<div class="tabs">' + [['pending', 'در انتظار'], ['approved', 'تأییدشده'], ['rejected', 'ردشده']].map(function (x) { return '<a href="#/claims?status=' + x[0] + '" class="' + (st === x[0] ? 'on' : '') + '">' + x[1] + '</a>'; }).join('') + '</div>' +
        (d[0].items.length ? d[0].items.map(function (c) {
          return card('<div class="card-head" style="margin-bottom:4px"><h3><a href="#/ledger/' + c.student_id + '">' + esc(c.student) + '</a></h3>' + m(c.amount) + '</div>' +
            '<dl class="kv"><dt>کلاس</dt><dd>' + esc(c.class_title) + '</dd><dt>تاریخ واریز</dt><dd>' + fa(c.paid_date_j) + '</dd>' + (c.tracking ? '<dt>پیگیری</dt><dd dir="ltr">' + fa(c.tracking) + '</dd>' : '') +
            (c.card_last4 ? '<dt>کارت</dt><dd dir="ltr">****' + fa(c.card_last4) + '</dd>' : '') + (c.note ? '<dt>توضیح</dt><dd>' + esc(c.note) + '</dd>' : '') + '<dt>مانده فعلی</dt><dd>' + money(c.balance) + '</dd>' +
            '<dt>وضعیت</dt><dd>' + pill(c.status_label, { pending: 'y', approved: '', rejected: 'r' }[c.status]) + (c.reject_reason ? ' ' + esc(c.reject_reason) : '') + '</dd></dl>' +
            (c.has_receipt ? '<div class="receipt-img" data-claim="' + c.id + '"><button class="btn sec sm" data-act="receipt" data-id="' + c.id + '">🧾 نمایش عکس رسید</button></div>' : '') +
            (c.status === 'pending' ? '<div class="actions" style="margin-top:10px"><button class="btn" data-act="approve" data-id="' + c.id + '">' + ic('check') + ' تأیید و ثبت</button><button class="btn danger" data-act="reject" data-id="' + c.id + '">رد</button></div>' : ''));
        }).join('') : card(empty('موردی نیست.')));
    }
  };
  ACT.receipt = function (el) {
    var id = el.getAttribute('data-id');
    fetch(API + '/api/v1/claims/' + id + '/receipt', { headers: { Authorization: 'Bearer ' + S.token } }).then(function (r) {
      if (!r.ok) throw new Error('عکس رسید باز نشد.');
      return r.blob();
    }).then(function (b) {
      el.parentNode.innerHTML = '<img src="' + URL.createObjectURL(b) + '" alt="رسید" style="max-width:100%;border-radius:10px;margin-top:8px">';
    }).catch(function (e) { toast(e.message, 'err'); });
  };
  ACT.approve = function (el) { confirmBox('این پرداخت تأیید و در حساب هنرجو ثبت شود؟', function () { post('/claims/' + el.getAttribute('data-id') + '/approve').then(function (j) { toast(j.message); route(); }).catch(function (e) { toast(e.message, 'err'); }); }); };
  ACT.reject = function (el) {
    promptBox('دلیل رد (برای هنرجو نمایش داده می‌شود):', 'واریز پیدا نشد', function (reason) {
      post('/claims/' + el.getAttribute('data-id') + '/reject', { reason: reason }).then(function () { toast('رد شد.'); route(); }).catch(function (e) { toast(e.message, 'err'); });
    });
  };
  V.card = {
    title: 'کارت بانکی آموزشگاه',
    data: function () { return ['/settings/card']; },
    render: function (d) {
      var c = d[0];
      return '<p class="muted" style="margin-bottom:10px">این کارت در صفحه‌ی «وضعیت مالی» هنرجویان نمایش داده می‌شود تا شهریه را کارت‌به‌کارت بپردازند و رسید را از داخل اپ بفرستند.</p>' +
        card('<form data-form="card">' + field('شماره کارت (۱۶ رقم)', inp('card_number', c.card_number, 'dir="ltr" inputmode="numeric" maxlength="19"')) + field('نام صاحب کارت', inp('card_holder', c.card_holder)) +
          field('بانک', inp('card_bank', c.card_bank)) + field('شماره شبا (اختیاری)', inp('card_sheba', c.card_sheba, 'dir="ltr" placeholder="IR..."')) + '<button class="btn block">ذخیره</button></form>');
    }
  };
  FORM.card = function (o) { return post('/settings/card', o).then(function () { toast('ذخیره شد.'); refreshMe(); history.back(); }); };
  V.reports = {
    title: 'گزارش مالی',
    data: function () { return ['/reports']; },
    render: function (d) {
      d = d[0];
      return '<div class="stat" style="margin-bottom:12px"><div class="v">' + money(d.all_time) + ' تومان</div><div class="l">کل دریافتی</div></div>' +
        card(head('دریافتی ماهانه') + '<div class="bars" style="height:170px">' + d.months.map(function (r) { return '<div class="b"><i style="height:' + r.pct + '%"></i><span>' + esc(r.label) + '</span></div>'; }).join('') + '</div>' +
          '<table style="margin-top:10px">' + d.months.slice().reverse().map(function (r) { return '<tr><td>' + esc(r.label) + '</td><td>' + money(r.total) + '</td></tr>'; }).join('') + '</table>') +
        card(head('روش پرداخت') + '<table>' + d.by_method.map(function (r) { return '<tr><td>' + esc(r.label) + '</td><td>' + fa(r.count) + ' مورد</td><td>' + money(r.total) + '</td></tr>'; }).join('') + '</table>');
    }
  };

  // ---------- مالی هنرجو ----------
  V.myfinance = {
    title: 'وضعیت مالی من',
    data: function () { return ['/my/finance']; },
    render: function (d) {
      d = d[0];
      var c = d.card, h = ledgerHtml(d.ledger);
      var debt = d.enrollments.filter(function (e) { return e.balance > 0; });
      if (debt.length && c && c.enabled) {
        h += card('<h2 style="margin-bottom:8px">💳 پرداخت کارت‌به‌کارت</h2><div class="bank-card"><small>' + esc(c.card_bank || 'کارت آموزشگاه') + '</small><div class="num" dir="ltr">' + fa(c.card_display) + '</div><div>' + esc(c.card_holder) + '</div></div>' +
          '<div class="actions" style="margin-top:10px"><button class="btn sec sm" data-act="copy" data-text="' + esc(c.card_number) + '">کپی شماره کارت</button>' + (c.card_sheba ? '<button class="btn sec sm" data-act="copy" data-text="' + esc(c.card_sheba) + '">کپی شبا</button>' : '') + '</div>' +
          '<p class="muted" style="font-size:.84rem;margin-top:8px">بعد از واریز، روی «اعلام پرداخت» بزنید و شماره پیگیری یا عکس رسید را بفرستید.</p>' +
          debt.map(function (e) { return '<div class="att-row" style="display:flex;justify-content:space-between;align-items:center;gap:8px"><div><b>' + esc(e.title) + '</b><br><small>مانده ' + money(e.balance) + ' تومان</small></div><a class="btn warm sm" href="#/claim/' + e.id + '?b=' + e.balance + '">اعلام پرداخت</a></div>'; }).join(''));
      } else if (debt.length) h += card('<p class="muted">برای پرداخت شهریه به دفتر آموزشگاه مراجعه کنید.</p>');
      if (d.claims.length) h += card(head('پرداخت‌های اعلام‌شده') + '<ul class="list">' + d.claims.map(function (x) {
        return li({ av: '🧾', t: money(x.amount) + ' تومان · ' + esc(x.class_title), s: fa(x.paid_date_j) + (x.reject_reason ? ' · ' + esc(x.reject_reason) : ''), end: pill(x.status_label, { pending: 'y', approved: '', rejected: 'r' }[x.status]) });
      }).join('') + '</ul>');
      return h;
    }
  };
  V.claim = {
    title: 'اعلام پرداخت',
    render: function (d, p, q) {
      return card('<form data-form="claim" data-e="' + p.id + '">' + field('مبلغ واریزی (تومان) *', moneyInp('amount', q.b || '', 'required style="font-size:1.15rem;font-weight:800"')) +
        field('تاریخ واریز', inp('date', (S.me && S.me.today_j) || '', 'dir="ltr" inputmode="numeric"')) +
        '<div class="row c2">' + field('شماره پیگیری', inp('tracking', '', 'dir="ltr" inputmode="numeric"')) + field('۴ رقم آخر کارت شما', inp('card_last4', '', 'dir="ltr" inputmode="numeric" maxlength="4"')) + '</div>' +
        field('عکس رسید (اختیاری)', '<input type="file" name="receipt" accept="image/*">') + field('توضیح', inp('note', '')) +
        '<button class="btn warm block">ارسال برای مدیر</button></form>');
    }
  };
  FORM.claim = function (o, f) {
    var fd = new FormData();
    fd.append('enrollment_id', f.getAttribute('data-e'));
    Object.keys(o).forEach(function (k) { fd.append(k, o[k]); });
    var file = f.querySelector('input[type=file]');
    if (file && file.files && file.files[0]) fd.append('receipt', file.files[0]);
    return post('/my/claims', undefined, fd).then(function (j) { toast(j.message); history.back(); });
  };

  // ---------- گزارش روزانه ----------
  V.daily = {
    title: 'گزارش روزانه',
    data: function (p, q) { return ['/daily-reports' + (q.date ? '?date=' + encodeURIComponent(q.date) : '')]; },
    render: function (d) {
      d = d[0];
      if (isAdmin()) {
        return '<div class="cal-head card" style="padding:8px 12px"><a class="iconbtn" href="#/daily?date=' + encodeURIComponent(d.prev) + '">' + ic('back') + '</a><b>' + esc(d.date_long) + '</b>' +
          (d.is_today ? '<span style="width:36px"></span>' : '<a class="iconbtn" href="#/daily?date=' + encodeURIComponent(d.next) + '" style="transform:scaleX(-1)">' + ic('back') + '</a>') + '</div>' +
          (d.items.length ? d.items.map(function (r) {
            return card('<div class="card-head" style="margin-bottom:4px"><h3>' + esc(r.author) + ' <small class="muted">' + esc(r.role_label) + '</small></h3>' + pill(r.status_label, r.status === 'seen' ? '' : 'y') + '</div>' +
              '<p style="white-space:pre-line">' + esc(r.text) + '</p><small class="muted">ارسال: ' + esc(r.sent_at) + '</small>' +
              (r.comment ? '<div class="alert success" style="margin-top:8px">پاسخ شما: ' + esc(r.comment) + '</div>' : '') +
              (r.status !== 'seen' ? '<form data-form="seen" data-id="' + r.id + '" style="margin-top:10px"><input name="comment" placeholder="پاسخ کوتاه (اختیاری)"><button class="btn sm" style="margin-top:6px">' + ic('check') + ' خواندم</button></form>' : ''));
          }).join('') : card(empty('برای این روز گزارشی نرسیده است.'))) +
          (d.missing.length ? card(head('هنوز گزارش نداده‌اند') + '<ul class="list">' + d.missing.map(function (x) {
            return li({ av: '⏳', t: esc(x.name), s: esc(x.role_label), end: x.phone ? '<button class="btn sec sm" data-act="nudge" data-phone="' + esc(x.phone) + '" data-name="' + esc(x.name) + '">' + ic('sms') + '</button>' : '' });
          }).join('') + '</ul>') : '');
      }
      var t = d.today;
      return card('<h2 style="margin-bottom:4px">گزارش امروز</h2><small class="muted">' + esc(d.today_long) + '</small>' +
        (t && t.status === 'seen' ? '<div class="alert success" style="margin-top:10px">مدیر گزارش امروز را خوانده است ✓' + (t.comment ? '<br>پاسخ مدیر: ' + esc(t.comment) : '') + '</div><p style="white-space:pre-line">' + esc(t.text) + '</p>' :
          '<form data-form="daily" style="margin-top:10px"><textarea name="text" required maxlength="6000" style="min-height:170px" placeholder="کارهای امروز، کلاس‌ها، مشکلات، پیشنهادها…">' + esc(t ? t.text : '') + '</textarea>' +
          '<button class="btn block" style="margin-top:8px">' + (t ? 'به‌روزرسانی و ارسال دوباره' : 'ارسال برای مدیر') + '</button>' + (t ? '<small class="muted">ارسال شده — تا مدیر نخوانده، قابل ویرایش است.</small>' : '') + '</form>')) +
        (d.items.filter(function (r) { return !t || r.id !== t.id; }).length ? card(head('گزارش‌های قبلی') + '<ul class="list">' + d.items.filter(function (r) { return !t || r.id !== t.id; }).map(function (r) {
          return li({ av: '📝', t: esc(r.date_long), s: esc(r.text.slice(0, 80)) + (r.comment ? '<br>پاسخ مدیر: ' + esc(r.comment) : ''), end: pill(r.status_label, r.status === 'seen' ? '' : 'y') });
        }).join('') + '</ul>') : '');
    }
  };
  FORM.daily = function (o) { return post('/daily-reports', o).then(function (j) { toast(j.message); route(); }); };
  FORM.seen = function (o, f) { return post('/daily-reports/' + f.getAttribute('data-id') + '/seen', o).then(function () { route(); }); };
  ACT.nudge = function (el) { sendSms([{ phone: el.getAttribute('data-phone'), text: el.getAttribute('data-name') + ' عزیز، لطفاً گزارش روزانه‌ی امروز را در اپ ثبت کنید.' }]).then(smsReport); };

  // ---------- ارسال پیام از گوشی ----------
  V.messages = {
    title: 'ارسال پیام',
    data: function () { return ['/messaging']; },
    render: function (d, p, q) {
      d = d[0];
      var single = q.phone;
      return '<div class="alert success">پیام‌ها با <b>سیم‌کارت همین گوشی</b> ارسال می‌شوند (هزینه طبق تعرفه‌ی اپراتور شما).</div>' +
        card('<form data-form="msg">' + (single ? '<input type="hidden" name="phone" value="' + esc(q.phone) + '"><p>گیرنده: <b>' + esc(q.name || '') + '</b> <span dir="ltr">' + fa(q.phone) + '</span></p>' :
          field('گیرندگان', sel('target', d.targets.map(function (t) { return [t.key, t.label]; }), q.target || 'class', 'data-act-change="target"')) +
          field('کلاس', sel('class_id', d.classes.map(function (k) { return [k.id, k.title]; }), q.class_id))) +
          field('متن پیام', '<textarea name="text" required maxlength="700" style="min-height:120px">\n\n' + esc(d.signature) + '</textarea>', 'در متن می‌توانید از {نام} و {مانده} استفاده کنید؛ برای هر نفر جایگزین می‌شود.') +
          '<button class="btn block">' + ic('sms') + ' ادامه</button></form>') +
        '<div id="msgprev"></div>';
    }
  };
  var PENDING = null;
  FORM.msg = function (o) {
    var getList = o.phone ? Promise.resolve({ recipients: [{ name: '', phone: o.phone }] })
      : req('POST', '/messaging/recipients', { target: o.target, class_id: o.class_id, student_ids: [] });
    return getList.then(function (j) {
      var rs = j.recipients;
      if (!rs.length) throw new Error('گیرنده‌ای با شماره موبایل پیدا نشد.');
      PENDING = rs.map(function (r) {
        return { phone: r.phone, text: o.text.replace(/\{نام\}/g, r.name || '').replace(/\{مانده\}/g, r.balance != null ? money(r.balance) + ' تومان' : '').trim() };
      });
      $('#msgprev').innerHTML = card(head(fa(rs.length) + ' گیرنده') + '<ul class="list">' + rs.slice(0, 50).map(function (r) { return li({ av: ic('user'), t: esc(r.name || '—'), s: '<span dir="ltr">' + fa(r.phone) + '</span>' }); }).join('') +
        (rs.length > 50 ? '<li>و ' + fa(rs.length - 50) + ' نفر دیگر…</li>' : '') + '</ul><div class="alert secret" style="white-space:pre-line;margin-top:8px">' + esc(PENDING[0].text) + '</div>' +
        '<button class="btn warm block" data-act="sendnow">ارسال ' + fa(rs.length) + ' پیامک از سیم‌کارت گوشی</button>');
      $('#msgprev').scrollIntoView();
    });
  };
  ACT.sendnow = function (el) {
    if (!PENDING) return;
    el.disabled = true; el.textContent = 'در حال ارسال…';
    sendSms(PENDING).then(function (r) { smsReport(r); el.textContent = 'انجام شد'; PENDING = null; });
  };

  // ---------- کارکنان ----------
  V.users = {
    title: 'کارکنان',
    data: function () { return ['/users']; },
    render: function (d) {
      return card('<ul class="list">' + d[0].items.map(function (u) {
        return li({ av: esc(u.name.charAt(0)), t: esc(u.name) + demo(u) + (u.is_active ? '' : ' ' + pill('غیرفعال', 'r')), s: esc(u.role_label) + ' · <span dir="ltr">' + esc(u.username) + '</span>',
          end: u.id !== S.user.id ? '<button class="btn sec sm" data-act="ureset" data-id="' + u.id + '">' + ic('key') + '</button> <button class="btn sec sm" data-act="utoggle" data-id="' + u.id + '">' + (u.is_active ? 'غیرفعال' : 'فعال') + '</button>' : '' });
      }).join('') + '</ul>') + '<a class="fab" href="#/users/new">' + ic('plus') + '</a>';
    }
  };
  ACT.ureset = function (el) { confirmBox('رمز جدید صادر شود؟', function () { post('/users/' + el.getAttribute('data-id') + '/reset').then(function (j) { credsBox(j); }).catch(function (e) { toast(e.message, 'err'); }); }); };
  ACT.utoggle = function (el) { confirmBox('وضعیت حساب تغییر کند؟', function () { post('/users/' + el.getAttribute('data-id') + '/toggle').then(function () { route(); }).catch(function (e) { toast(e.message, 'err'); }); }); };
  V.userForm = {
    title: 'حساب جدید',
    render: function () {
      return card('<form data-form="user">' + field('نقش', sel('role', [['teacher', 'استاد'], ['secretary', 'منشی'], ['admin', 'مدیر']])) + field('نام و نام خانوادگی *', inp('full_name', '', 'required')) +
        field('نام کاربری (انگلیسی) *', inp('username', '', 'required dir="ltr" autocapitalize="off"')) + field('موبایل', inp('phone', '', 'dir="ltr" inputmode="tel"')) + field('تخصص', inp('specialty', '')) +
        '<button class="btn block">ساخت حساب</button></form>');
    }
  };
  FORM.user = function (o) { return post('/users', o).then(function (j) { credsBox(j, 'حساب ساخته شد'); go('#/users'); }); };

  // ---------- بیشتر / حساب ----------
  V.more = {
    title: 'بیشتر',
    render: function () {
      var r = role(), T = [];
      if (r === 'student') T.push(['#/myfinance', '💳', 'وضعیت مالی من']);
      T.push(['#/calendar', ic('cal'), 'تقویم'], ['#/announcements', ic('bell'), 'اطلاعیه‌ها']);
      if (r === 'teacher' || r === 'secretary') T.push(['#/daily', '📝', 'گزارش روزانه']);
      if (r === 'admin') T.push(['#/daily', '📝', 'گزارش‌های کارکنان'], ['#/attendance', ic('check'), 'حضور و غیاب'], ['#/claims', '🧾', 'کارت‌به‌کارت‌ها'], ['#/card', '💳', 'کارت آموزشگاه'],
        ['#/users', ic('users'), 'کارکنان'], ['#/reports', ic('chart'), 'گزارش مالی']);
      if (r !== 'student') T.push(['#/messages', ic('sms'), 'ارسال پیام'], ['#/students', ic('users'), 'هنرجویان']);
      if (r === 'admin' || r === 'secretary') T.push(['#/courses', ic('book'), 'درس‌ها']);
      if (r === 'secretary') T.push(['#/calendar', ic('cal'), 'تقویم']);
      T.push(['#/account', ic('user'), 'حساب و تم']);
      var seen = {};
      return '<div class="tiles">' + T.filter(function (t) { if (seen[t[0]]) return false; seen[t[0]] = 1; return true; }).map(function (t) { return '<a class="tile" href="' + t[0] + '"><span class="ic">' + t[1] + '</span>' + t[2] + '</a>'; }).join('') + '</div>';
    }
  };
  V.account = {
    title: 'حساب من',
    render: function () {
      var u = S.user, th = (S.me && S.me.themes) || {};
      var b = (S.me && S.me.brand) || {};
      return card('<div style="display:flex;align-items:center;gap:12px"><div class="avatar" style="width:52px;height:52px;font-size:1.3rem">' + esc(u.name.charAt(0)) + '</div><div><h2>' + esc(u.name) + demo(u) + '</h2><small class="muted">' + esc(u.role_label) + ' · <span dir="ltr">' + esc(u.username) + '</span></small></div></div>') +
        card('<h2 style="margin-bottom:10px">🎨 تم و ظاهر</h2><div class="themes">' + Object.keys(th).map(function (k) {
          return '<button class="theme-sw ' + (u.theme === k ? 'on' : '') + '" data-theme-preview="' + k + '" data-act="theme" data-t="' + k + '"><span class="sw-art"><i></i><i></i><i></i><i></i></span><b>' + esc(th[k].name) + '</b>' + (u.theme === k ? '<small>✓ فعال</small>' : '') + '</button>';
        }).join('') + '</div>') +
        '<div class="actions"><a class="btn sec" href="#/password">' + ic('key') + ' تغییر رمز</a><button class="btn danger" data-act="logout">' + ic('logout') + ' خروج</button></div>' +
        '<hr class="leaf">' + card('<div style="text-align:center"><b>' + esc(b.name || '') + '</b><br><small>' + esc(b.address || '') + '</small><br><a href="tel:' + esc(b.phone || '') + '">' + fa(b.phone || '') + '</a> · <a href="https://instagram.com/' + esc(b.instagram || '') + '" dir="ltr">@' + esc(b.instagram || '') + '</a></div>', 'flat') +
        '<p class="muted" style="text-align:center;font-size:.75rem">نسخه‌ی اپ ' + fa(CFG.version || '') + '</p>';
    }
  };
  ACT.theme = function (el) {
    var t = el.getAttribute('data-t');
    S.user.theme = t; applyTheme(t); saveSession(); route();
    post('/me/theme', { theme: t }).catch(function (e) { toast(e.message, 'err'); });
  };

  // ---------------- مسیرها ----------------
  R('/login', V.login); R('/password', V.password); R('/home', V.home);
  R('/students', V.students); R('/students/new', V.studentForm); R('/student/:id', V.student); R('/student/:id/edit', V.studentForm);
  R('/enrollment/:id', V.enrollment); R('/note/:id', V.note); R('/classnote/:id', V.classnote);
  R('/classes', V.classes); R('/classes/new', V.classForm); R('/class/:id', V.klass); R('/classes/:id/edit', V.classForm);
  R('/courses', V.courses); R('/courses/:id', V.courseForm);
  R('/attendance', V.attendance); R('/attendance/:id', V.sheet); R('/matrix/:id', V.matrix);
  R('/calendar', V.calendar); R('/announcements', V.announcements);
  R('/finance', V.finance); R('/ledger/:id', V.ledger); R('/pay/:id', V.pay); R('/claims', V.claims); R('/card', V.card); R('/reports', V.reports);
  R('/myfinance', V.myfinance); R('/claim/:id', V.claim);
  R('/daily', V.daily); R('/messages', V.messages); R('/users', V.users); R('/users/new', V.userForm);
  R('/more', V.more); R('/account', V.account);

  // ---------------- شروع ----------------
  loadSession();
  applyTheme();
  $('#back').addEventListener('click', function () { history.back(); });
  if (S.token) refreshMe().then(function () { if (S.user.must_change) go('#/password'); }).catch(function () {});
  route();
  window.__appReady = true;
})();
