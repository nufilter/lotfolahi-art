"""پنل دفتر آموزشگاه (مدیر و منشی): هنرجویان، درس‌ها، کلاس‌ها، ثبت‌نام، مالی، پیامک."""
from datetime import date, datetime, timedelta

import jdatetime
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..db import get_db
from ..models import (Student, User, Course, ClassGroup, Enrollment, Payment, SmsLog, Evaluation, Attendance,
                      ClassSession)
from ..security import require_roles, read_form, flash, audit, NotFound, Forbidden, hash_password, random_password
from ..services.sms import send_sms
from ..utils import (ValidationError, require_text, opt_text, normalize_phone, parse_int, parse_jdate, parse_time,
                     validate_national_code, money, fa, jdate_only, to_en_digits)
from ..web import render, redirect, get_brand
from . import shared

router = APIRouter(prefix="/office")
staff = require_roles("admin", "secretary")
admin_only = require_roles("admin")  # بخش مالی فقط برای مدیر


def _int(v, default=0):
    try:
        return int(to_en_digits(v or "").strip())
    except ValueError:
        return default


# ================= داشبورد =================
@router.get("")
def dashboard(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    if user.role == "admin":
        return redirect("/admin")
    from .calendar import today_reminders
    ctx = dashboard_context(db, finance=False)
    ctx["today_rem"] = today_reminders(db, user)
    return render(request, "office/dashboard.html", ctx)


def dashboard_context(db, finance=True):
    today = date.today()
    jt = jdatetime.date.today()
    month_start = jdatetime.date(jt.year, jt.month, 1).togregorian()
    start_dt = datetime.combine(today, datetime.min.time())
    ctx = {
        "finance": finance,
        "students_count": db.scalar(select(func.count()).select_from(Student).where(Student.status == "active")),
        "classes_count": db.scalar(select(func.count()).select_from(ClassGroup)
                                   .where(ClassGroup.status.in_(["open", "running"]))),
        "today_classes": shared.todays_classes(db),
        "demo_count": db.scalar(select(func.count()).select_from(Student).where(Student.is_demo.is_(True))),
    }
    if finance:
        ctx.update({
            "today_income": shared.total_paid(db, start_dt, start_dt + timedelta(days=1)),
            "month_income": shared.total_paid(db, datetime.combine(month_start, datetime.min.time())),
            "debts": shared.outstanding_enrollments(db),
            "recent_payments": db.scalars(select(Payment).options(
                selectinload(Payment.enrollment).selectinload(Enrollment.student),
                selectinload(Payment.enrollment).selectinload(Enrollment.klass))
                .order_by(Payment.paid_at.desc(), Payment.id.desc()).limit(6)).all(),
        })
    else:
        ctx["new_students"] = db.scalars(select(Student).order_by(Student.created_at.desc()).limit(6)).all()
    return ctx


@router.get("/more")
def more(request: Request, user=Depends(staff)):
    if user.role == "admin":
        return redirect("/admin/more")
    return render(request, "more.html", {})


# ================= هنرجویان =================
@router.get("/students")
def students(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    q_text = request.query_params.get("q", "")
    status = request.query_params.get("status", "")
    q = shared.student_search(db, q_text)
    if status in ("active", "inactive"):
        q = q.where(Student.status == status)
    items, pg = shared.paginate(db, q, _int(request.query_params.get("page"), 1))
    return render(request, "office/students.html", {"items": items, "pg": pg, "q": q_text, "status": status})


def _student_from_form(form, s: Student | None = None):
    s = s or Student()
    s.first_name = require_text(form.get("first_name"), "نام", 60)
    s.last_name = require_text(form.get("last_name"), "نام خانوادگی", 60)
    s.phone = normalize_phone(form.get("phone"))
    s.guardian_name = opt_text(form.get("guardian_name"), 120)
    s.guardian_phone = normalize_phone(form.get("guardian_phone"), "شماره ولی", required=False)
    s.birth_date = parse_jdate(form.get("birth_date"), "تاریخ تولد")
    s.national_code = validate_national_code(form.get("national_code"))
    s.address = opt_text(form.get("address"), 300)
    s.notes = opt_text(form.get("notes"), 2000)
    return s


@router.get("/students/new")
def student_new(request: Request, user=Depends(staff)):
    return render(request, "office/student_form.html", {"s": None, "form": {}})


@router.post("/students/new")
async def student_create(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    form = await read_form(request)
    try:
        s = _student_from_form(form)
    except ValidationError as e:
        return render(request, "office/student_form.html", {"s": None, "form": form, "error": str(e)}, 422)
    dup = db.scalar(select(Student).where(Student.phone == s.phone, Student.first_name == s.first_name,
                                          Student.last_name == s.last_name))
    if dup:
        return render(request, "office/student_form.html",
                      {"s": None, "form": form, "error": "هنرجویی با همین نام و شماره قبلاً ثبت شده است."}, 409)
    db.add(s)
    db.flush()
    audit(db, request, user, "student_create", s.full_name)
    msg = f"هنرجو «{s.full_name}» ثبت شد."
    if form.get("create_account") == "1":
        pw = _make_student_account(db, s)
        msg += f" حساب ورود ساخته شد — نام کاربری: {s.user.username} | رمز موقت: {pw}"
    db.commit()
    flash(request, msg, "secret" if "رمز" in msg else "success")
    return redirect(f"/office/students/{s.id}")


def _make_student_account(db, s: Student):
    username = s.phone
    if db.scalar(select(User).where(User.username == username)):
        username = f"{s.phone}-{s.id}"
    pw = random_password()
    u = User(username=username, password_hash=hash_password(pw), full_name=s.full_name, phone=s.phone,
             role="student", must_change_password=True, is_demo=s.is_demo)
    db.add(u)
    db.flush()
    s.user_id = u.id
    db.flush()
    db.refresh(s)
    return pw


def _get_student(db, sid) -> Student:
    s = db.get(Student, sid)
    if not s:
        raise NotFound("هنرجو پیدا نشد.")
    return s


@router.get("/students/{sid}")
def student_detail(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    s = _get_student(db, sid)
    ens = db.scalars(select(Enrollment).options(selectinload(Enrollment.klass).selectinload(ClassGroup.course),
                                                selectinload(Enrollment.payments))
                     .where(Enrollment.student_id == s.id).order_by(Enrollment.enrolled_at.desc())).all()
    att = {}
    for e in ens:
        att[e.class_id] = shared.attendance_summary(db, e.class_id).get(s.id, {})
    evals = db.scalars(select(Evaluation).options(selectinload(Evaluation.klass))
                       .where(Evaluation.student_id == s.id).order_by(Evaluation.created_at.desc())).all()
    open_classes = db.scalars(select(ClassGroup).where(ClassGroup.status.in_(["open", "running"]))
                              .order_by(ClassGroup.title)).all()
    enrolled_ids = {e.class_id for e in ens}
    return render(request, "office/student_detail.html", {
        "s": s, "ens": ens, "att": att, "evals": evals,
        "ledger": shared.student_ledger(db, s.id) if user.role == "admin" else None,
        "record": __import__("app.services.records", fromlist=["x"]).student_record(db, s.id, 40),
        "open_classes": [k for k in open_classes if k.id not in enrolled_ids],
        "total_balance": sum(e.balance for e in ens if e.status != "withdrawn")})


@router.get("/students/{sid}/edit")
def student_edit(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    s = _get_student(db, sid)
    return render(request, "office/student_form.html", {"s": s, "form": {}})


@router.post("/students/{sid}/edit")
async def student_update(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    s = _get_student(db, sid)
    form = await read_form(request)
    try:
        _student_from_form(form, s)
    except ValidationError as e:
        db.rollback()
        return render(request, "office/student_form.html", {"s": s, "form": form, "error": str(e)}, 422)
    if s.user:
        s.user.full_name = s.full_name
        s.user.phone = s.phone
    audit(db, request, user, "student_update", s.full_name)
    db.commit()
    flash(request, "اطلاعات هنرجو به‌روزرسانی شد.")
    return redirect(f"/office/students/{s.id}")


@router.post("/students/{sid}/status")
async def student_status(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    await read_form(request)
    s = _get_student(db, sid)
    s.status = "inactive" if s.status == "active" else "active"
    if s.user:
        s.user.is_active = s.status == "active"
        s.user.session_version += 1
    audit(db, request, user, "student_status", f"{s.full_name} → {s.status}")
    db.commit()
    flash(request, "وضعیت هنرجو تغییر کرد.")
    return redirect(f"/office/students/{s.id}")


@router.post("/students/{sid}/account")
async def student_account(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    form = await read_form(request)
    s = _get_student(db, sid)
    if s.user:
        pw = random_password()
        s.user.password_hash = hash_password(pw)
        s.user.must_change_password = True
        s.user.session_version += 1
        action = "رمز جدید ساخته شد"
    else:
        pw = _make_student_account(db, s)
        action = "حساب ورود ساخته شد"
    text = f"{action} — نام کاربری: {s.user.username} | رمز موقت: {pw}"
    if form.get("send_sms") == "1":
        log = send_sms(db, s.phone, f"{get_brand()['short']}\nورود به سامانه: {settings.BASE_URL}\n"
                                    f"نام کاربری: {s.user.username}\nرمز موقت: {pw}", user)
        text += " | پیامک: " + {"sent": "ارسال شد", "failed": "ارسال نشد", "disabled": "پیکربندی نشده"}[log.status]
    audit(db, request, user, "student_account", s.full_name)
    db.commit()
    flash(request, text, "secret")
    return redirect(f"/office/students/{s.id}")


@router.post("/students/{sid}/delete")
async def student_delete(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    await read_form(request)
    if user.role != "admin":
        raise Forbidden("فقط مدیر می‌تواند هنرجو را حذف کند.")
    s = _get_student(db, sid)
    has_pay = db.scalar(select(func.count()).select_from(Payment).join(Enrollment)
                        .where(Enrollment.student_id == s.id))
    if has_pay:
        raise ValidationError("برای این هنرجو پرداخت ثبت شده و حذف او سوابق مالی را از بین می‌برد. "
                              "به‌جای حذف، وضعیت او را «غیرفعال» کنید.")
    name = s.full_name
    if s.user:
        db.delete(s.user)
    db.query(Evaluation).filter(Evaluation.student_id == s.id).delete()
    db.query(Attendance).filter(Attendance.student_id == s.id).delete()
    db.delete(s)
    audit(db, request, user, "student_delete", name)
    db.commit()
    flash(request, f"هنرجو «{name}» حذف شد.")
    return redirect("/office/students")


# ================= درس‌ها =================
@router.get("/courses")
def courses(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    items = db.scalars(select(Course).order_by(Course.is_active.desc(), Course.title)).all()
    return render(request, "office/courses.html", {"items": items})


def _course_from_form(form, c=None, can_fee=True):
    c = c or Course()
    c.title = require_text(form.get("title"), "عنوان درس", 120)
    c.category = opt_text(form.get("category"), 60)
    c.level = opt_text(form.get("level"), 40)
    c.description = opt_text(form.get("description"), 3000)
    if can_fee:
        c.default_fee = parse_int(form.get("default_fee"), "شهریه پیش‌فرض", 0, 10**11)
    c.default_sessions = parse_int(form.get("default_sessions"), "تعداد جلسات", 1, 500, default=8)
    c.is_active = form.get("is_active", "1") == "1"
    return c


@router.get("/courses/new")
def course_new(request: Request, user=Depends(staff)):
    return render(request, "office/course_form.html", {"c": None, "form": {}})


@router.post("/courses/new")
async def course_create(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    form = await read_form(request)
    try:
        c = _course_from_form(form, can_fee=user.role == "admin")
    except ValidationError as e:
        return render(request, "office/course_form.html", {"c": None, "form": form, "error": str(e)}, 422)
    db.add(c)
    audit(db, request, user, "course_create", c.title)
    db.commit()
    flash(request, f"درس «{c.title}» ثبت شد.")
    return redirect("/office/courses")


@router.get("/courses/{cid}/edit")
def course_edit(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    c = db.get(Course, cid) or _raise(NotFound("درس پیدا نشد."))
    return render(request, "office/course_form.html", {"c": c, "form": {}})


@router.post("/courses/{cid}/edit")
async def course_update(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    c = db.get(Course, cid) or _raise(NotFound("درس پیدا نشد."))
    form = await read_form(request)
    try:
        _course_from_form(form, c, can_fee=user.role == "admin")
    except ValidationError as e:
        db.rollback()
        return render(request, "office/course_form.html", {"c": c, "form": form, "error": str(e)}, 422)
    audit(db, request, user, "course_update", c.title)
    db.commit()
    flash(request, "درس به‌روزرسانی شد.")
    return redirect("/office/courses")


def _raise(exc):
    raise exc


# ================= کلاس‌ها =================
@router.get("/classes")
def classes(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    status = request.query_params.get("status", "current")
    q = select(ClassGroup).options(selectinload(ClassGroup.course), selectinload(ClassGroup.teacher),
                                   selectinload(ClassGroup.enrollments)).order_by(ClassGroup.created_at.desc())
    if status == "current":
        q = q.where(ClassGroup.status.in_(["open", "running"]))
    elif status in ("finished", "canceled"):
        q = q.where(ClassGroup.status == status)
    items = db.scalars(q).all()
    return render(request, "office/classes.html", {"items": items, "status": status})


def _class_form_ctx(db, k=None, form=None, error=None):
    return {"k": k, "form": form or {}, "error": error,
            "courses": db.scalars(select(Course).where(Course.is_active.is_(True)).order_by(Course.title)).all(),
            "teachers": db.scalars(select(User).where(User.role == "teacher", User.is_active.is_(True))
                                   .order_by(User.full_name)).all()}


def _class_from_form(db, form, k=None, can_fee=True):
    is_new = k is None
    k = k or ClassGroup()
    course = db.get(Course, _int(form.get("course_id")))
    if not course:
        raise ValidationError("درس را انتخاب کنید.")
    k.course_id = course.id
    tid = _int(form.get("teacher_id"))
    if tid:
        t = db.get(User, tid)
        if not t or t.role != "teacher":
            raise ValidationError("استاد انتخاب‌شده معتبر نیست.")
        k.teacher_id = tid
    else:
        k.teacher_id = None
    k.title = opt_text(form.get("title"), 160) or course.title
    days = form.getlist("weekdays") if hasattr(form, "getlist") else form.get("weekdays", [])
    days = sorted({d for d in days if d in "0123456"}, key=int)
    k.weekdays = ",".join(days)
    k.start_time = parse_time(form.get("start_time"), "ساعت شروع")
    k.end_time = parse_time(form.get("end_time"), "ساعت پایان")
    if k.start_time and k.end_time and k.end_time <= k.start_time:
        raise ValidationError("ساعت پایان باید بعد از ساعت شروع باشد.")
    k.start_date = parse_jdate(form.get("start_date"), "تاریخ شروع")
    k.end_date = parse_jdate(form.get("end_date"), "تاریخ پایان")
    if k.start_date and k.end_date and k.end_date < k.start_date:
        raise ValidationError("تاریخ پایان نمی‌تواند قبل از تاریخ شروع باشد.")
    k.capacity = parse_int(form.get("capacity"), "ظرفیت", 1, 500, default=10)
    if can_fee:
        k.fee = parse_int(form.get("fee"), "شهریه", 0, 10**11, default=course.default_fee)
    elif is_new:
        k.fee = course.default_fee
    k.sessions_count = parse_int(form.get("sessions_count"), "تعداد جلسات", 1, 500, default=course.default_sessions)
    k.room = opt_text(form.get("room"), 60)
    st = form.get("status", "open")
    k.status = st if st in ("open", "running", "finished", "canceled") else "open"
    return k


@router.get("/classes/new")
def class_new(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    return render(request, "office/class_form.html", _class_form_ctx(db))


@router.post("/classes/new")
async def class_create(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    form = await read_form(request)
    try:
        k = _class_from_form(db, form, can_fee=user.role == "admin")
    except ValidationError as e:
        return render(request, "office/class_form.html", _class_form_ctx(db, None, form, str(e)), 422)
    db.add(k)
    db.flush()
    audit(db, request, user, "class_create", k.title)
    db.commit()
    flash(request, f"کلاس «{k.title}» ساخته شد.")
    return redirect(f"/office/classes/{k.id}")


@router.get("/classes/{cid}")
def class_detail(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    k = shared.get_class(db, cid, user)
    roster = shared.class_roster(db, k, include_withdrawn=True)
    active_ids = {e.student_id for e in roster}
    return render(request, "office/class_detail.html", {
        "k": k, "roster": roster, "att": shared.attendance_summary(db, k.id),
        "sessions": list(reversed(k.sessions))[:20], "evals": shared.class_evaluations(db, k)[:20],
        "active_count": sum(1 for e in roster if e.status == "active"),
        "candidates": [s for s in db.scalars(select(Student).where(Student.status == "active")
                                             .order_by(Student.last_name, Student.first_name)).all()
                       if s.id not in active_ids]})


@router.get("/classes/{cid}/edit")
def class_edit(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    k = shared.get_class(db, cid, user)
    return render(request, "office/class_form.html", _class_form_ctx(db, k))


@router.post("/classes/{cid}/edit")
async def class_update(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    k = shared.get_class(db, cid, user)
    form = await read_form(request)
    try:
        _class_from_form(db, form, k, can_fee=user.role == "admin")
    except ValidationError as e:
        db.rollback()
        return render(request, "office/class_form.html", _class_form_ctx(db, k, form, str(e)), 422)
    audit(db, request, user, "class_update", k.title)
    db.commit()
    flash(request, "کلاس به‌روزرسانی شد.")
    return redirect(f"/office/classes/{k.id}")


@router.post("/classes/{cid}/enroll")
async def class_enroll(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    k = shared.get_class(db, cid, user)
    form = await read_form(request)
    return _do_enroll(db, request, user, k, form)


@router.post("/enroll")
async def enroll_any(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    form = await read_form(request)
    k = db.get(ClassGroup, _int(form.get("class_id")))
    if not k:
        raise ValidationError("کلاس را انتخاب کنید.")
    return _do_enroll(db, request, user, k, form)


def enroll_student(db, user, k, student_id, form):
    s = db.get(Student, _int(student_id))
    if not s:
        raise ValidationError("هنرجو را انتخاب کنید.")
    if k.status in ("finished", "canceled"):
        raise ValidationError("ثبت‌نام در کلاس پایان‌یافته یا لغوشده ممکن نیست.")
    existing = db.scalar(select(Enrollment).where(Enrollment.class_id == k.id, Enrollment.student_id == s.id))
    if existing and existing.status == "active":
        raise ValidationError("این هنرجو قبلاً در این کلاس ثبت‌نام شده است.")
    active = sum(1 for e in k.enrollments if e.status == "active")
    if active >= k.capacity:
        raise ValidationError(f"ظرفیت این کلاس ({fa(k.capacity)} نفر) تکمیل است.")
    if user.role == "admin":
        discount = parse_int(form.get("discount"), "تخفیف", 0, 10**11)
        fee = parse_int(form.get("fee"), "شهریه", 0, 10**11, default=k.fee)
    else:
        discount, fee = 0, k.fee
    if discount > fee:
        raise ValidationError("تخفیف نمی‌تواند بیشتر از شهریه باشد.")
    if existing:
        existing.status, existing.fee, existing.discount = "active", fee, discount
    else:
        db.add(Enrollment(student_id=s.id, class_id=k.id, fee=fee, discount=discount,
                          note=opt_text(form.get("note"), 300), is_demo=s.is_demo and k.is_demo))
    return s


def _do_enroll(db, request, user, k, form):
    back = form.get("back") or f"/office/classes/{k.id}"
    if not back.startswith("/office/"):
        back = f"/office/classes/{k.id}"
    s = enroll_student(db, user, k, form.get("student_id"), form)
    audit(db, request, user, "enroll", f"{s.full_name} → {k.title}")
    db.commit()
    flash(request, f"«{s.full_name}» در کلاس «{k.title}» ثبت‌نام شد.")
    return redirect(back)


@router.post("/enrollments/{eid}/update")
async def enrollment_update(eid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    e = db.get(Enrollment, eid) or _raise(NotFound("ثبت‌نام پیدا نشد."))
    form = await read_form(request)
    if user.role == "admin":
        e.fee = parse_int(form.get("fee"), "شهریه", 0, 10**11, default=e.fee)
        e.discount = parse_int(form.get("discount"), "تخفیف", 0, 10**11, default=e.discount)
    if e.discount > e.fee:
        raise ValidationError("تخفیف نمی‌تواند بیشتر از شهریه باشد.")
    st = form.get("status", e.status)
    if st in ("active", "withdrawn", "completed"):
        if st == "active" and e.status != "active":
            k = e.klass
            if sum(1 for x in k.enrollments if x.status == "active") >= k.capacity:
                raise ValidationError("ظرفیت کلاس تکمیل است.")
        e.status = st
    e.note = opt_text(form.get("note"), 300)
    audit(db, request, user, "enrollment_update", f"#{e.id}")
    db.commit()
    flash(request, "ثبت‌نام به‌روزرسانی شد.")
    return redirect(f"/office/students/{e.student_id}")


@router.get("/classes/{cid}/attendance")
def class_attendance(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    k = shared.get_class(db, cid, user)
    day = parse_jdate(request.query_params.get("date"), "تاریخ") or date.today()
    ctx = shared.attendance_context(db, k, day)
    ctx["base"] = f"/office/classes/{k.id}"
    return render(request, "attendance.html", ctx)


@router.post("/classes/{cid}/attendance")
async def class_attendance_save(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    k = shared.get_class(db, cid, user)
    form = await read_form(request)
    shared.save_attendance(db, request, user, k, form)
    return redirect(f"/office/classes/{k.id}")


# ================= مالی =================
@router.get("/payments")
def payments(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    since = parse_jdate(request.query_params.get("from"), "از تاریخ")
    until = parse_jdate(request.query_params.get("to"), "تا تاریخ")
    method = request.query_params.get("method", "")
    q = select(Payment).options(selectinload(Payment.enrollment).selectinload(Enrollment.student),
                                selectinload(Payment.enrollment).selectinload(Enrollment.klass),
                                selectinload(Payment.recorder)) \
        .order_by(Payment.paid_at.desc(), Payment.id.desc())
    tq = select(func.coalesce(func.sum(Payment.amount), 0))
    if since:
        q = q.where(Payment.paid_at >= datetime.combine(since, datetime.min.time()))
        tq = tq.where(Payment.paid_at >= datetime.combine(since, datetime.min.time()))
    if until:
        q = q.where(Payment.paid_at < datetime.combine(until + timedelta(days=1), datetime.min.time()))
        tq = tq.where(Payment.paid_at < datetime.combine(until + timedelta(days=1), datetime.min.time()))
    if method:
        q = q.where(Payment.method == method)
        tq = tq.where(Payment.method == method)
    items, pg = shared.paginate(db, q, _int(request.query_params.get("page"), 1))
    return render(request, "office/payments.html", {
        "items": items, "pg": pg, "sum": db.scalar(tq), "method": method,
        "f_from": request.query_params.get("from", ""), "f_to": request.query_params.get("to", "")})


@router.get("/debts")
def debts(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    items = shared.outstanding_enrollments(db)
    return render(request, "office/debts.html", {"items": items, "total": sum(e.balance for e in items)})


@router.get("/enrollments/{eid}/pay")
def payment_new(eid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    e = db.get(Enrollment, eid) or _raise(NotFound("ثبت‌نام پیدا نشد."))
    return render(request, "office/payment_form.html", {"e": e, "form": {}})


@router.post("/enrollments/{eid}/pay")
async def payment_create(eid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    e = db.get(Enrollment, eid) or _raise(NotFound("ثبت‌نام پیدا نشد."))
    form = await read_form(request)
    try:
        amount = parse_int(form.get("amount"), "مبلغ", 1, 10**11, required=True)
        method = form.get("method", "cash")
        if method not in ("cash", "card", "pos", "transfer"):
            raise ValidationError("روش پرداخت نامعتبر است.")
        day = parse_jdate(form.get("paid_at"), "تاریخ پرداخت") or date.today()
        if day > date.today():
            raise ValidationError("تاریخ پرداخت نمی‌تواند در آینده باشد.")
        if amount > e.balance and form.get("allow_over") != "1":
            raise ValidationError(f"مبلغ واردشده از بدهی ({money(e.balance)} تومان) بیشتر است. "
                                  "اگر عمداً است، گزینه‌ی «پرداخت بیش از بدهی» را تیک بزنید.")
    except ValidationError as ex:
        return render(request, "office/payment_form.html", {"e": e, "form": form, "error": str(ex)}, 422)
    paid_at = datetime.combine(day, datetime.now().time()) if day != date.today() else datetime.now()
    p = Payment(enrollment_id=e.id, amount=amount, method=method, paid_at=paid_at,
                reference=opt_text(form.get("reference"), 80), note=opt_text(form.get("note"), 300),
                recorded_by=user.id, is_demo=e.is_demo)
    db.add(p)
    db.flush()
    audit(db, request, user, "payment_create", f"#{p.id} {amount} enrollment={e.id}")
    db.commit()
    flash(request, f"پرداخت {money(amount)} تومان ثبت شد.")
    return redirect(f"/office/payments/{p.id}/receipt")


@router.get("/payments/{pid}/receipt")
def receipt(pid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    p = db.get(Payment, pid) or _raise(NotFound("پرداخت پیدا نشد."))
    return render(request, "receipt.html", {"p": p, "e": p.enrollment})


@router.post("/payments/{pid}/delete")
async def payment_delete(pid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    await read_form(request)
    if user.role != "admin":
        raise Forbidden("فقط مدیر می‌تواند پرداخت را حذف کند.")
    p = db.get(Payment, pid) or _raise(NotFound("پرداخت پیدا نشد."))
    if p.method == "online":
        raise ValidationError("پرداخت‌های درگاه اینترنتی قابل حذف نیستند.")
    sid = p.enrollment.student_id
    audit(db, request, user, "payment_delete", f"#{p.id} {p.amount}")
    db.delete(p)
    db.commit()
    flash(request, "پرداخت حذف شد.", "warning")
    return redirect(f"/office/students/{sid}")


# ================= پیامک =================
@router.get("/sms")
def sms_page(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    logs = db.scalars(select(SmsLog).order_by(SmsLog.created_at.desc()).limit(50)).all()
    cls = db.scalars(select(ClassGroup).where(ClassGroup.status.in_(["open", "running"])).order_by(ClassGroup.title)).all()
    return render(request, "office/sms.html", {"logs": logs, "classes": cls})


@router.post("/sms")
async def sms_send(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    form = await read_form(request)
    text = require_text(form.get("text"), "متن پیامک", 600)
    target = form.get("target", "phone")
    phones = []
    if target == "phone":
        phones = [normalize_phone(form.get("phone"))]
    elif target == "class":
        k = db.get(ClassGroup, _int(form.get("class_id"))) or _raise(ValidationError("کلاس را انتخاب کنید."))
        phones = [e.student.phone for e in shared.class_roster(db, k) if e.status == "active"]
    elif target == "debtors":
        if user.role != "admin":
            raise Forbidden("ارسال به بدهکاران فقط برای مدیر است.")
        phones = list({e.student.phone for e in shared.outstanding_enrollments(db)})
    if not phones:
        raise ValidationError("گیرنده‌ای برای ارسال پیدا نشد.")
    results = [send_sms(db, ph, text, user).status for ph in phones]
    audit(db, request, user, "sms_send", f"{target} x{len(phones)}")
    db.commit()
    sent = results.count("sent")
    if results.count("disabled"):
        flash(request, f"پیامک ارسال نشد: سرویس پیامک پیکربندی نشده است ({fa(len(phones))} مورد فقط ثبت شد).", "warning")
    else:
        flash(request, f"{fa(sent)} پیامک از {fa(len(phones))} ارسال شد.", "success" if sent == len(phones) else "warning")
    return redirect("/office/sms")


@router.post("/enrollments/{eid}/remind")
async def remind(eid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    form = await read_form(request)
    back = form.get("back") or "/office/debts"
    if not back.startswith("/office/") or back.startswith("//"):
        back = "/office/debts"
    e = db.get(Enrollment, eid) or _raise(NotFound("ثبت‌نام پیدا نشد."))
    if e.balance <= 0:
        raise ValidationError("این ثبت‌نام بدهی ندارد.")
    b = get_brand()
    text = (f"{e.student.full_name} عزیز، مانده‌ی شهریه‌ی کلاس «{e.klass.title}» "
            f"{money(e.balance)} تومان است.\n{b['short']}\n{fa(b['phone'])}")
    log = send_sms(db, e.student.phone, text, user)
    audit(db, request, user, "sms_remind", f"enrollment={e.id}")
    db.commit()
    flash(request, {"sent": "یادآوری پیامکی ارسال شد.", "failed": "ارسال پیامک با خطا مواجه شد.",
                    "disabled": "پیامک ارسال نشد: سرویس پیامک پیکربندی نشده است."}[log.status],
          "success" if log.status == "sent" else "warning")
    return redirect(back)


# ================= وضعیت مالی هنرجویان (فقط مدیر) =================
@router.get("/finance")
def finance(request: Request, db: Session = Depends(get_db), user=Depends(admin_only)):
    rows = shared.all_student_balances(db)
    st = request.query_params.get("status", "")
    q = to_en_digits(request.query_params.get("q", "")).strip()
    totals = {"charged": sum(r["charged"] for r in rows), "paid": sum(r["paid"] for r in rows),
              "debt": sum(r["balance"] for r in rows if r["balance"] > 0),
              "credit": -sum(r["balance"] for r in rows if r["balance"] < 0),
              "debtor": sum(1 for r in rows if r["status"] == "debtor"),
              "settled": sum(1 for r in rows if r["status"] == "settled"),
              "creditor": sum(1 for r in rows if r["status"] == "creditor")}
    if st in ("debtor", "settled", "creditor"):
        rows = [r for r in rows if r["status"] == st]
    else:
        rows = [r for r in rows if r["status"] != "none"]
    if q:
        rows = [r for r in rows if q in r["s"].full_name or q in r["s"].phone]
    if st == "debtor" or not st:
        rows.sort(key=lambda r: -r["balance"])
    jt = jdatetime.date.today()
    month_start = jdatetime.date(jt.year, jt.month, 1).togregorian()
    return render(request, "office/finance.html", {
        "rows": rows, "totals": totals, "status": st, "q": q,
        "month_income": shared.total_paid(db, datetime.combine(month_start, datetime.min.time()))})
