"""درگاه پرداخت اینترنتی (زرین‌پال، API نسخه ۴).

فعال‌سازی: در .env مقدارهای زیر را بگذارید و سرویس را ری‌استارت کنید:
  PAYMENT_GATEWAY=zarinpal
  ZARINPAL_MERCHANT_ID=<مرچنت ۳۶ کاراکتری از پنل زرین‌پال>
  BASE_URL=https://دامنه‌ی-شما   (آدرس بازگشت از درگاه بر اساس این ساخته می‌شود)
تا وقتی این مقدارها خالی باشند، دکمه‌ی پرداخت آنلاین به هنرجو نشان داده نمی‌شود.
مبالغ در سامانه به تومان است و با currency=IRT به زرین‌پال فرستاده می‌شود.
"""
from ..config import settings
from .http import post_json


def _base():
    return "https://sandbox.zarinpal.com" if settings.ZARINPAL_SANDBOX else "https://payment.zarinpal.com"


class GatewayError(Exception):
    pass


def request_payment(amount_toman, description, callback_url, mobile=""):
    payload = {"merchant_id": settings.ZARINPAL_MERCHANT_ID, "amount": int(amount_toman), "currency": "IRT",
               "callback_url": callback_url, "description": description[:250]}
    if mobile:
        payload["metadata"] = {"mobile": mobile}
    try:
        r = post_json(_base() + "/pg/v4/payment/request.json", payload)
    except Exception as e:
        raise GatewayError(f"ارتباط با درگاه پرداخت برقرار نشد ({e.__class__.__name__}).")
    data = r.get("data") or {}
    if data.get("code") == 100 and data.get("authority"):
        return data["authority"], f"{_base()}/pg/StartPay/{data['authority']}"
    errors = r.get("errors") or {}
    raise GatewayError(f"درگاه پرداخت درخواست را نپذیرفت (کد {errors.get('code', data.get('code', '؟'))}).")


def verify_payment(amount_toman, authority):
    """خروجی: (موفق؟, شماره پیگیری یا پیام خطا)"""
    try:
        r = post_json(_base() + "/pg/v4/payment/verify.json",
                      {"merchant_id": settings.ZARINPAL_MERCHANT_ID, "amount": int(amount_toman), "currency": "IRT",
                       "authority": authority})
    except Exception as e:
        return False, f"ارتباط با درگاه برای تأیید پرداخت برقرار نشد ({e.__class__.__name__})."
    data = r.get("data") or {}
    if data.get("code") in (100, 101):
        return True, str(data.get("ref_id", ""))
    errors = r.get("errors") or {}
    return False, f"پرداخت تأیید نشد (کد {errors.get('code', data.get('code', '؟'))})."
