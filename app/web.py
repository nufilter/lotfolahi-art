"""موتور قالب و ابزار رندر صفحات."""
from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from .config import BRAND, BASE_DIR, settings
from . import utils
from .security import csrf_token, pop_flashes

templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))
env = templates.env
env.filters.update({
    "fa": utils.fa, "money": utils.money, "jdate": utils.jdate, "jdate_only": utils.jdate_only,
    "jdate_long": utils.jdate_long, "jdate_input": utils.jdate_input, "weekdays": utils.weekdays_label,
})
env.globals.update({"label": utils.label, "WEEKDAYS": utils.WEEKDAYS, "settings": settings,
                    "today_jalali": utils.today_jalali, "STATUS": utils.STATUS_LABELS})

NAV = {
    "admin": [("/admin", "داشبورد", "home"), ("/office/students", "هنرجویان", "users"),
              ("/office/classes", "کلاس‌ها", "palette"), ("/office/payments", "مالی", "wallet"),
              ("/admin/more", "بیشتر", "grid")],
    "secretary": [("/office", "داشبورد", "home"), ("/office/students", "هنرجویان", "users"),
                  ("/office/classes", "کلاس‌ها", "palette"), ("/office/payments", "مالی", "wallet"),
                  ("/office/more", "بیشتر", "grid")],
    "teacher": [("/teacher", "داشبورد", "home"), ("/teacher/classes", "کلاس‌های من", "palette"),
                ("/announcements", "اطلاعیه‌ها", "bell"), ("/account", "حساب من", "user")],
    "student": [("/student", "خانه", "home"), ("/student/classes", "کلاس‌ها", "palette"),
                ("/student/payments", "پرداخت‌ها", "wallet"), ("/announcements", "اطلاعیه‌ها", "bell"),
                ("/account", "حساب من", "user")],
}


def render(request: Request, name: str, ctx: dict | None = None, status_code: int = 200):
    user = getattr(request.state, "user", None)
    data = {
        "request": request, "brand": get_brand(), "user": user,
        "nav": NAV.get(user.role, []) if user else [],
        "path": request.url.path, "csrf": csrf_token(request), "flashes": pop_flashes(request),
        "has_apk": settings.apk_path.exists(),
        "in_app": "LotfolahiArtApp" in request.headers.get("user-agent", ""),
    }
    if ctx:
        data.update(ctx)
    return templates.TemplateResponse(request, name, data, status_code=status_code)


def redirect(url: str):
    return RedirectResponse(url, status_code=303)


_brand_cache = {}


def get_brand():
    b = dict(BRAND)
    b.update(_brand_cache)
    return b


def load_brand_overrides(db):
    from .models import Setting
    _brand_cache.clear()
    for s in db.query(Setting).filter(Setting.key.like("brand_%")).all():
        if s.value:
            _brand_cache[s.key[6:]] = s.value
