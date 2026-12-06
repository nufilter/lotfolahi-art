"""API اپ اندروید (JSON، احراز هویت با توکن).

همه‌ی قوانین دسترسی همان قوانین پنل وب است:
- بخش مالی فقط برای مدیر (و هر هنرجو فقط وضعیت مالی خودش)
- استاد فقط کلاس‌ها و هنرجویان خودش
"""
import hashlib
import secrets
from datetime import date, datetime, timedelta

import jdatetime
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..db import get_db
from ..models import (User, Student, Course, ClassGroup, Enrollment, Payment, ApiToken, Announcement,
                      ClassSession, PaymentClaim, Evaluation, AuditLog, StaffReport)
from ..security import (verify_password, hash_password, password_problem, random_password, too_many_attempts,
                        record_attempt, client_ip, Forbidden, NotFound, LoginRequired)
from ..utils import (ValidationError, to_en_digits, fa, money, jdate, jdate_only, jdate_long, jdate_input,
                     weekdays_label, label, parse_jdate, parse_int, opt_text, require_text, normalize_phone,
                     today_jalali, MONTHS, STATUS_LABELS)
from ..web import THEMES, get_brand
from ..services import records
from . import shared, office, calendar as cal, attendance as att, common

router = APIRouter(prefix="/api/v1")
APP_VERSION = 2


# ======================= احراز هویت =======================
def _hash(tok: str):
    return hashlib.sha256(tok.encode()).hexdigest()


class MustChange(Exception):
    pass


ALLOW_WHEN_MUST_CHANGE = ("/api/v1/me", "/api/v1/me/password", "/api/v1/logout")


def api_user(request: Request, db: Session = Depends(get_db)):
    h = request.headers.get("authorization", "")
    if not h.lower().startswith("bearer "):
        raise LoginRequired()
    t = db.scalar(select(ApiToken).where(ApiToken.token_hash == _hash(h[7:].strip())))
    if not t:
        raise LoginRequired()
    u = t.user
    if not u or not u.is_active or t.session_version != u.session_version:
        db.delete(t)
        db.commit()
        raise LoginRequired()
    if not t.last_used_at or datetime.now() - t.last_used_at > timedelta(minutes=10):
        t.last_used_at = datetime.now()
        db.commit()
    if u.must_change_password and request.url.path not in ALLOW_WHEN_MUST_CHANGE:
        raise Forbidden("ابتدا رمز موقت را تغییر دهید.")
    request.state.user = u
    request.state.token = t
    return u


def roles(*rs):
    def dep(user=Depends(api_user)):
        if user.role not in rs:
            raise Forbidden()
        return user
    return dep


staff = roles("admin", "secretary")
admin = roles("admin")


async def body(request: Request):
    ct = request.headers.get("content-type", "")
    if "application/json" in ct:
        try:
            data = await request.json()
        except Exception:
            raise ValidationError("اطلاعات ارسالی نامعتبر است.")
        return data if isinstance(data, dict) else {}
    form = await request.form()
    return form


def _int(v, d=0):
    try:
        return int(to_en_digits(str(v if v is not None else "")).strip())
    except ValueError:
        return d


def audit(db, request, user, action, details=""):
    db.add(AuditLog(user_id=user.id if user else None, action=action + " (app)", details=details[:500],
                    ip=client_ip(request)))


# ======================= تبدیل به JSON =======================
def user_dict(u: User):
    d = {"id": u.id, "name": u.full_name, "username": u.username, "role": u.role, "role_label": u.role_label,
         "phone": u.phone, "theme": u.theme if u.theme in THEMES else "leaf", "must_change": u.must_change_password,
         "is_demo": u.is_demo, "specialty": u.specialty}
    if u.role == "student" and u.student:
        d["student_id"] = u.student.id
    return d


def sched(k: ClassGroup):
    s = weekdays_label(k.weekdays)
    if k.start_time:
        s += " · " + fa(k.start_time) + (("–" + fa(k.end_time)) if k.end_time else "")
    return s


def class_brief(k: ClassGroup, fin=False):
    d = {"id": k.id, "title": k.title, "schedule": sched(k), "room": k.room, "status": k.status,
         "status_label": label("class", k.status), "teacher": k.teacher.full_name if k.teacher else "",
         "teacher_id": k.teacher_id, "capacity": k.capacity, "is_demo": k.is_demo,
         "active_count": sum(1 for e in k.enrollments if e.status == "active"),
         "start_j": jdate_only(k.start_date) if k.start_date else "", "start_time": k.start_time}
    if fin:
        d["fee"] = k.fee
    return d


def student_brief(s: Student):
    return {"id": s.id, "name": s.full_name, "first_name": s.first_name, "phone": s.phone, "status": s.status,
            "is_demo": s.is_demo}


def reminder_dict(r, user):
    who = {"personal": "شخصی", "all": "برای همه", "staff": "برای کارکنان", "students": "برای هنرجویان"}
    return {"id": r.id, "title": r.title, "note": r.note, "time": r.time, "date_j": jdate_only(r.date),
            "date_long": jdate_long(r.date), "scope": r.scope,
            "scope_label": (r.klass.title if r.klass else "کلاس") if r.scope == "class" else who.get(r.scope, ""),
            "mine": r.owner_id == user.id, "owner": r.owner.full_name if r.owner else "",
            "can_delete": r.owner_id == user.id or user.role == "admin"}


def ann_dict(a, user):
    return {"id": a.id, "title": a.title, "body": a.body, "date": jdate(a.created_at),
            "audience": a.klass.title if a.audience == "class" and a.klass else label("audience", a.audience),
            "author": a.author.full_name if a.author else "", "is_demo": a.is_demo,
            "can_delete": user.role == "admin" or a.created_by == user.id}


def ledger_json(led):
    rows = [{"date_j": jdate_only(r["date"]), "desc": r["desc"], "debit": r["debit"], "credit": r["credit"],
             "balance": r["balance"]} for r in led["rows"]]
    return {"rows": rows, "charged": led["charged"], "paid": led["paid"], "balance": led["balance"],
            "status": led["status"], "status_label": shared.FIN_LABEL[led["status"]]}


def record_json(days):
    out = []
    for d in days:
        items = []
        for it in d["items"]:
            x = {k: v for k, v in it.items() if k != "date"}
            items.append(x)
        out.append({"date_j": d["date_j"], "date": jdate_input(d["date"]), "items": items})
    return out


