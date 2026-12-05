"""پنل مدیر اصلی: کاربران، گزارش‌ها، تنظیمات، پشتیبان‌گیری، داده‌ی آزمایشی."""
from datetime import datetime

import jdatetime
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..db import get_db
from ..models import User, Payment, Enrollment, ClassGroup, Course, AuditLog, Setting, Student
from ..security import (require_roles, read_form, flash, audit, NotFound, hash_password, random_password,
                        password_problem)
from ..services import backup as backup_svc
from ..utils import ValidationError, require_text, opt_text, normalize_phone, to_en_digits, MONTHS, fa
from ..web import render, redirect, load_brand_overrides
from .. import demo
from . import shared
from .office import dashboard_context

router = APIRouter(prefix="/admin")
admin_only = require_roles("admin")


@router.get("")
def dashboard(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    ctx = dashboard_context(db)
    ctx["teachers_count"] = db.scalar(select(func.count()).select_from(User)
                                      .where(User.role == "teacher", User.is_active.is_(True)))
    ctx["chart"] = monthly_income(db, 6)
    from .calendar import today_reminders
    ctx["today_rem"] = today_reminders(db, user)
    return render(request, "admin/dashboard.html", ctx)


@router.get("/more")
def more(request: Request, user=Depends(admin_only)):
    return render(request, "more.html", {})


# ================= کاربران =================
STAFF_ROLES = {"admin": "مدیر", "secretary": "منشی", "teacher": "استاد"}


@router.get("/users")
def users(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    role = request.query_params.get("role", "")
    q = select(User).where(User.role.in_(list(STAFF_ROLES))).order_by(User.role, User.full_name)
    if role in STAFF_ROLES:
        q = q.where(User.role == role)
    return render(request, "admin/users.html", {"items": db.scalars(q).all(), "role": role})


@router.get("/users/new")
def user_new(request: Request, user=Depends(admin_only)):
    return render(request, "admin/user_form.html", {"u": None, "form": {"role": request.query_params.get("role", "teacher")}})


def _username(v):
    v = to_en_digits(v or "").strip().lower()
    import re
    if not re.fullmatch(r"[a-z0-9_.\-]{3,40}", v):
        raise ValidationError("نام کاربری باید ۳ تا ۴۰ کاراکتر و فقط شامل حروف انگلیسی، عدد، نقطه، خط تیره یا _ باشد.")
    return v


@router.post("/users/new")
async def user_create(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    form = await read_form(request)
    try:
        role = form.get("role")
        if role not in STAFF_ROLES:
            raise ValidationError("نقش کاربر را انتخاب کنید.")
        username = _username(form.get("username"))
        if db.scalar(select(User).where(User.username == username)):
            raise ValidationError("این نام کاربری قبلاً استفاده شده است.")
        full_name = require_text(form.get("full_name"), "نام و نام خانوادگی", 120)
        phone = normalize_phone(form.get("phone"), required=False)
        pw = form.get("password") or random_password()
        prob = password_problem(pw)
        if prob:
            raise ValidationError(prob)
    except ValidationError as e:
        return render(request, "admin/user_form.html", {"u": None, "form": form, "error": str(e)}, 422)
    u = User(username=username, full_name=full_name, phone=phone, role=role, password_hash=hash_password(pw),
             specialty=opt_text(form.get("specialty"), 200), must_change_password=True)
    db.add(u)
    audit(db, request, user, "user_create", f"{username} ({role})")
    db.commit()
    flash(request, f"حساب {STAFF_ROLES[role]} ساخته شد — نام کاربری: {username} | رمز موقت: {pw} "
                   "(در اولین ورود باید رمز را عوض کند)", "secret")
    return redirect("/admin/users")


def _get_user(db, uid):
    u = db.get(User, uid)
    if not u or u.role not in STAFF_ROLES:
        raise NotFound("کاربر پیدا نشد.")
    return u


@router.get("/users/{uid}/edit")
def user_edit(uid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    u = _get_user(db, uid)
    classes = db.scalars(select(ClassGroup).where(ClassGroup.teacher_id == u.id)).all()
    return render(request, "admin/user_form.html", {"u": u, "form": {}, "classes": classes})


@router.post("/users/{uid}/edit")
async def user_update(uid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    u = _get_user(db, uid)
    form = await read_form(request)
    try:
        u.full_name = require_text(form.get("full_name"), "نام و نام خانوادگی", 120)
        u.phone = normalize_phone(form.get("phone"), required=False)
        u.specialty = opt_text(form.get("specialty"), 200)
        role = form.get("role", u.role)
        if role not in STAFF_ROLES:
            raise ValidationError("نقش نامعتبر است.")
        if u.id == user.id and role != "admin":
            raise ValidationError("نمی‌توانید نقش مدیریتی خودتان را بردارید.")
        if role != u.role:
            u.role = role
            u.session_version += 1
    except ValidationError as e:
        db.rollback()
        return render(request, "admin/user_form.html", {"u": u, "form": form, "error": str(e)}, 422)
    audit(db, request, user, "user_update", u.username)
    db.commit()
    flash(request, "اطلاعات کاربر به‌روزرسانی شد.")
    return redirect("/admin/users")


@router.post("/users/{uid}/toggle")
async def user_toggle(uid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    await read_form(request)
    u = _get_user(db, uid)
    if u.id == user.id:
        raise ValidationError("نمی‌توانید حساب خودتان را غیرفعال کنید.")
    if u.role == "admin" and u.is_active:
        others = db.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.is_active.is_(True),
                                                                        User.id != u.id))
        if not others:
            raise ValidationError("دست‌کم یک مدیر فعال باید وجود داشته باشد.")
    u.is_active = not u.is_active
    u.session_version += 1
    audit(db, request, user, "user_toggle", f"{u.username} → {'active' if u.is_active else 'inactive'}")
    db.commit()
    flash(request, "حساب کاربر " + ("فعال شد." if u.is_active else "غیرفعال شد."))
    return redirect("/admin/users")


@router.post("/users/{uid}/reset")
async def user_reset(uid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    await read_form(request)
    u = _get_user(db, uid)
    pw = random_password()
    u.password_hash = hash_password(pw)
    u.must_change_password = True
    u.session_version += 1
    audit(db, request, user, "user_reset_password", u.username)
    db.commit()
    flash(request, f"رمز جدید {u.full_name} — نام کاربری: {u.username} | رمز موقت: {pw}", "secret")
    return redirect("/admin/users")


# ================= گزارش‌ها =================
def monthly_income(db, months=12):
    jt = jdatetime.date.today()
    y, m = jt.year, jt.month
    out = []
    for _ in range(months):
        start = jdatetime.date(y, m, 1).togregorian()
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        end = jdatetime.date(ny, nm, 1).togregorian()
        total = shared.total_paid(db, datetime.combine(start, datetime.min.time()),
                                  datetime.combine(end, datetime.min.time()))
        out.append({"label": f"{MONTHS[m - 1]} {fa(y % 100)}", "total": total})
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    out.reverse()
    peak = max([r["total"] for r in out] + [1])
    for r in out:
        r["pct"] = round(r["total"] * 100 / peak)
    return out


@router.get("/reports")
def reports(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    by_method = db.execute(select(Payment.method, func.sum(Payment.amount), func.count())
                           .group_by(Payment.method)).all()
    by_course = db.execute(select(Course.title, func.coalesce(func.sum(Payment.amount), 0))
                           .join(ClassGroup, ClassGroup.course_id == Course.id)
                           .join(Enrollment, Enrollment.class_id == ClassGroup.id)
                           .join(Payment, Payment.enrollment_id == Enrollment.id)
                           .group_by(Course.title).order_by(func.sum(Payment.amount).desc())).all()
    debts = shared.outstanding_enrollments(db)
    classes = db.scalars(select(ClassGroup).options(selectinload(ClassGroup.enrollments),
                                                    selectinload(ClassGroup.teacher))
                         .where(ClassGroup.status.in_(["open", "running"]))).all()
    return render(request, "admin/reports.html", {
        "months": monthly_income(db, 12), "by_method": by_method, "by_course": by_course,
        "debt_total": sum(e.balance for e in debts), "debt_count": len(debts), "classes": classes,
        "all_time": shared.total_paid(db)})


# ================= تنظیمات =================
BRAND_KEYS = [("name", "نام کامل آموزشگاه"), ("short", "نام کوتاه"), ("name_en", "نام انگلیسی"),
              ("phone", "شماره تماس"), ("address", "آدرس"), ("instagram", "شناسه اینستاگرام"), ("slogan", "شعار")]


@router.get("/settings")
def settings_page(request: Request, user=Depends(admin_only)):
    return render(request, "admin/settings.html", {"keys": BRAND_KEYS, "cfg": settings})


@router.post("/settings")
async def settings_save(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    form = await read_form(request)
    for k, lbl in BRAND_KEYS:
        val = require_text(form.get(k), lbl, 300)
        row = db.get(Setting, f"brand_{k}")
        if row:
            row.value = val
        else:
            db.add(Setting(key=f"brand_{k}", value=val))
    audit(db, request, user, "settings_save")
    db.commit()
    load_brand_overrides(db)
    flash(request, "اطلاعات آموزشگاه ذخیره شد.")
    return redirect("/admin/settings")


# ================= پشتیبان‌گیری =================
@router.get("/backups")
def backups(request: Request, user=Depends(admin_only)):
    files = [{"name": f.name, "size": f.stat().st_size, "time": datetime.fromtimestamp(f.stat().st_mtime)}
             for f in backup_svc.list_backups()]
    return render(request, "admin/backups.html", {"files": files, "keep": settings.BACKUP_KEEP})


@router.post("/backups")
async def backup_create(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    await read_form(request)
    try:
        out = backup_svc.create_backup()
    except Exception as e:
        raise ValidationError(f"پشتیبان‌گیری انجام نشد: {e}")
    audit(db, request, user, "backup_create", out.name)
    db.commit()
    flash(request, f"نسخه‌ی پشتیبان «{out.name}» ساخته شد.")
    return redirect("/admin/backups")


@router.get("/backups/{name}")
def backup_download(name: str, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    for f in backup_svc.list_backups():
        if f.name == name:
            audit(db, request, user, "backup_download", name)
            db.commit()
            return FileResponse(f, filename=name, media_type="application/gzip")
    raise NotFound("فایل پشتیبان پیدا نشد.")


# ================= گزارش فعالیت =================
@router.get("/audit")
def audit_page(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    try:
        page = int(request.query_params.get("page", 1))
    except ValueError:
        page = 1
    q = select(AuditLog).options(selectinload(AuditLog.user)).order_by(AuditLog.created_at.desc())
    items, pg = shared.paginate(db, q, page)
    return render(request, "admin/audit.html", {"items": items, "pg": pg})


# ================= داده‌ی آزمایشی =================
@router.get("/demo")
def demo_page(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    counts = {
        "students": db.scalar(select(func.count()).select_from(Student).where(Student.is_demo.is_(True))),
        "classes": db.scalar(select(func.count()).select_from(ClassGroup).where(ClassGroup.is_demo.is_(True))),
        "users": db.scalar(select(func.count()).select_from(User).where(User.is_demo.is_(True))),
        "payments": db.scalar(select(func.count()).select_from(Payment).where(Payment.is_demo.is_(True))),
    }
    return render(request, "admin/demo.html", {"counts": counts, "has": any(counts.values())})


@router.post("/demo/seed")
async def demo_seed(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    await read_form(request)
    try:
        creds = demo.seed_demo(db)
    except ValueError as e:
        raise ValidationError(str(e))
    audit(db, request, user, "demo_seed")
    db.commit()
    flash(request, "داده‌ی آزمایشی ساخته شد. حساب‌ها: " +
          " | ".join(f"{r}: {u} / {p}" for u, p, r in creds), "secret")
    return redirect("/admin/demo")


@router.post("/demo/purge")
async def demo_purge(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    form = await read_form(request)
    if form.get("confirm") != "حذف":
        raise ValidationError("برای تأیید، کلمه‌ی «حذف» را در کادر بنویسید.")
    c = demo.purge_demo(db)
    audit(db, request, user, "demo_purge", str(c))
    db.commit()
    flash(request, f"داده‌ی آزمایشی پاک شد ({fa(c['students'])} هنرجو، {fa(c['classes'])} کلاس، "
                   f"{fa(c['payments'])} پرداخت، {fa(c['users'])} حساب).")
    return redirect("/admin/demo")


# ================= اتصال‌ها =================
@router.get("/integrations")
def integrations(request: Request, user=Depends(admin_only)):
    return render(request, "admin/integrations.html", {"cfg": settings})


# ================= اپ اندروید =================
@router.get("/app")
def app_status(request: Request, user=Depends(admin_only)):
    from .common import apk_info
    return render(request, "admin/app.html", {"apk": apk_info(), "cfg": settings})
