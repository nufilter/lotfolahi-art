#!/usr/bin/env python3
"""ابزار مدیریت سامانه از خط فرمان. روی سرور با دستور `artschool <فرمان>` اجرا می‌شود."""
import argparse
import getpass
import os
import re
import secrets
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))


def _db():
    from app.db import init_db, SessionLocal
    init_db()
    return SessionLocal()


def _ask(prompt, default="", secret=False, validate=None):
    while True:
        suffix = f" [{default}]" if default and not secret else ""
        v = (getpass.getpass(f"{prompt}: ") if secret else input(f"{prompt}{suffix}: ")).strip()
        v = v or default
        if validate:
            err = validate(v)
            if err:
                print("  ✗", err)
                continue
        return v


def cmd_init(a):
    _db().close()
    print("✓ پایگاه داده آماده است.")


def cmd_create_admin(a):
    from app.models import User
    from app.security import hash_password, password_problem
    db = _db()
    username = a.username or _ask("نام کاربری مدیر (انگلیسی)", "admin",
                                  validate=lambda v: None if re.fullmatch(r"[a-z0-9_.\-]{3,40}", v)
                                  else "فقط حروف کوچک انگلیسی، عدد، . - _ (۳ تا ۴۰ کاراکتر)")
    if db.query(User).filter_by(username=username).first():
        print(f"✗ کاربر «{username}» از قبل وجود دارد. برای تغییر رمز: artschool reset-password {username}")
        sys.exit(1)
    full_name = a.name or _ask("نام و نام خانوادگی", "مهدیه لطف‌اللهی")
    if a.password_env:
        pw = os.environ.get(a.password_env, "")
    else:
        while True:
            pw = _ask("رمز عبور (حداقل ۸ کاراکتر، حرف و عدد)", secret=True, validate=password_problem)
            if pw == _ask("تکرار رمز عبور", secret=True):
                break
            print("  ✗ تکرار رمز یکسان نیست.")
    prob = password_problem(pw)
    if prob:
        print("✗", prob)
        sys.exit(1)
    db.add(User(username=username, full_name=full_name, role="admin", password_hash=hash_password(pw),
                is_demo=bool(a.demo)))
    db.commit()
    print(f"✓ حساب مدیر «{username}» ساخته شد.")


def cmd_reset_password(a):
    from app.models import User
    from app.security import hash_password, random_password
    db = _db()
    u = db.query(User).filter_by(username=a.username).first()
    if not u:
        print("✗ کاربر پیدا نشد.")
        sys.exit(1)
    pw = random_password()
    u.password_hash = hash_password(pw)
    u.must_change_password = True
    u.is_active = True
    u.session_version += 1
    db.commit()
    print(f"✓ رمز موقت جدید برای {u.username}: {pw}\n  (در اولین ورود باید تغییر کند)")


def cmd_list_admins(a):
    from app.models import User
    for u in _db().query(User).filter_by(role="admin").all():
        print(f"- {u.username}  ({u.full_name}){'  [غیرفعال]' if not u.is_active else ''}")


def cmd_seed_demo(a):
    from app.demo import seed_demo
    try:
        creds = seed_demo(_db())
    except ValueError as e:
        print("✗", e)
        sys.exit(1)
    print("✓ داده‌ی آزمایشی ساخته شد. حساب‌های آزمایشی:")
    for u, p, r in creds:
        print(f"  {r:6}  {u:16}  {p}")


def cmd_purge_demo(a):
    from app.demo import purge_demo
    print("✓ پاک شد:", purge_demo(_db()))


def cmd_backup(a):
    from app.services.backup import create_backup
    print("✓", create_backup())


def cmd_restore(a):
    from app.services.backup import restore_backup, create_backup
    f = Path(a.file)
    if not f.exists():
        print("✗ فایل پیدا نشد.")
        sys.exit(1)
    if not a.yes and input("اطلاعات فعلی با نسخه‌ی پشتیبان جایگزین می‌شود. ادامه؟ (yes/no): ").strip() != "yes":
        return
    print("  پشتیبان ایمنی از وضعیت فعلی:", create_backup())
    restore_backup(f)
    print("✓ بازیابی انجام شد. سرویس را ری‌استارت کنید: systemctl restart artschool")


# ---------- تنظیم .env ----------
def _read_env(path):
    data = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip()
    return data


def _write_env(path, data):
    order = ["APP_ENV", "SECRET_KEY", "BASE_URL", "COOKIE_SECURE", "DATA_DIR", "BACKUP_DIR", "BACKUP_KEEP",
             "SESSION_HOURS", "SMS_PROVIDER", "SMS_API_KEY", "SMS_SENDER", "PAYMENT_GATEWAY", "ZARINPAL_MERCHANT_ID",
             "ZARINPAL_SANDBOX", "PORT"]
    keys = order + [k for k in data if k not in order]
    lines = ["# تنظیمات سامانه آموزشگاه — این فایل محرمانه است", ""]
    lines += [f"{k}={data[k]}" for k in keys if k in data]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)


