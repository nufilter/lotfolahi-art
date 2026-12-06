from fastapi import APIRouter, Depends, Request
import json

from fastapi.responses import JSONResponse, FileResponse
from sqlalchemy import select, or_, and_
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Announcement, ClassGroup, Enrollment
from ..config import settings
from ..security import current_user, get_optional_user, read_form, flash, audit, Forbidden, NotFound
from ..utils import require_text, opt_text, ValidationError
from ..web import render, redirect, get_brand

router = APIRouter()


def visible_announcements(db: Session, user):
    q = select(Announcement).order_by(Announcement.created_at.desc())
    if user.role in ("admin", "secretary"):
        pass
    elif user.role == "teacher":
        own = select(ClassGroup.id).where(ClassGroup.teacher_id == user.id)
        q = q.where(or_(Announcement.audience.in_(["all", "staff", "teachers"]),
                        and_(Announcement.audience == "class", Announcement.class_id.in_(own))))
    else:
        sid = user.student.id if user.student else -1
        mine = select(Enrollment.class_id).where(Enrollment.student_id == sid, Enrollment.status != "withdrawn")
        q = q.where(or_(Announcement.audience.in_(["all", "students"]),
                        and_(Announcement.audience == "class", Announcement.class_id.in_(mine))))
    return q


def postable_classes(db, user):
    q = select(ClassGroup).where(ClassGroup.status.in_(["open", "running"])).order_by(ClassGroup.title)
    if user.role == "teacher":
        q = q.where(ClassGroup.teacher_id == user.id)
    elif user.role not in ("admin", "secretary"):
        return []
    return db.scalars(q).all()


@router.get("/announcements")
def announcements(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    items = db.scalars(visible_announcements(db, user).limit(100)).all()
    can_post = user.role in ("admin", "secretary", "teacher")
    return render(request, "announcements.html", {"items": items, "can_post": can_post,
                                                  "classes": postable_classes(db, user) if can_post else []})


def create_announcement(db, user, form):
    if user.role not in ("admin", "secretary", "teacher"):
        raise Forbidden()
    title = require_text(form.get("title"), "عنوان اطلاعیه", 160)
    body = opt_text(form.get("body"), 4000)
    audience = form.get("audience", "all")
    class_id = None
    if user.role == "teacher":
        audience = "class"
    if audience not in ("all", "staff", "teachers", "students", "class"):
        raise ValidationError("مخاطب اطلاعیه نامعتبر است.")
    if audience == "class":
        try:
            class_id = int(form.get("class_id") or 0)
        except ValueError:
            class_id = 0
        allowed = {c.id for c in postable_classes(db, user)}
        if class_id not in allowed:
            raise ValidationError("کلاس مخاطب را انتخاب کنید.")
    a = Announcement(title=title, body=body, audience=audience, class_id=class_id, created_by=user.id)
    db.add(a)
    return a


@router.post("/announcements")
async def announcement_create(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    form = await read_form(request)
    a = create_announcement(db, user, form)
    audit(db, request, user, "announcement_create", a.title)
    db.commit()
    flash(request, "اطلاعیه منتشر شد.")
    return redirect("/announcements")


@router.post("/announcements/{aid}/delete")
async def announcement_delete(aid: int, request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    await read_form(request)
    a = db.get(Announcement, aid)
    if not a:
        raise NotFound("اطلاعیه پیدا نشد.")
    if not (user.role == "admin" or a.created_by == user.id):
        raise Forbidden("فقط نویسنده‌ی اطلاعیه یا مدیر می‌تواند آن را حذف کند.")
    db.delete(a)
    audit(db, request, user, "announcement_delete", a.title)
    db.commit()
    flash(request, "اطلاعیه حذف شد.")
    return redirect("/announcements")


@router.get("/manifest.webmanifest")
def manifest():
    b = get_brand()
    return JSONResponse({
        "name": b["name"], "short_name": "آموزشگاه لطف‌اللهی", "lang": "fa", "dir": "rtl",
        "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#FBF5E3", "theme_color": "#2E4A23",
        "icons": [
            {"src": "/static/img/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/img/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/img/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }, media_type="application/manifest+json")


# ---------- اپ اندروید ----------
def apk_info():
    p = settings.apk_path
    if not p.exists():
        return None
    info = {"size": p.stat().st_size}
    meta = p.with_name(p.name + ".json")
    try:
        info.update(json.loads(meta.read_text(encoding="utf-8")))
    except Exception:
        pass
    return info


def in_app(request: Request):
    return "LotfolahiArtApp" in request.headers.get("user-agent", "")


@router.get("/app")
def app_page(request: Request, user=Depends(get_optional_user)):
    return render(request, "app_download.html", {"apk": apk_info(), "in_app": in_app(request)})


@router.get("/app/lotfolahi-art.apk")
def app_download():
    if not settings.apk_path.exists():
        raise NotFound("فایل اپ اندروید هنوز ساخته نشده است.")
    return FileResponse(settings.apk_path, filename="lotfolahi-art.apk",
                        media_type="application/vnd.android.package-archive")
