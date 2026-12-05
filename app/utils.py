"""ابزارهای کمکی: تاریخ شمسی، اعداد فارسی، قالب پول، اعتبارسنجی."""
import re
from datetime import date, datetime

import jdatetime

FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
WEEKDAYS = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه"]
MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
          "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


class ValidationError(Exception):
    """خطای اعتبارسنجی با پیام فارسی برای نمایش به کاربر."""


def to_en_digits(s):
    if s is None:
        return ""
    s = str(s)
    for i in range(10):
        s = s.replace(FA_DIGITS[i], str(i)).replace(AR_DIGITS[i], str(i))
    return s


def fa(s):
    if s is None:
        return ""
    s = str(s)
    return "".join(FA_DIGITS[int(c)] if c.isdigit() and c.isascii() else c for c in s)


def money(v):
    try:
        v = int(v or 0)
    except (TypeError, ValueError):
        return fa(v)
    sign = "-" if v < 0 else ""
    return fa(f"{sign}{abs(v):,}").replace(",", "٬")


def jdate(d, fmt="%Y/%m/%d"):
    if not d:
        return "—"
    if isinstance(d, datetime):
        return fa(jdatetime.datetime.fromgregorian(datetime=d).strftime(fmt + " %H:%M" if fmt == "%Y/%m/%d" else fmt))
    return fa(jdatetime.date.fromgregorian(date=d).strftime(fmt))


def jdate_only(d):
    if not d:
        return "—"
    if isinstance(d, datetime):
        d = d.date()
    return fa(jdatetime.date.fromgregorian(date=d).strftime("%Y/%m/%d"))


def jdate_long(d):
    if not d:
        return "—"
    if isinstance(d, datetime):
        d = d.date()
    j = jdatetime.date.fromgregorian(date=d)
    return fa(f"{WEEKDAYS[j.weekday()]} {j.day} {MONTHS[j.month - 1]} {j.year}")


def jdate_input(d):
    """مقدار پیش‌فرض برای فیلد تاریخ (ارقام لاتین برای ویرایش راحت)."""
    if not d:
        return ""
    if isinstance(d, datetime):
        d = d.date()
    return jdatetime.date.fromgregorian(date=d).strftime("%Y/%m/%d")


def today_jalali():
    return jdatetime.date.today().strftime("%Y/%m/%d")


def parse_jdate(s, field="تاریخ", required=False):
    s = to_en_digits(s or "").strip().replace("-", "/")
    if not s:
        if required:
            raise ValidationError(f"وارد کردن {field} الزامی است.")
        return None
    m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", s)
    if not m:
        raise ValidationError(f"{field} را به شکل ۱۴۰۳/۰۹/۱۵ وارد کنید.")
    try:
        return jdatetime.date(int(m[1]), int(m[2]), int(m[3])).togregorian()
    except ValueError:
        raise ValidationError(f"{field} واردشده معتبر نیست.")


def weekday_index(d):
    """۰=شنبه … ۶=جمعه"""
    return (d.weekday() + 2) % 7


def weekdays_label(s):
    if not s:
        return "—"
    try:
        return "، ".join(WEEKDAYS[int(x)] for x in s.split(",") if x != "")
    except (ValueError, IndexError):
        return "—"


def normalize_phone(s, field="شماره موبایل", required=True):
    s = re.sub(r"[\s\-()]", "", to_en_digits(s or ""))
    if not s:
        if required:
            raise ValidationError(f"وارد کردن {field} الزامی است.")
        return ""
    if s.startswith("+98"):
        s = "0" + s[3:]
    elif s.startswith("0098"):
        s = "0" + s[4:]
    elif s.startswith("98") and len(s) == 12:
        s = "0" + s[2:]
    elif s.startswith("9") and len(s) == 10:
        s = "0" + s
    if not re.fullmatch(r"09\d{9}", s):
        raise ValidationError(f"{field} باید ۱۱ رقم و با ۰۹ شروع شود.")
    return s


def parse_int(s, field, min_v=0, max_v=None, required=False, default=0):
    s = to_en_digits(s or "").replace(",", "").replace("٬", "").strip()
    if not s:
        if required:
            raise ValidationError(f"وارد کردن {field} الزامی است.")
        return default
    if not re.fullmatch(r"-?\d+", s):
        raise ValidationError(f"{field} باید عدد باشد.")
    v = int(s)
    if v < min_v:
        raise ValidationError(f"{field} نمی‌تواند کمتر از {fa(min_v)} باشد.")
    if max_v is not None and v > max_v:
        raise ValidationError(f"{field} نمی‌تواند بیشتر از {fa(max_v)} باشد.")
    return v


def require_text(s, field, max_len=200):
    s = (s or "").strip()
    if not s:
        raise ValidationError(f"وارد کردن {field} الزامی است.")
    if len(s) > max_len:
        raise ValidationError(f"{field} حداکثر {fa(max_len)} کاراکتر است.")
    return s


def opt_text(s, max_len=2000):
    return (s or "").strip()[:max_len]


def parse_time(s, field="ساعت"):
    s = to_en_digits(s or "").strip()
    if not s:
        return ""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", s)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValidationError(f"{field} را به شکل ۱۶:۳۰ وارد کنید.")
    return f"{int(m[1]):02d}:{m[2]}"


def validate_national_code(s):
    s = to_en_digits(s or "").strip()
    if not s:
        return ""
    if not re.fullmatch(r"\d{10}", s) or len(set(s)) == 1:
        raise ValidationError("کد ملی باید ۱۰ رقم و معتبر باشد.")
    check = int(s[9])
    total = sum(int(s[i]) * (10 - i) for i in range(9)) % 11
    if not ((total < 2 and check == total) or (total >= 2 and check == 11 - total)):
        raise ValidationError("کد ملی واردشده معتبر نیست.")
    return s


STATUS_LABELS = {
    "class": {"open": "در حال ثبت‌نام", "running": "در حال برگزاری", "finished": "پایان‌یافته", "canceled": "لغوشده"},
    "enroll": {"active": "فعال", "withdrawn": "انصراف", "completed": "پایان دوره"},
    "student": {"active": "فعال", "inactive": "غیرفعال"},
    "attendance": {"present": "حاضر", "absent": "غایب", "late": "تأخیر", "excused": "غیبت موجه"},
    "method": {"cash": "نقدی", "card": "کارت به کارت", "pos": "کارتخوان", "transfer": "واریز بانکی", "online": "درگاه اینترنتی"},
    "audience": {"all": "همه", "staff": "کارکنان", "teachers": "استادان", "students": "هنرجویان", "class": "یک کلاس"},
    "online": {"pending": "در انتظار", "paid": "موفق", "failed": "ناموفق"},
    "sms": {"sent": "ارسال شد", "failed": "خطا", "disabled": "پیامک پیکربندی نشده"},
}


def label(kind, key):
    return STATUS_LABELS.get(kind, {}).get(key, key)


def jday(d):
    return fa(jdatetime.date.fromgregorian(date=d).day) if d else ""


def jmonth(d):
    return MONTHS[jdatetime.date.fromgregorian(date=d).month - 1] if d else ""