def cmd_gen_env(a):
    """ساخت .env اولیه (توسط نصب‌کننده)"""
    path = BASE / ".env"
    data = _read_env(path)
    data.setdefault("APP_ENV", "production")
    data.setdefault("SECRET_KEY", secrets.token_urlsafe(48))
    data["BASE_URL"] = a.base_url or data.get("BASE_URL", "http://localhost:8000")
    data["COOKIE_SECURE"] = "true" if data["BASE_URL"].startswith("https://") else "false"
    data.setdefault("DATA_DIR", str(BASE / "data"))
    data.setdefault("BACKUP_DIR", str(BASE / "backups"))
    data.setdefault("BACKUP_KEEP", "14")
    data.setdefault("SESSION_HOURS", "12")
    for k in ("SMS_PROVIDER", "SMS_API_KEY", "SMS_SENDER", "PAYMENT_GATEWAY", "ZARINPAL_MERCHANT_ID"):
        data.setdefault(k, "")
    data.setdefault("ZARINPAL_SANDBOX", "false")
    data.setdefault("PORT", a.port or "8000")
    _write_env(path, data)
    print("✓ فایل .env آماده شد.")


def cmd_config(a):
    path = BASE / ".env"
    data = _read_env(path)
    print("\n۱) پیامک   ۲) درگاه پرداخت زرین‌پال   ۳) آدرس سامانه (دامنه)   ۴) خروج")
    ch = input("انتخاب: ").strip()
    if ch == "1":
        prov = _ask("سرویس (kavenegar یا smsir، خالی = غیرفعال)", data.get("SMS_PROVIDER", ""),
                    validate=lambda v: None if v in ("", "kavenegar", "smsir") else "فقط kavenegar یا smsir")
        data["SMS_PROVIDER"] = prov
        if prov:
            data["SMS_API_KEY"] = _ask("کلید API", secret=True) or data.get("SMS_API_KEY", "")
            data["SMS_SENDER"] = _ask("شماره خط ارسال", data.get("SMS_SENDER", ""))
        else:
            data["SMS_API_KEY"] = data["SMS_SENDER"] = ""
    elif ch == "2":
        m = _ask("مرچنت زرین‌پال (۳۶ کاراکتر، خالی = غیرفعال)", data.get("ZARINPAL_MERCHANT_ID", ""))
        data["ZARINPAL_MERCHANT_ID"] = m
        data["PAYMENT_GATEWAY"] = "zarinpal" if m else ""
        data["ZARINPAL_SANDBOX"] = "true" if _ask("حالت آزمایشی سندباکس؟ (y/n)", "n").lower().startswith("y") else "false"
    elif ch == "3":
        url = _ask("آدرس کامل (مثل https://panel.example.com)", data.get("BASE_URL", ""))
        data["BASE_URL"] = url.rstrip("/")
        data["COOKIE_SECURE"] = "true" if url.startswith("https://") else "false"
    else:
        return
    _write_env(path, data)
    print("✓ ذخیره شد. برای اعمال: systemctl restart artschool")


def cmd_apk(a):
    """ساخت اپ اندروید (اگر دستور artschool قدیمی باشد هم کار می‌کند)."""
    import subprocess
    from app.config import settings
    url = a.url or settings.BASE_URL
    r = subprocess.call(["bash", str(BASE / "scripts" / "build_apk.sh"), url, str(settings.apk_path),
                         str(settings.apk_dir / "keys")])
    if r == 0:
        print(f"لینک دانلود برای هنرجویان:  {url}/app")
    sys.exit(r)


def main():
    p = argparse.ArgumentParser(prog="artschool", description="مدیریت سامانه آموزشگاه")
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("init").set_defaults(f=cmd_init)
    c = sp.add_parser("create-admin")
    c.add_argument("--username")
    c.add_argument("--name")
    c.add_argument("--password-env", help="نام متغیر محیطی حاوی رمز (برای اسکریپت)")
    c.add_argument("--demo", action="store_true", help="علامت آزمایشی")
    c.set_defaults(f=cmd_create_admin)
    r = sp.add_parser("reset-password")
    r.add_argument("username")
    r.set_defaults(f=cmd_reset_password)
    sp.add_parser("list-admins").set_defaults(f=cmd_list_admins)
    sp.add_parser("seed-demo").set_defaults(f=cmd_seed_demo)
    sp.add_parser("purge-demo").set_defaults(f=cmd_purge_demo)
    sp.add_parser("backup").set_defaults(f=cmd_backup)
    rs = sp.add_parser("restore")
    rs.add_argument("file")
    rs.add_argument("--yes", action="store_true")
    rs.set_defaults(f=cmd_restore)
    g = sp.add_parser("gen-env")
    g.add_argument("--base-url")
    g.add_argument("--port")
    g.set_defaults(f=cmd_gen_env)
    sp.add_parser("config").set_defaults(f=cmd_config)
    ap = sp.add_parser("apk", help="ساخت اپ اندروید")
    ap.add_argument("--url", help="آدرس سامانه (پیش‌فرض BASE_URL)")
    ap.set_defaults(f=cmd_apk)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
