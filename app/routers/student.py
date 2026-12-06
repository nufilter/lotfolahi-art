"""پنل هنرجو: کلاس‌ها، حضور و غیاب، ارزشیابی‌ها، وضعیت شهریه و پرداخت آنلاین."""
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..db import get_db
from ..models import Enrollment, ClassGroup, Attendance, ClassSession, Evaluation, OnlinePayment, Payment
from ..security import require_roles, read_form, flash, audit, NotFound, Forbidden, get_optional_user
from ..services import payment as gateway
from ..utils import ValidationError, money
from ..web import render, redirect, get_brand
from .common import visible_announcements
from .calendar import today_reminders

router = APIRouter()
student_only = require_roles("student")


def _student(user):
    if not user.student:
        raise Forbidden("حساب شما به پرونده‌ی هنرجویی متصل نیست. با دفتر آموزشگاه تماس بگیرید.")
    return user.student


def _enrollments(db, s):
    return db.scalars(select(Enrollment).options(
        selectinload(Enrollment.klass).selectinload(ClassGroup.teacher),
        selectinload(Enrollment.klass).selectinload(ClassGroup.course), selectinload(Enrollment.payments))
        .where(Enrollment.student_id == s.id, Enrollment.status != "withdrawn")
        .order_by(Enrollment.enrolled_at.desc())).all()


@router.get("/student")
def home(request: Request, db: Session = Depends(get_db), user=Depends(student_only)):
    s = _student(user)
    ens = _enrollments(db, s)
    from . import shared
    led = shared.student_ledger(db, s.id)
    from ..services import records
    return render(request, "student/home.html", {
        "s": s, "ens": ens, "balance": led["balance"], "led": led, "today_rem": today_reminders(db, user),
        "record": records.student_record(db, s.id, 30),
        "news": db.scalars(visible_announcements(db, user).limit(3)).all()})


@router.get("/student/classes")
def classes(request: Request, db: Session = Depends(get_db), user=Depends(student_only)):
    s = _student(user)
    return render(request, "student/classes.html", {"ens": _enrollments(db, s)})


@router.get("/student/classes/{cid}")
def class_detail(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(student_only)):
    s = _student(user)
    e = db.scalar(select(Enrollment).where(Enrollment.student_id == s.id, Enrollment.class_id == cid))
    if not e:
        raise NotFound("این کلاس در فهرست کلاس‌های شما نیست.")
    att = db.execute(select(ClassSession, Attendance)
                     .outerjoin(Attendance, (Attendance.session_id == ClassSession.id) & (Attendance.student_id == s.id))
                     .where(ClassSession.class_id == cid).order_by(ClassSession.date.desc())).all()
    evals = db.scalars(select(Evaluation).where(Evaluation.student_id == s.id, Evaluation.class_id == cid)
                       .order_by(Evaluation.created_at.desc())).all()
    return render(request, "student/class_detail.html", {"e": e, "k": e.klass, "att": att, "evals": evals})


@router.get("/student/payments")
def payments_old():
    return redirect("/student/finance")


@router.get("/student/finance")
def finance(request: Request, db: Session = Depends(get_db), user=Depends(student_only)):
    from . import shared
    s = _student(user)
    from ..services import records
    from ..models import PaymentClaim
    cl = db.scalars(select(PaymentClaim).join(Enrollment).where(Enrollment.student_id == s.id)
                    .order_by(PaymentClaim.created_at.desc()).limit(20)).all()
    return render(request, "student/finance.html", {
        "led": shared.student_ledger(db, s.id), "ens": _enrollments(db, s), "online": settings.payment_enabled,
        "card": records.get_card(db), "claims": [records.claim_dict(c) for c in cl]})


@router.post("/student/pay/{eid}")
async def pay_online(eid: int, request: Request, db: Session = Depends(get_db), user=Depends(student_only)):
    form = await read_form(request)
    s = _student(user)
    e = db.get(Enrollment, eid)
    if not e or e.student_id != s.id:
        raise NotFound("ثبت‌نام پیدا نشد.")
    if not settings.payment_enabled:
        raise ValidationError("پرداخت اینترنتی هنوز فعال نشده است. لطفاً شهریه را حضوری یا کارت‌به‌کارت پرداخت "
                              "کنید و رسید را به دفتر آموزشگاه بدهید.")
    from ..utils import parse_int
    amount = parse_int(form.get("amount"), "مبلغ", 10_000, default=e.balance)
    if e.balance <= 0:
        raise ValidationError("بدهی‌ای برای این کلاس ندارید.")
    if amount > e.balance:
        raise ValidationError(f"مبلغ نمی‌تواند بیشتر از مانده ({money(e.balance)} تومان) باشد.")
    op = OnlinePayment(enrollment_id=e.id, amount=amount, gateway="zarinpal")
    db.add(op)
    db.flush()
    try:
        authority, url = gateway.request_payment(
            amount, f"شهریه {e.klass.title} — {s.full_name}", f"{settings.BASE_URL}/payment/callback?op={op.id}",
            mobile=s.phone)
    except gateway.GatewayError as ex:
        op.status, op.message = "failed", str(ex)
        db.commit()
        raise ValidationError(str(ex))
    op.authority = authority
    audit(db, request, user, "online_pay_start", f"op={op.id} amount={amount}")
    db.commit()
    return redirect(url)


@router.get("/payment/callback")
def callback(request: Request, db: Session = Depends(get_db), user=Depends(get_optional_user)):
    try:
        op = db.get(OnlinePayment, int(request.query_params.get("op", 0)))
    except ValueError:
        op = None
    authority = request.query_params.get("Authority", "")
    status = request.query_params.get("Status", "")
    if not op or not authority or op.authority != authority:
        return render(request, "pay_result.html", {"ok": False, "message": "اطلاعات بازگشت از درگاه معتبر نیست."}, 400)
    if op.status == "paid":
        return render(request, "pay_result.html", {"ok": True, "op": op, "message": "این پرداخت قبلاً تأیید شده است."})
    if status != "OK":
        op.status, op.message = "failed", "پرداخت توسط کاربر لغو شد یا ناموفق بود."
        db.commit()
        return render(request, "pay_result.html", {"ok": False, "message": op.message})
    ok, info = gateway.verify_payment(op.amount, authority)
    if not ok:
        op.status, op.message = "failed", info
        db.commit()
        return render(request, "pay_result.html", {"ok": False, "message": info})
    p = Payment(enrollment_id=op.enrollment_id, amount=op.amount, method="online", reference=info,
                note="پرداخت اینترنتی زرین‌پال", paid_at=datetime.now())
    db.add(p)
    db.flush()
    op.status, op.ref_id, op.payment_id, op.verified_at = "paid", info, p.id, datetime.now()
    op.message = "موفق"
    audit(db, request, user, "online_pay_ok", f"op={op.id} ref={info}")
    db.commit()
    return render(request, "pay_result.html", {"ok": True, "op": op,
                                               "message": f"پرداخت با موفقیت انجام شد. کد پیگیری: {info}"})