# ======================= ورود / حساب =======================
@router.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
    data = await body(request)
    username = to_en_digits(str(data.get("username", ""))).strip().lower()
    password = str(data.get("password", ""))
    ip = client_ip(request)
    if not username or not password:
        raise ValidationError("نام کاربری و رمز عبور را وارد کنید.")
    if too_many_attempts(db, ip, username):
        raise ValidationError("تعداد تلاش‌های ناموفق زیاد بود. لطفاً ۱۵ دقیقه دیگر دوباره تلاش کنید.")
    u = db.scalar(select(User).where(User.username == username))
    if not u or not verify_password(password, u.password_hash):
        record_attempt(db, ip, username, False)
        raise ValidationError("نام کاربری یا رمز عبور اشتباه است.")
    if not u.is_active:
        record_attempt(db, ip, username, False)
        raise ValidationError("حساب کاربری شما غیرفعال است. با آموزشگاه تماس بگیرید.")
    record_attempt(db, ip, username, True)
    tok = secrets.token_urlsafe(32)
    db.add(ApiToken(user_id=u.id, token_hash=_hash(tok), session_version=u.session_version,
                    device=request.headers.get("user-agent", "")[:120]))
    u.last_login_at = datetime.now()
    audit(db, request, u, "login")
    db.commit()
    return {"token": tok, "user": user_dict(u)}


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    db.delete(request.state.token)
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(db: Session = Depends(get_db), user=Depends(api_user)):
    b = get_brand()
    return {"user": user_dict(user), "brand": b, "today_j": today_jalali(), "today_long": jdate_long(date.today()),
            "themes": {k: {"name": v[0], "bar": v[1], "bg": v[2]} for k, v in THEMES.items()},
            "card": records.get_card(db) if user.role in ("admin", "student") else None,
            "online_payment": settings.payment_enabled, "app_version": APP_VERSION}


