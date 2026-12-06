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
    "jdate_long": utils.jdate_long, "jday": utils.jday, "jmonth": utils.jmonth, "jdate_input": utils.jdate_input, "weekdays": utils.weekdays_label,
})
env.globals.update({"THEMES": None, "label": utils.label, "WEEKDAYS": utils.WEEKDAYS, "settings": settings,
                    "today_jalali": utils.today_jalali, "STATUS": utils.STATUS_LABELS})

NAV = {
    "admin": [("/admin", "داشبورد", "home"), ("/office/students", "هنرجویان", "users"),
              ("/office/classes", "کلاس‌ها", "palette"), ("/office/finance", "مالی", "wallet"),
              ("/calendar", "تقویم", "cal")],
    "secretary": [("/office", "داشبورد", "home"), ("/office/students", "هنرجویان", "users"),
                  ("/office/classes", "کلاس‌ها", "palette"), ("/attendance", "حضور و غیاب", "check"),
                  ("/calendar", "تقویم", "cal")],
    "teacher": [("/teacher", "داشبورد", "home"), ("/teacher/classes", "کلاس‌ها", "palette"),
                ("/attendance", "حضور و غیاب", "check"), ("/calendar", "تقویم", "cal"), ("/account", "حساب من", "user")],
    "student": [("/student", "خانه", "home"), ("/student/classes", "کلاس‌ها", "palette"),
                ("/attendance", "حضور و غیاب", "check"), ("/calendar", "تقویم", "cal"), ("/account", "حساب من", "user")],
}
MORE = {"admin": "/admin/more", "secretary": "/office/more"}


def render(request: Request, name: str, ctx: dict | None = None, status_code: int = 200):
    user = getattr(request.state, "user", None)
    data = {
        "request": request, "brand": get_brand(), "user": user,
        "nav": NAV.get(user.role, []) if user else [],
        "more_url": MORE.get(user.role) if user else None,
        "theme": theme_of(request, user),
        "path": request.url.path, "csrf": csrf_token(request), "flashes": [] if request.headers.get("x-prefetch") else pop_flashes(request),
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


THEMES = {
    "leaf": ("برگ و کاغذ", "#2E4A23", "#FBF5E3"),
    "watercolor": ("آبرنگ", "#3B6E8F", "#F4F8FB"),
    "tazhib": ("تذهیب", "#1E3A6E", "#F7F1E1"),
    "terracotta": ("سفال", "#8A3B22", "#FAF0E6"),
    "starry": ("شب پرستاره", "#16234A", "#0E1630"),
    "charcoal": ("زغال و سیاه‌قلم", "#2B2B2B", "#F2F1EE"),
    "lavender": ("یاس بنفش", "#5B3F7A", "#F7F3FB"),
    "pistachio": ("پسته‌ای", "#4F6B2A", "#F6F8EC"),
}


def theme_of(request, user):
    t = (user.theme if user and user.theme else "") or request.cookies.get("art_theme", "")
    return t if t in THEMES else "leaf"


env.globals["THEMES"] = THEMES
env.filters["zip"] = lambda a, b: list(zip(a, b))
