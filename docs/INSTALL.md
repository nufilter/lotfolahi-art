# راهنمای نصب، راه‌اندازی و انتشار روی اینترنت

## پیش‌نیاز

- یک سرور مجازی (VPS) با **Ubuntu 22.04/24.04** یا **Debian 12**، حداقل ۱ گیگ رم
- دسترسی root
- (پیشنهادی) یک دامنه یا زیردامنه، مثل `panel.example.com`

## ۱) اتصال دامنه (انتشار روی اینترنت)

در پنل DNS دامنه (مثلاً Cloudflare) یک رکورد بسازید:

| نوع | نام | مقدار |
|---|---|---|
| A | `panel` | آی‌پی سرور |

اگر از Cloudflare استفاده می‌کنید، هنگام نصب ابر نارنجی را **خاموش** (DNS only) بگذارید تا گواهی SSL گرفته شود؛ بعد از نصب می‌توانید روشنش کنید و حالت SSL را روی **Full** بگذارید.

## ۲) نصب با یک دستور

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/nufilter/lotfolahi-art/main/install.sh)
```

**اگر مخزن خصوصی است** (یک توکن GitHub با دسترسی خواندن مخزن لازم است):

```bash
export GH_TOKEN=توکن_شما
bash <(curl -fsSL -H "Authorization: token $GH_TOKEN" https://raw.githubusercontent.com/nufilter/lotfolahi-art/main/install.sh)
```

**نصب از فایل zip** (بدون GitHub): فایل را روی سرور آپلود کنید و:

```bash
cd /root && unzip -o lotfolahi-art.zip && bash lotfolahi-art/install.sh
```

نصب‌کننده این‌ها را می‌پرسد:

1. **دامنه** — اگر خالی بگذارید، سامانه روی `http://IP:8000` بالا می‌آید (فقط برای تست؛ برای استفاده‌ی واقعی دامنه و HTTPS لازم است).
2. **پورت داخلی** — پیش‌فرض ۸۰۰۰.
3. **ایمیل** برای گواهی SSL رایگان (Let's Encrypt).
4. **نام کاربری، نام و رمز مدیر اصلی** — رمز فقط روی سرور وارد می‌شود و جایی ذخیره‌ی خوانا ندارد.

کارهایی که خودکار انجام می‌شود: نصب پایتون و وابستگی‌ها در `/opt/artschool`، ساخت `.env` با کلید امنیتی تصادفی، سرویس systemd به نام `artschool`، nginx + HTTPS، پشتیبان‌گیری شبانه ساعت ۳، و دستور مدیریتی `artschool`.

## ۳) به‌روزرسانی

```bash
artschool update
```

(برای مخزن خصوصی: `GH_TOKEN=توکن artschool update` — برای نصب از zip: zip جدید را مثل بالا اجرا کنید.) کد جدید دریافت و سرویس ری‌استارت می‌شود؛ `.env` و پایگاه داده دست نمی‌خورند.

## دستورهای مدیریتی

```
artschool help
artschool status | logs | restart
artschool create-admin
artschool reset-password <نام‌کاربری>
artschool config        ← پیامک، درگاه، دامنه
artschool backup
artschool restore <فایل>
```

## نصب روی اپ (PWA)

سامانه قابل نصب مثل اپلیکیشن است و آیکون آموزشگاه روی صفحه‌ی گوشی قرار می‌گیرد:
- **اندروید (Chrome):** منو ⋮ ← «افزودن به صفحه اصلی / نصب برنامه»
- **آیفون (Safari):** دکمه‌ی اشتراک‌گذاری ← «Add to Home Screen»

## اجرای محلی برای توسعه

```bash
git clone https://github.com/nufilter/lotfolahi-art.git && cd lotfolahi-art
./scripts/dev.sh
```

این اسکریپت در حالت توسعه یک حساب مدیر آزمایشی و داده‌ی نمونه می‌سازد و اطلاعات ورود را فقط در ترمینال نشان می‌دهد:
`demo_admin` / `Demo-admin-1405` (همه‌ی این داده‌ها برچسب «آزمایشی» دارند).

اجرای آزمون‌ها: `pip install pytest httpx && pytest -q`
