// داخل اپ اندروید، چاپ رسید از طریق سرویس چاپ اندروید انجام می‌شود
if (window.AndroidBridge && window.AndroidBridge.print) { window.print = function () { window.AndroidBridge.print(); }; }
// تأیید عملیات حساس + نمایش رمز + ثبت سرویس‌ورکر
document.addEventListener('submit', function (e) {
  var msg = e.target.getAttribute('data-confirm');
  if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
  var b = e.target.querySelector('button[type=submit],button:not([type])');
  if (b && !e.defaultPrevented) { setTimeout(function () { b.disabled = true; b.dataset.t = b.textContent; b.textContent = 'در حال ارسال…'; }, 0); }
});
document.addEventListener('click', function (e) {
  var t = e.target.closest('[data-toggle-pw]');
  if (t) { var i = document.getElementById(t.getAttribute('data-toggle-pw')); i.type = i.type === 'password' ? 'text' : 'password'; }
  var a = e.target.closest('[data-att-all]');
  if (a) { var v = a.getAttribute('data-att-all'); document.querySelectorAll('input[type=radio][value=' + v + ']').forEach(function (r) { r.checked = true; }); }
});
// قالب‌بندی سه‌رقمی مبلغ‌ها هنگام تایپ
document.addEventListener('input', function (e) {
  if (!e.target.matches('input[data-money]')) return;
  var fa = '۰۱۲۳۴۵۶۷۸۹', s = e.target.value.replace(/[۰-۹]/g, function (d) { return fa.indexOf(d); }).replace(/[^\d]/g, '');
  e.target.value = s ? Number(s).toLocaleString('en-US') : '';
  var h = e.target.parentElement.querySelector('[data-money-hint]');
  if (h) h.textContent = s ? Number(s).toLocaleString('fa-IR') + ' تومان' : '';
});
if ('serviceWorker' in navigator) { window.addEventListener('load', function () { navigator.serviceWorker.register('/sw.js').catch(function () {}); }); }
