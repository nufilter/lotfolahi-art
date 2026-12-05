"""ارسال پیامک.

اگر SMS_PROVIDER و SMS_API_KEY در .env تنظیم نشده باشند، هیچ پیامکی ارسال نمی‌شود
و فقط در «گزارش پیامک‌ها» با وضعیت «پیامک پیکربندی نشده» ثبت می‌شود.

سرویس‌های پشتیبانی‌شده:
  kavenegar  → SMS_API_KEY = کلید API کاوه‌نگار، SMS_SENDER = شماره خط
  smsir      → SMS_API_KEY = کلید API سامانه sms.ir، SMS_SENDER = شماره خط
"""
import logging
import urllib.parse

from ..config import settings
from ..models import SmsLog
from .http import get_json, post_json

log = logging.getLogger("sms")


def _send_kavenegar(phone, text):
    url = f"https://api.kavenegar.com/v1/{urllib.parse.quote(settings.SMS_API_KEY)}/sms/send.json"
    params = {"receptor": phone, "message": text}
    if settings.SMS_SENDER:
        params["sender"] = settings.SMS_SENDER
    r = get_json(url, params)
    status = (r.get("return") or {}).get("status")
    return status == 200, str((r.get("return") or {}).get("message", r))[:300]


def _send_smsir(phone, text):
    r = post_json("https://api.sms.ir/v1/send/bulk",
                  {"lineNumber": settings.SMS_SENDER, "messageText": text, "mobiles": [phone]},
                  headers={"X-API-KEY": settings.SMS_API_KEY})
    return r.get("status") == 1, str(r.get("message", r))[:300]


PROVIDERS = {"kavenegar": _send_kavenegar, "smsir": _send_smsir}


def send_sms(db, phone, text, user=None):
    """پیامک را ارسال (یا در صورت غیرفعال بودن، فقط ثبت) می‌کند. خروجی: SmsLog"""
    if not settings.sms_enabled or settings.SMS_PROVIDER not in PROVIDERS:
        entry = SmsLog(to_phone=phone, text=text, status="disabled",
                       provider_message="سرویس پیامک در فایل .env پیکربندی نشده است.",
                       created_by=user.id if user else None)
    else:
        try:
            ok, msg = PROVIDERS[settings.SMS_PROVIDER](phone, text)
        except Exception as e:  # خطای شبکه
            log.exception("sms error")
            ok, msg = False, f"خطای ارتباط با سرویس پیامک: {e.__class__.__name__}"
        entry = SmsLog(to_phone=phone, text=text, status="sent" if ok else "failed",
                       provider_message=msg, created_by=user.id if user else None)
    db.add(entry)
    return entry
