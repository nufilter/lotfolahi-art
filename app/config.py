"""تنظیمات برنامه — همه از متغیرهای محیطی (.env) خوانده می‌شوند."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file():
    env_path = Path(os.environ.get("ART_ENV_FILE", BASE_DIR / ".env"))
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env_file()


def env(key, default=""):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    v = os.environ.get(key)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    APP_ENV = env("APP_ENV", "production")  # production | development
    SECRET_KEY = env("SECRET_KEY", "")
    BASE_URL = env("BASE_URL", "http://localhost:8000").rstrip("/")
    DATA_DIR = Path(env("DATA_DIR", str(BASE_DIR / "data")))
    DATABASE_URL = env("DATABASE_URL", "")
    BACKUP_DIR = Path(env("BACKUP_DIR", str(BASE_DIR / "backups")))
    BACKUP_KEEP = int(env("BACKUP_KEEP", "14"))
    SESSION_HOURS = int(env("SESSION_HOURS", "12"))
    COOKIE_SECURE = env_bool("COOKIE_SECURE", False)

    # پیامک (اختیاری)
    SMS_PROVIDER = env("SMS_PROVIDER", "")  # kavenegar | ippanel | (خالی = غیرفعال)
    SMS_API_KEY = env("SMS_API_KEY", "")
    SMS_SENDER = env("SMS_SENDER", "")

    # درگاه پرداخت (اختیاری)
    PAYMENT_GATEWAY = env("PAYMENT_GATEWAY", "")  # zarinpal | (خالی = غیرفعال)
    ZARINPAL_MERCHANT_ID = env("ZARINPAL_MERCHANT_ID", "")
    ZARINPAL_SANDBOX = env_bool("ZARINPAL_SANDBOX", False)

    @property
    def is_dev(self):
        return self.APP_ENV == "development"

    @property
    def db_url(self):
        if self.DATABASE_URL:
            return self.DATABASE_URL
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{self.DATA_DIR / 'artschool.db'}"

    @property
    def apk_dir(self):
        return self.DATA_DIR / "app"

    @property
    def apk_path(self):
        return self.apk_dir / "lotfolahi-art.apk"

    @property
    def sms_enabled(self):
        return bool(self.SMS_PROVIDER and self.SMS_API_KEY)

    @property
    def payment_enabled(self):
        return self.PAYMENT_GATEWAY == "zarinpal" and bool(self.ZARINPAL_MERCHANT_ID)


settings = Settings()

BRAND = {
    "name": "آموزشگاه هنرهای تجسمی مهدیه لطف‌اللهی",
    "short": "آموزشگاه مهدیه لطف‌اللهی",
    "name_en": "Mahdieh Lotfolahi Art",
    "phone": "09934881017",
    "address": "تیران، پاساژ نگین، طبقه اول، واحد ۵۰",
    "instagram": "mahdieh_lotfolahi_art",
    "slogan": "هنر، آغازی برای دیدن زیبایی جهان",
}