@router.post("/me/password")
async def me_password(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    data = await body(request)
    cur, new = str(data.get("current", "")), str(data.get("new", ""))
    if not verify_password(cur, user.password_hash):
        raise ValidationError("رمز عبور فعلی اشتباه است.")
    if new == cur:
        raise ValidationError("رمز جدید باید با رمز فعلی متفاوت باشد.")
    prob = password_problem(new)
    if prob:
        raise ValidationError(prob)
    user.password_hash = hash_password(new)
    user.must_change_password = False
    user.session_version += 1
    request.state.token.session_version = user.session_version  # همین دستگاه وارد بماند
    audit(db, request, user, "password_change")
    db.commit()
    return {"ok": True, "message": "رمز عبور تغییر کرد."}


@router.post("/me/theme")
async def me_theme(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    data = await body(request)
    t = str(data.get("theme", ""))
    if t not in THEMES:
        raise ValidationError("تم نامعتبر است.")
    user.theme = t
    db.commit()
    return {"ok": True, "theme": t}


# ======================= خانه =======================
@router.get("/home")
def home(db: Session = Depends(get_db), user=Depends(api_user)):
    rem = [reminder_dict(r, user) for r in cal.today_reminders(db, user)]
    news = [ann_dict(a, user) for a in db.scalars(common.visible_announcements(db, user).limit(3)).all()]
    out = {"reminders": rem, "news": news, "today_long": jdate_long(date.today())}
    if user.role == "student":
        s = user.student
        if not s:
            raise Forbidden("حساب شما به پرونده‌ی هنرجویی متصل نیست.")
        led = shared.student_ledger(db, s.id)
        ens = [e for e in led["enrollments"] if e.status != "withdrawn"]
        out.update({"student": student_brief(s), "record": record_json(records.student_record(db, s.id, 30)),
                    "classes": [class_brief(e.klass) for e in ens],
                    "finance": {"charged": led["charged"], "paid": led["paid"], "balance": led["balance"],
                                "status": led["status"], "status_label": shared.FIN_LABEL[led["status"]]}})
        return out
    if user.role in ("teacher", "secretary"):
        r = db.scalar(select(StaffReport).where(StaffReport.author_id == user.id, StaffReport.date == date.today()))
        out["report_today"] = r.status if r else ""
    else:
        out["reports_unseen"] = db.scalar(select(func.count()).select_from(StaffReport)
                                          .where(StaffReport.status == "sent"))
    tid = user.id if user.role == "teacher" else None
    out["today_classes"] = [class_brief(k) for k in shared.todays_classes(db, tid)]
    if user.role == "teacher":
        q = select(ClassGroup).options(selectinload(ClassGroup.enrollments), selectinload(ClassGroup.teacher)) \
            .where(ClassGroup.teacher_id == user.id, ClassGroup.status.in_(["open", "running"]))
        out["classes"] = [class_brief(k) for k in db.scalars(q).all()]
        return out
    out["stats"] = {
        "students": db.scalar(select(func.count()).select_from(Student).where(Student.status == "active")),
        "classes": db.scalar(select(func.count()).select_from(ClassGroup)
                             .where(ClassGroup.status.in_(["open", "running"]))),
        "demo": db.scalar(select(func.count()).select_from(Student).where(Student.is_demo.is_(True)))}
    if user.role == "admin":
        jt = jdatetime.date.today()
        ms = datetime.combine(jdatetime.date(jt.year, jt.month, 1).togregorian(), datetime.min.time())
        st = datetime.combine(date.today(), datetime.min.time())
        debts = shared.outstanding_enrollments(db)
        out["finance"] = {"today": shared.total_paid(db, st, st + timedelta(days=1)),
                          "month": shared.total_paid(db, ms), "debt": sum(e.balance for e in debts),
                          "debtors": len({e.student_id for e in debts}),
                          "pending_claims": db.scalar(select(func.count()).select_from(PaymentClaim)
                                                      .where(PaymentClaim.status == "pending"))}
    return out


# ======================= هنرجویان =======================
@router.get("/students")
def students(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    q = request.query_params.get("q", "")
    if user.role == "teacher":
        ids = records.teacher_student_ids(db, user.id)
        query = shared.student_search(db, q).where(Student.id.in_(list(ids) or [-1]))
    elif user.role in ("admin", "secretary"):
        query = shared.student_search(db, q)
        st = request.query_params.get("status", "")
        if st in ("active", "inactive"):
            query = query.where(Student.status == st)
    else:
        raise Forbidden()
    items = db.scalars(query.limit(300)).all()
    return {"items": [student_brief(s) for s in items]}


def _student_input(data):
    d = {k: (str(v) if v is not None else "") for k, v in dict(data).items()}
    return d


@router.post("/students")
async def student_create(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    data = _student_input(await body(request))
    s = office._student_from_form(data)
    dup = db.scalar(select(Student).where(Student.phone == s.phone, Student.first_name == s.first_name,
                                          Student.last_name == s.last_name))
    if dup:
        raise ValidationError("هنرجویی با همین نام و شماره قبلاً ثبت شده است.")
    db.add(s)
    db.flush()
    out = {"id": s.id}
    if data.get("create_account") in ("1", "true", "True"):
        pw = office._make_student_account(db, s)
        out["account"] = {"username": s.user.username, "password": pw}
    audit(db, request, user, "student_create", s.full_name)
    db.commit()
    return out


def _get_student(db, sid):
    s = db.get(Student, sid)
    if not s:
        raise NotFound("هنرجو پیدا نشد.")
    return s


@router.get("/students/{sid}")
def student_detail(sid: int, db: Session = Depends(get_db), user=Depends(api_user)):
    s = _get_student(db, sid)
    if not records.can_view_record(db, user, s.id) or user.role == "student":
        raise Forbidden()
    is_admin = user.role == "admin"
    ens = db.scalars(select(Enrollment).options(selectinload(Enrollment.klass).selectinload(ClassGroup.teacher),
                                                selectinload(Enrollment.klass).selectinload(ClassGroup.enrollments),
                                                selectinload(Enrollment.payments))
                     .where(Enrollment.student_id == s.id).order_by(Enrollment.enrolled_at.desc())).all()
    if user.role == "teacher":
        ens = [e for e in ens if e.klass.teacher_id == user.id]
    en_list = []
    for e in ens:
        x = {"id": e.id, "class": class_brief(e.klass), "status": e.status, "status_label": label("enroll", e.status),
             "note": e.note, "att": shared.attendance_summary(db, e.class_id).get(s.id, {})}
        if is_admin:
            x.update({"fee": e.fee, "discount": e.discount, "paid": e.paid, "balance": e.balance,
                      "payments": [{"id": p.id, "amount": p.amount, "method": label("method", p.method),
                                    "date_j": jdate_only(p.paid_at), "reference": p.reference,
                                    "online": p.method == "online"} for p in
                                   sorted(e.payments, key=lambda p: p.paid_at, reverse=True)]})
        en_list.append(x)
    out = {"student": student_brief(s), "enrollments": en_list,
           "record": record_json(records.student_record(db, s.id, 40)),
           "can_note": user.role in ("admin", "teacher")}
    if user.role in ("admin", "secretary"):
        out["info"] = {"guardian_name": s.guardian_name, "guardian_phone": s.guardian_phone,
                       "birth_date": jdate_input(s.birth_date) if s.birth_date else "",
                       "national_code": s.national_code, "address": s.address, "notes": s.notes,
                       "first_name": s.first_name, "last_name": s.last_name, "phone": s.phone,
                       "account": s.user.username if s.user else "",
                       "account_pending": bool(s.user and s.user.must_change_password)}
        enrolled = {e.class_id for e in ens if e.status == "active"}
        out["open_classes"] = [class_brief(k, is_admin) for k in db.scalars(
            select(ClassGroup).options(selectinload(ClassGroup.enrollments), selectinload(ClassGroup.teacher))
            .where(ClassGroup.status.in_(["open", "running"])).order_by(ClassGroup.title)).all()
            if k.id not in enrolled]
    if user.role == "teacher":
        out["note_classes"] = [{"id": e.class_id, "title": e.klass.title} for e in ens if e.status == "active"]
    if is_admin:
        out["ledger"] = ledger_json(shared.student_ledger(db, s.id))
    return out


@router.post("/students/{sid}")
async def student_update(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    s = _get_student(db, sid)
    data = _student_input(await body(request))
    try:
        office._student_from_form(data, s)
    except ValidationError:
        db.rollback()
        raise
    if s.user:
        s.user.full_name, s.user.phone = s.full_name, s.phone
    audit(db, request, user, "student_update", s.full_name)
    db.commit()
    return {"ok": True}


@router.post("/students/{sid}/status")
def student_status(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    s = _get_student(db, sid)
    s.status = "inactive" if s.status == "active" else "active"
    if s.user:
        s.user.is_active = s.status == "active"
        s.user.session_version += 1
    audit(db, request, user, "student_status", f"{s.full_name} → {s.status}")
    db.commit()
    return {"ok": True, "status": s.status}


@router.post("/students/{sid}/account")
def student_account(sid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    s = _get_student(db, sid)
    if s.user:
        pw = random_password()
        s.user.password_hash = hash_password(pw)
        s.user.must_change_password = True
        s.user.session_version += 1
    else:
        pw = office._make_student_account(db, s)
    audit(db, request, user, "student_account", s.full_name)
    db.commit()
    b = get_brand()
    return {"username": s.user.username, "password": pw, "phone": s.phone,
            "sms_text": f"{b['short']}\nنام کاربری: {s.user.username}\nرمز موقت: {pw}\n"
                        f"دریافت اپ: {settings.BASE_URL}/app"}


@router.post("/enroll")
async def enroll(request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    data = await body(request)
    k = db.get(ClassGroup, _int(data.get("class_id")))
    if not k:
        raise ValidationError("کلاس را انتخاب کنید.")
    s = office.enroll_student(db, user, k, data.get("student_id"), {kk: str(v) for kk, v in dict(data).items()})
    audit(db, request, user, "enroll", f"{s.full_name} → {k.title}")
    db.commit()
    return {"ok": True, "message": f"«{s.full_name}» در «{k.title}» ثبت‌نام شد."}


@router.post("/enrollments/{eid}")
async def enrollment_update(eid: int, request: Request, db: Session = Depends(get_db), user=Depends(staff)):
    e = db.get(Enrollment, eid)
    if not e:
        raise NotFound("ثبت‌نام پیدا نشد.")
    data = {k: str(v) for k, v in dict(await body(request)).items()}
    if user.role == "admin":
        if "fee" in data:
            e.fee = parse_int(data.get("fee"), "شهریه", 0, 10**11, default=e.fee)
        if "discount" in data:
            e.discount = parse_int(data.get("discount"), "تخفیف", 0, 10**11)
        if e.discount > e.fee:
            raise ValidationError("تخفیف نمی‌تواند بیشتر از شهریه باشد.")
    st = data.get("status", e.status)
    if st in ("active", "withdrawn", "completed"):
        if st == "active" and e.status != "active":
            if sum(1 for x in e.klass.enrollments if x.status == "active") >= e.klass.capacity:
                raise ValidationError("ظرفیت کلاس تکمیل است.")
        e.status = st
    if "note" in data:
        e.note = opt_text(data.get("note"), 300)
    audit(db, request, user, "enrollment_update", f"#{e.id}")
    db.commit()
    return {"ok": True}


# ======================= پرونده آموزشی / نوشته روزانه =======================
@router.post("/notes")
async def note_add(request: Request, db: Session = Depends(get_db), user=Depends(roles("admin", "teacher"))):
    data = await body(request)
    day = parse_jdate(str(data.get("date", "")), "تاریخ") if data.get("date") else date.today()
    sids = data.get("student_ids") or [data.get("student_id")]
    if not isinstance(sids, list):
        sids = [sids]
    sids = [_int(x) for x in sids if _int(x)]
    if not sids:
        raise ValidationError("هنرجو را انتخاب کنید.")
    cid = _int(data.get("class_id")) or None
    for sid in sids:
        records.add_note(db, user, sid, str(data.get("text", "")), day, cid)
    audit(db, request, user, "note_add", f"{len(sids)} هنرجو")
    db.commit()
    return {"ok": True, "message": "نوشته ثبت شد." if len(sids) == 1 else f"نوشته برای {fa(len(sids))} هنرجو ثبت شد."}


@router.delete("/notes/{nid}")
def note_delete(nid: int, db: Session = Depends(get_db), user=Depends(api_user)):
    records.delete_note(db, user, nid)
    db.commit()
    return {"ok": True}


# ======================= درس و کلاس =======================
@router.get("/courses")
def courses(db: Session = Depends(get_db), user=Depends(staff)):
    items = db.scalars(select(Course).order_by(Course.is_active.desc(), Course.title)).all()
    return {"items": [{"id": c.id, "title": c.title, "category": c.category, "level": c.level,
                       "description": c.description, "default_sessions": c.default_sessions,
                       "is_active": c.is_active, "is_demo": c.is_demo,
                       **({"default_fee": c.default_fee} if user.role == "admin" else {})} for c in items]}


@router.post("/courses")
@router.post("/courses/{cid}")
async def course_save(request: Request, cid: int = 0, db: Session = Depends(get_db), user=Depends(staff)):
    data = {k: str(v) for k, v in dict(await body(request)).items()}
    c = db.get(Course, cid) if cid else None
    if cid and not c:
        raise NotFound("درس پیدا نشد.")
    try:
        c = office._course_from_form(data, c, can_fee=user.role == "admin")
    except ValidationError:
        db.rollback()
        raise
    if not cid:
        db.add(c)
    audit(db, request, user, "course_save", c.title)
    db.commit()
    return {"ok": True, "id": c.id}


@router.get("/classes")
def classes(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    st = request.query_params.get("status", "current")
    q = select(ClassGroup).options(selectinload(ClassGroup.enrollments), selectinload(ClassGroup.teacher)) \
        .order_by(ClassGroup.created_at.desc())
    if user.role == "teacher":
        q = q.where(ClassGroup.teacher_id == user.id)
    elif user.role == "student":
        sid = user.student.id if user.student else -1
        q = q.join(Enrollment, Enrollment.class_id == ClassGroup.id).where(Enrollment.student_id == sid,
                                                                           Enrollment.status != "withdrawn")
        st = "all"
    if st == "current":
        q = q.where(ClassGroup.status.in_(["open", "running"]))
    elif st in ("finished", "canceled"):
        q = q.where(ClassGroup.status == st)
    return {"items": [class_brief(k, user.role == "admin") for k in db.scalars(q).unique().all()]}


@router.get("/classes/form")
def class_form_data(db: Session = Depends(get_db), user=Depends(staff)):
    return {"courses": [{"id": c.id, "title": c.title, **({"fee": c.default_fee} if user.role == "admin" else {}),
                         "sessions": c.default_sessions}
                        for c in db.scalars(select(Course).where(Course.is_active.is_(True)).order_by(Course.title))],
            "teachers": [{"id": t.id, "name": t.full_name} for t in db.scalars(
                select(User).where(User.role == "teacher", User.is_active.is_(True)).order_by(User.full_name))],
            "statuses": STATUS_LABELS["class"]}


def _class_access(db, cid, user):
    if user.role == "student":
        sid = user.student.id if user.student else -1
        e = db.scalar(select(Enrollment).where(Enrollment.class_id == cid, Enrollment.student_id == sid))
        if not e:
            raise NotFound("این کلاس در فهرست کلاس‌های شما نیست.")
        return db.get(ClassGroup, cid)
    return shared.get_class(db, cid, user)


@router.get("/classes/{cid}")
def class_detail(cid: int, db: Session = Depends(get_db), user=Depends(api_user)):
    k = _class_access(db, cid, user)
    base = class_brief(k, user.role == "admin")
    base.update({"course": k.course.title, "course_id": k.course_id, "weekdays": k.weekdays, "end_time": k.end_time,
                 "end_j": jdate_only(k.end_date) if k.end_date else "", "start_date": jdate_input(k.start_date),
                 "end_date": jdate_input(k.end_date), "sessions_count": k.sessions_count,
                 "held": sum(1 for s in k.sessions if s.status == "held")})
    if user.role == "student":
        s = user.student
        sess = db.execute(select(ClassSession, shared.Attendance)
                          .outerjoin(shared.Attendance, (shared.Attendance.session_id == ClassSession.id) &
                                     (shared.Attendance.student_id == s.id))
                          .where(ClassSession.class_id == k.id).order_by(ClassSession.date.desc())).all()
        return {"class": base, "sessions": [{"date": jdate_long(se.date), "topic": se.topic,
                                             "status": "canceled" if se.status == "canceled" else (a.status if a else ""),
                                             "label": "لغو" if se.status == "canceled" else
                                             (label("attendance", a.status) if a else "—")} for se, a in sess],
                "evaluations": [{"title": ev.title, "score": ev.score, "comment": ev.comment,
                                 "date_j": jdate_only(ev.created_at)} for ev in db.scalars(
                    select(Evaluation).where(Evaluation.student_id == s.id, Evaluation.class_id == k.id)
                    .order_by(Evaluation.created_at.desc()))]}
    roster = shared.class_roster(db, k, include_withdrawn=user.role != "teacher")
    summ = shared.attendance_summary(db, k.id)
    is_admin = user.role == "admin"
    out = {"class": base,
           "roster": [{"enrollment_id": e.id, "student": student_brief(e.student), "status": e.status,
                       "status_label": label("enroll", e.status), "att": summ.get(e.student_id, {}),
                       **({"balance": e.balance} if is_admin else {})} for e in roster],
           "sessions": [{"date": jdate_input(se.date), "date_long": jdate_long(se.date), "topic": se.topic,
                         "canceled": se.status == "canceled"} for se in list(reversed(k.sessions))[:20]],
           "evaluations": [{"student": ev.student.full_name, "title": ev.title, "score": ev.score,
                            "comment": ev.comment, "date_j": jdate_only(ev.created_at)}
                           for ev in shared.class_evaluations(db, k)[:30]],
           "can_note": user.role in ("admin", "teacher"), "can_manage": user.role in ("admin", "secretary")}
    if user.role in ("admin", "secretary") and k.status in ("open", "running"):
        active_ids = {e.student_id for e in roster if e.status == "active"}
        out["candidates"] = [student_brief(s) for s in db.scalars(
            select(Student).where(Student.status == "active").order_by(Student.last_name, Student.first_name))
            if s.id not in active_ids]
    return out


@router.post("/classes")
@router.post("/classes/{cid}")
async def class_save(request: Request, cid: int = 0, db: Session = Depends(get_db), user=Depends(staff)):
    data = dict(await body(request))
    wd = data.get("weekdays", [])
    if isinstance(wd, str):
        wd = [x for x in wd.split(",") if x]
    form = {k: (str(v) if not isinstance(v, list) else v) for k, v in data.items()}
    form["weekdays"] = [str(x) for x in wd]
    k = shared.get_class(db, cid, user) if cid else None
    try:
        k = office._class_from_form(db, form, k, can_fee=user.role == "admin")
    except ValidationError:
        db.rollback()
        raise
    if not cid:
        db.add(k)
    db.flush()
    audit(db, request, user, "class_save", k.title)
    db.commit()
    return {"ok": True, "id": k.id}


@router.post("/classes/{cid}/evaluations")
async def evaluation_add(cid: int, request: Request, db: Session = Depends(get_db),
                         user=Depends(roles("teacher", "admin"))):
    k = shared.get_class(db, cid, user)
    data = {kk: str(v) for kk, v in dict(await body(request)).items()}
    shared.add_evaluation(db, request, user, k, data)
    return {"ok": True, "message": "ارزشیابی ثبت شد."}


# ======================= حضور و غیاب =======================
@router.get("/attendance")
def attendance_hub(db: Session = Depends(get_db), user=Depends(api_user)):
    if user.role == "student":
        s = user.student
        if not s:
            raise Forbidden()
        ens = db.scalars(select(Enrollment).options(selectinload(Enrollment.klass))
                         .where(Enrollment.student_id == s.id, Enrollment.status != "withdrawn")).all()
        cls = []
        for e in ens:
            c = shared.attendance_summary(db, e.class_id).get(s.id, {})
            cls.append({"class_id": e.class_id, "title": e.klass.title, "counts": c, "rate": att._rate(c)})
        recent = db.execute(select(ClassSession, shared.Attendance)
                            .join(shared.Attendance, (shared.Attendance.session_id == ClassSession.id) &
                                  (shared.Attendance.student_id == s.id))
                            .options(selectinload(ClassSession.klass))
                            .order_by(ClassSession.date.desc()).limit(30)).all()
        return {"classes": cls, "recent": [{"date": jdate_long(se.date), "class": se.klass.title, "topic": se.topic,
                                            "status": "canceled" if se.status == "canceled" else a.status,
                                            "label": "لغو" if se.status == "canceled" else
                                            label("attendance", a.status), "note": a.note} for se, a in recent]}
    q = select(ClassGroup).options(selectinload(ClassGroup.enrollments), selectinload(ClassGroup.teacher),
                                   selectinload(ClassGroup.sessions)) \
        .where(ClassGroup.status.in_(["open", "running"])).order_by(ClassGroup.title)
    if user.role == "teacher":
        q = q.where(ClassGroup.teacher_id == user.id)
    rows = []
    for k in db.scalars(q).all():
        agg = {}
        for c in shared.attendance_summary(db, k.id).values():
            for st, n in c.items():
                agg[st] = agg.get(st, 0) + n
        b = class_brief(k)
        b.update({"rate": att._rate(agg), "absent": agg.get("absent", 0),
                  "held": sum(1 for s in k.sessions if s.status == "held")})
        rows.append(b)
    today = shared.todays_classes(db, user.id if user.role == "teacher" else None)
    return {"today": [class_brief(k) for k in today], "classes": rows}


@router.get("/attendance/{cid}")
def attendance_sheet(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    if user.role == "student":
        raise Forbidden()
    k = shared.get_class(db, cid, user)
    day = parse_jdate(request.query_params.get("date"), "تاریخ") or date.today()
    ctx = shared.attendance_context(db, k, day)
    se = ctx["session"]
    return {"class": class_brief(k), "date": jdate_input(day), "date_long": jdate_long(day),
            "is_class_day": ctx["is_class_day"], "saved": bool(se), "topic": se.topic if se else "",
            "canceled": bool(se and se.status == "canceled"),
            "roster": [{"student_id": e.student_id, "name": e.student.full_name, "is_demo": e.student.is_demo,
                        "status": ctx["marks"][e.student_id].status if e.student_id in ctx["marks"] else "present",
                        "note": ctx["marks"][e.student_id].note if e.student_id in ctx["marks"] else ""}
                       for e in ctx["roster"]]}


@router.post("/attendance/{cid}")
async def attendance_save(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    if user.role == "student":
        raise Forbidden()
    k = shared.get_class(db, cid, user)
    data = await body(request)
    form = {"date": str(data.get("date", "")), "topic": str(data.get("topic", "")),
            "canceled": "1" if data.get("canceled") in (True, "1", "true") else ""}
    for sid, m in (data.get("marks") or {}).items():
        form[f"st_{sid}"] = str((m or {}).get("status", "present"))
        form[f"note_{sid}"] = str((m or {}).get("note", ""))
    shared.save_attendance(db, request, user, k, form)
    return {"ok": True, "message": "حضور و غیاب ذخیره شد."}


@router.get("/attendance/{cid}/matrix")
def attendance_matrix(cid: int, db: Session = Depends(get_db), user=Depends(api_user)):
    if user.role == "student":
        raise Forbidden()
    k = shared.get_class(db, cid, user)
    sessions = db.scalars(select(ClassSession).where(ClassSession.class_id == k.id)
                          .order_by(ClassSession.date.desc()).limit(14)).all()[::-1]
    marks = {}
    if sessions:
        for a in db.scalars(select(shared.Attendance).where(
                shared.Attendance.session_id.in_([x.id for x in sessions]))).all():
            marks[(a.student_id, a.session_id)] = a.status
    roster = shared.class_roster(db, k)
    summ = shared.attendance_summary(db, k.id)
    from ..utils import jday, jmonth
    return {"class": class_brief(k),
            "sessions": [{"id": s.id, "day": jday(s.date), "month": jmonth(s.date), "canceled": s.status == "canceled",
                          "topic": s.topic} for s in sessions],
            "rows": [{"name": e.student.full_name, "rate": att._rate(summ.get(e.student_id, {})),
                      "marks": ["canceled" if s.status == "canceled" else marks.get((e.student_id, s.id), "")
                                for s in sessions]} for e in roster]}


# ======================= تقویم =======================
@router.get("/calendar")
def calendar(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    q = request.query_params
    d = cal.month_data(db, user, q.get("y"), q.get("m"), q.get("d"))
    return {"y": d["y"], "m": d["m"], "title": f"{d['month_name']} {fa(d['y'])}", "cells": d["cells"],
            "d_sel": d["d_sel"], "sel_long": jdate_long(d["sel_g"]), "sel_date": jdate_input(d["sel_g"]),
            "sel_holiday": d["sel_holiday"], "prev": d["prev"], "next": d["next"],
            "is_current": (d["y"], d["m"]) == (d["today_j"].year, d["today_j"].month),
            "sel_classes": [class_brief(k) for k in d["sel_classes"]],
            "sel_rems": [reminder_dict(r, user) for r in d["sel_rems"]],
            "upcoming": [reminder_dict(r, user) for r in d["upcoming"]],
            "scopes": d["scopes"], "share_classes": [{"id": k.id, "title": k.title} for k in d["share_classes"]]}


@router.post("/reminders")
async def reminder_add(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    data = {k: str(v) for k, v in dict(await body(request)).items()}
    r = cal.create_reminder(db, user, data)
    db.commit()
    j = jdatetime.date.fromgregorian(date=r.date)
    return {"ok": True, "y": j.year, "m": j.month, "d": j.day}


@router.delete("/reminders/{rid}")
def reminder_del(rid: int, db: Session = Depends(get_db), user=Depends(api_user)):
    cal.delete_reminder(db, user, rid)
    db.commit()
    return {"ok": True}


# ======================= اطلاعیه‌ها =======================
@router.get("/announcements")
def announcements(db: Session = Depends(get_db), user=Depends(api_user)):
    items = db.scalars(common.visible_announcements(db, user).limit(100)).all()
    return {"items": [ann_dict(a, user) for a in items],
            "can_post": user.role in ("admin", "secretary", "teacher"),
            "classes": [{"id": k.id, "title": k.title} for k in common.postable_classes(db, user)],
            "audiences": STATUS_LABELS["audience"]}


@router.post("/announcements")
async def announcement_add(request: Request, db: Session = Depends(get_db), user=Depends(api_user)):
    data = {k: str(v) for k, v in dict(await body(request)).items()}
    a = common.create_announcement(db, user, data)
    audit(db, request, user, "announcement_create", a.title)
    db.commit()
    return {"ok": True}


@router.delete("/announcements/{aid}")
def announcement_del(aid: int, db: Session = Depends(get_db), user=Depends(api_user)):
    a = db.get(Announcement, aid)
    if not a:
        raise NotFound("اطلاعیه پیدا نشد.")
    if not (user.role == "admin" or a.created_by == user.id):
        raise Forbidden("فقط نویسنده‌ی اطلاعیه یا مدیر می‌تواند آن را حذف کند.")
    db.delete(a)
    db.commit()
    return {"ok": True}


# ======================= مالی (فقط مدیر) =======================
@router.get("/finance")
def finance(request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    rows = shared.all_student_balances(db)
    st = request.query_params.get("status", "")
    q = to_en_digits(request.query_params.get("q", "")).strip()
    totals = {"paid": sum(r["paid"] for r in rows), "debt": sum(r["balance"] for r in rows if r["balance"] > 0),
              "credit": -sum(r["balance"] for r in rows if r["balance"] < 0),
              "debtor": sum(1 for r in rows if r["status"] == "debtor"),
              "settled": sum(1 for r in rows if r["status"] == "settled"),
              "creditor": sum(1 for r in rows if r["status"] == "creditor")}
    rows = [r for r in rows if (r["status"] == st if st in ("debtor", "settled", "creditor") else r["status"] != "none")]
    if q:
        rows = [r for r in rows if q in r["s"].full_name or q in r["s"].phone]
    rows.sort(key=lambda r: -r["balance"])
    jt = jdatetime.date.today()
    ms = datetime.combine(jdatetime.date(jt.year, jt.month, 1).togregorian(), datetime.min.time())
    return {"totals": totals, "month": shared.total_paid(db, ms),
            "pending_claims": db.scalar(select(func.count()).select_from(PaymentClaim)
                                        .where(PaymentClaim.status == "pending")),
            "rows": [{"student": student_brief(r["s"]), "charged": r["charged"], "paid": r["paid"],
                      "balance": r["balance"], "status": r["status"],
                      "status_label": shared.FIN_LABEL.get(r["status"], "")} for r in rows]}


@router.post("/enrollments/{eid}/payments")
async def payment_add(eid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    e = db.get(Enrollment, eid)
    if not e:
        raise NotFound("ثبت‌نام پیدا نشد.")
    data = {k: str(v) for k, v in dict(await body(request)).items()}
    amount = parse_int(data.get("amount"), "مبلغ", 1, 10**11, required=True)
    method = data.get("method", "cash")
    if method not in ("cash", "card", "pos", "transfer"):
        raise ValidationError("روش پرداخت نامعتبر است.")
    day = parse_jdate(data.get("date"), "تاریخ پرداخت") or date.today()
    if day > date.today():
        raise ValidationError("تاریخ پرداخت نمی‌تواند در آینده باشد.")
    if amount > e.balance and data.get("allow_over") not in ("1", "true", "True"):
        raise ValidationError(f"مبلغ از بدهی ({money(e.balance)} تومان) بیشتر است.")
    p = Payment(enrollment_id=e.id, amount=amount, method=method,
                paid_at=datetime.now() if day == date.today() else datetime.combine(day, datetime.now().time()),
                reference=opt_text(data.get("reference"), 80), note=opt_text(data.get("note"), 300),
                recorded_by=user.id, is_demo=e.is_demo)
    db.add(p)
    db.flush()
    audit(db, request, user, "payment_create", f"#{p.id} {amount}")
    db.commit()
    return {"ok": True, "message": f"پرداخت {money(amount)} تومان ثبت شد.", "balance": e.balance}


@router.delete("/payments/{pid}")
def payment_del(pid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    p = db.get(Payment, pid)
    if not p:
        raise NotFound("پرداخت پیدا نشد.")
    if p.method == "online":
        raise ValidationError("پرداخت‌های درگاه اینترنتی قابل حذف نیستند.")
    audit(db, request, user, "payment_delete", f"#{p.id} {p.amount}")
    db.query(PaymentClaim).filter(PaymentClaim.payment_id == p.id).update({PaymentClaim.payment_id: None})
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.get("/claims")
def claims(request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    st = request.query_params.get("status", "pending")
    q = select(PaymentClaim).options(selectinload(PaymentClaim.enrollment).selectinload(Enrollment.student),
                                     selectinload(PaymentClaim.enrollment).selectinload(Enrollment.klass)) \
        .order_by(PaymentClaim.created_at.desc())
    if st in ("pending", "approved", "rejected"):
        q = q.where(PaymentClaim.status == st)
    return {"items": [records.claim_dict(c, True) for c in db.scalars(q.limit(200)).all()]}


@router.post("/claims/{cid}/approve")
async def claim_approve(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    data = await body(request)
    amt = _int(data.get("amount")) or None
    p = records.approve_claim(db, user, cid, amt)
    audit(db, request, user, "claim_approve", f"claim={cid} payment={p.id}")
    db.commit()
    return {"ok": True, "message": f"پرداخت {money(p.amount)} تومان تأیید و ثبت شد."}


@router.post("/claims/{cid}/reject")
async def claim_reject(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    data = await body(request)
    records.reject_claim(db, user, cid, str(data.get("reason", "")))
    audit(db, request, user, "claim_reject", f"claim={cid}")
    db.commit()
    return {"ok": True}


@router.get("/claims/{cid}/receipt")
def claim_receipt(cid: int, db: Session = Depends(get_db), user=Depends(api_user)):
    c = db.get(PaymentClaim, cid)
    if not c:
        raise NotFound("رسید پیدا نشد.")
    if not (user.role == "admin" or (user.student and c.enrollment.student_id == user.student.id)):
        raise Forbidden()
    p = records.receipt_path(c)
    if not p:
        raise NotFound("برای این درخواست عکس رسید ثبت نشده است.")
    return FileResponse(p, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/settings/card")
def card_get(db: Session = Depends(get_db), user=Depends(admin)):
    return records.get_card(db)


@router.post("/settings/card")
async def card_set(request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    data = {k: str(v) for k, v in dict(await body(request)).items()}
    records.set_card(db, data)
    audit(db, request, user, "card_settings")
    db.commit()
    return {"ok": True, "card": records.get_card(db)}


# ======================= مالی هنرجو (خودش) =======================
@router.get("/my/finance")
def my_finance(db: Session = Depends(get_db), user=Depends(roles("student"))):
    s = user.student
    if not s:
        raise Forbidden("حساب شما به پرونده‌ی هنرجویی متصل نیست.")
    led = shared.student_ledger(db, s.id)
    ens = [e for e in led["enrollments"] if e.status != "withdrawn"]
    cl = db.scalars(select(PaymentClaim).options(selectinload(PaymentClaim.enrollment).selectinload(Enrollment.klass))
                    .join(Enrollment).where(Enrollment.student_id == s.id)
                    .order_by(PaymentClaim.created_at.desc()).limit(30)).all()
    return {"ledger": ledger_json(led), "card": records.get_card(db),
            "enrollments": [{"id": e.id, "title": e.klass.title, "balance": e.balance, "paid": e.paid,
                             "payable": e.payable} for e in ens],
            "claims": [records.claim_dict(c) for c in cl], "online": settings.payment_enabled}


@router.post("/my/claims")
async def my_claim(request: Request, db: Session = Depends(get_db), user=Depends(roles("student"))):
    form = await request.form()
    up = form.get("receipt")
    data = None
    if up is not None and hasattr(up, "read"):
        data = await up.read()
    c = records.create_claim(db, user, _int(form.get("enrollment_id")),
                             parse_int(form.get("amount"), "مبلغ", 1, 10**11, required=True),
                             parse_jdate(form.get("date"), "تاریخ پرداخت") or date.today(),
                             str(form.get("tracking", "")), str(form.get("card_last4", "")),
                             str(form.get("note", "")), data)
    db.flush()
    audit(db, request, user, "claim_create", f"claim={c.id} amount={c.amount}")
    db.commit()
    return {"ok": True, "message": "پرداخت شما ثبت شد و پس از بررسی مدیر در حسابتان اعمال می‌شود."}


# ======================= پیام از گوشی =======================
@router.get("/messaging")
def messaging_targets(db: Session = Depends(get_db), user=Depends(roles("admin", "secretary", "teacher"))):
    q = select(ClassGroup).where(ClassGroup.status.in_(["open", "running"])).order_by(ClassGroup.title)
    if user.role == "teacher":
        q = q.where(ClassGroup.teacher_id == user.id)
    targets = [{"key": "class", "label": "هنرجویان یک کلاس"}, {"key": "students", "label": "هنرجویان انتخابی"}]
    if user.role in ("admin", "secretary"):
        targets.append({"key": "all_students", "label": "همه‌ی هنرجویان فعال"})
        targets.append({"key": "guardians", "label": "اولیای هنرجویان یک کلاس"})
    if user.role == "admin":
        targets.append({"key": "debtors", "label": "بدهکاران"})
        targets.append({"key": "staff", "label": "کارکنان (استاد و منشی)"})
    return {"targets": targets, "classes": [{"id": k.id, "title": k.title} for k in db.scalars(q).all()],
            "signature": get_brand()["short"]}


@router.post("/messaging/recipients")
async def messaging_recipients(request: Request, db: Session = Depends(get_db),
                               user=Depends(roles("admin", "secretary", "teacher"))):
    data = await body(request)
    t = str(data.get("target", ""))
    out = []
    my_students = records.teacher_student_ids(db, user.id) if user.role == "teacher" else None
    if t in ("class", "guardians"):
        if t == "guardians" and user.role == "teacher":
            raise Forbidden()
        k = shared.get_class(db, _int(data.get("class_id")), user)
        for e in shared.class_roster(db, k):
            if e.status != "active":
                continue
            if t == "guardians":
                if e.student.guardian_phone:
                    out.append({"name": f"ولی {e.student.full_name}", "phone": e.student.guardian_phone})
            else:
                out.append({"name": e.student.full_name, "phone": e.student.phone})
    elif t == "students":
        ids = [_int(x) for x in (data.get("student_ids") or [])]
        for s in db.scalars(select(Student).where(Student.id.in_(ids or [-1]))).all():
            if my_students is not None and s.id not in my_students:
                continue
            out.append({"name": s.full_name, "phone": s.phone})
    elif t == "all_students" and user.role in ("admin", "secretary"):
        out = [{"name": s.full_name, "phone": s.phone} for s in
               db.scalars(select(Student).where(Student.status == "active")).all()]
    elif t == "debtors" and user.role == "admin":
        seen = {}
        for e in shared.outstanding_enrollments(db):
            seen.setdefault(e.student_id, {"name": e.student.full_name, "phone": e.student.phone,
                                           "balance": 0})["balance"] += e.balance
        out = list(seen.values())
    elif t == "staff" and user.role == "admin":
        out = [{"name": u.full_name, "phone": u.phone} for u in db.scalars(
            select(User).where(User.role.in_(["teacher", "secretary"]), User.is_active.is_(True))).all() if u.phone]
    else:
        raise ValidationError("گیرنده نامعتبر است.")
    uniq, seen_p = [], set()
    for r in out:
        if r["phone"] and r["phone"] not in seen_p:
            seen_p.add(r["phone"])
            uniq.append(r)
    return {"recipients": uniq}


# ======================= کارکنان (فقط مدیر) =======================
@router.get("/users")
def users(db: Session = Depends(get_db), user=Depends(admin)):
    items = db.scalars(select(User).where(User.role.in_(["admin", "secretary", "teacher"]))
                       .order_by(User.role, User.full_name)).all()
    return {"items": [dict(user_dict(u), is_active=u.is_active) for u in items]}


@router.post("/users")
async def user_create(request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    import re
    data = {k: str(v) for k, v in dict(await body(request)).items()}
    role = data.get("role")
    if role not in ("admin", "secretary", "teacher"):
        raise ValidationError("نقش کاربر را انتخاب کنید.")
    username = to_en_digits(data.get("username", "")).strip().lower()
    if not re.fullmatch(r"[a-z0-9_.\-]{3,40}", username):
        raise ValidationError("نام کاربری باید ۳ تا ۴۰ کاراکتر انگلیسی، عدد، نقطه، خط تیره یا _ باشد.")
    if db.scalar(select(User).where(User.username == username)):
        raise ValidationError("این نام کاربری قبلاً استفاده شده است.")
    pw = random_password()
    u = User(username=username, full_name=require_text(data.get("full_name"), "نام و نام خانوادگی", 120),
             phone=normalize_phone(data.get("phone"), required=False), role=role, password_hash=hash_password(pw),
             specialty=opt_text(data.get("specialty"), 200), must_change_password=True)
    db.add(u)
    audit(db, request, user, "user_create", f"{username} ({role})")
    db.commit()
    return {"ok": True, "username": username, "password": pw, "phone": u.phone,
            "sms_text": f"{get_brand()['short']}\nنام کاربری: {username}\nرمز موقت: {pw}\n"
                        f"دریافت اپ: {settings.BASE_URL}/app"}


@router.post("/users/{uid}/{action}")
def user_action(uid: int, action: str, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    u = db.get(User, uid)
    if not u or u.role == "student":
        raise NotFound("کاربر پیدا نشد.")
    if action == "reset":
        pw = random_password()
        u.password_hash, u.must_change_password = hash_password(pw), True
        u.session_version += 1
        audit(db, request, user, "user_reset_password", u.username)
        db.commit()
        return {"ok": True, "username": u.username, "password": pw, "phone": u.phone,
                "sms_text": f"{get_brand()['short']}\nنام کاربری: {u.username}\nرمز موقت: {pw}"}
    if action == "toggle":
        if u.id == user.id:
            raise ValidationError("نمی‌توانید حساب خودتان را غیرفعال کنید.")
        u.is_active = not u.is_active
        u.session_version += 1
        audit(db, request, user, "user_toggle", u.username)
        db.commit()
        return {"ok": True, "is_active": u.is_active}
    raise NotFound()


# ======================= گزارش (فقط مدیر) =======================
@router.get("/reports")
def reports(db: Session = Depends(get_db), user=Depends(admin)):
    from .admin import monthly_income
    months = monthly_income(db, 12)
    by_method = db.execute(select(Payment.method, func.sum(Payment.amount), func.count())
                           .group_by(Payment.method)).all()
    return {"months": months, "all_time": shared.total_paid(db),
            "by_method": [{"label": label("method", m), "total": int(t or 0), "count": n} for m, t, n in by_method]}


# ======================= گزارش روزانه کارکنان =======================
def report_dict(r: StaffReport):
    return {"id": r.id, "author": r.author.full_name if r.author else "", "author_id": r.author_id,
            "role_label": r.author.role_label if r.author else "", "date": jdate_input(r.date),
            "date_long": jdate_long(r.date), "text": r.text, "status": r.status,
            "status_label": "خوانده شد" if r.status == "seen" else "ارسال شد", "comment": r.admin_comment,
            "sent_at": jdate(r.updated_at)}


@router.get("/daily-reports")
def daily_reports(request: Request, db: Session = Depends(get_db), user=Depends(roles("admin", "secretary", "teacher"))):
    if user.role == "admin":
        day = parse_jdate(request.query_params.get("date"), "تاریخ") or date.today()
        items = db.scalars(select(StaffReport).options(selectinload(StaffReport.author))
                           .where(StaffReport.date == day).order_by(StaffReport.updated_at)).all()
        sent_ids = {r.author_id for r in items}
        missing = [{"name": u.full_name, "role_label": u.role_label, "phone": u.phone} for u in db.scalars(
            select(User).where(User.role.in_(["teacher", "secretary"]), User.is_active.is_(True),
                               User.is_demo.is_(False) | User.is_demo.is_(True))).all() if u.id not in sent_ids]
        unseen = db.scalar(select(func.count()).select_from(StaffReport).where(StaffReport.status == "sent"))
        return {"date": jdate_input(day), "date_long": jdate_long(day), "items": [report_dict(r) for r in items],
                "missing": missing, "unseen_total": unseen,
                "prev": jdate_input(day - timedelta(days=1)), "next": jdate_input(day + timedelta(days=1)),
                "is_today": day == date.today()}
    items = db.scalars(select(StaffReport).options(selectinload(StaffReport.author))
                       .where(StaffReport.author_id == user.id).order_by(StaffReport.date.desc()).limit(60)).all()
    today = next((r for r in items if r.date == date.today()), None)
    return {"today": report_dict(today) if today else None, "items": [report_dict(r) for r in items],
            "today_long": jdate_long(date.today()), "today_date": jdate_input(date.today())}


@router.post("/daily-reports")
async def daily_report_save(request: Request, db: Session = Depends(get_db), user=Depends(roles("secretary", "teacher"))):
    data = await body(request)
    text = require_text(str(data.get("text", "")), "متن گزارش", 6000)
    day = parse_jdate(str(data.get("date", "")), "تاریخ") if data.get("date") else date.today()
    if day > date.today() or day < date.today() - timedelta(days=3):
        raise ValidationError("گزارش فقط برای امروز یا حداکثر سه روز گذشته قابل ثبت است.")
    r = db.scalar(select(StaffReport).where(StaffReport.author_id == user.id, StaffReport.date == day))
    if r and r.status == "seen":
        raise ValidationError("مدیر این گزارش را خوانده است و دیگر قابل ویرایش نیست.")
    if r:
        r.text, r.updated_at = text, datetime.now()
    else:
        db.add(StaffReport(author_id=user.id, date=day, text=text))
    audit(db, request, user, "daily_report", jdate_only(day))
    db.commit()
    return {"ok": True, "message": "گزارش روزانه برای مدیر ارسال شد."}


@router.post("/daily-reports/{rid}/seen")
async def daily_report_seen(rid: int, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    r = db.get(StaffReport, rid)
    if not r:
        raise NotFound("گزارش پیدا نشد.")
    data = await body(request)
    r.status, r.seen_by, r.seen_at = "seen", user.id, datetime.now()
    if data.get("comment") is not None:
        r.admin_comment = opt_text(str(data.get("comment")), 2000)
    db.commit()
    return {"ok": True}
