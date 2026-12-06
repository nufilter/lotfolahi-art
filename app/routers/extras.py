"""امکانات جدید در پنل وب: پرونده آموزشی و نوشته روزانه، کارت‌به‌کارت، گزارش روزانه کارکنان."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import PaymentClaim, Enrollment, StaffReport, User
from ..security import current_user, require_roles, read_form, flash, audit, NotFound, Forbidden
from ..services import records
from ..utils import parse_jdate, parse_int, require_text, opt_text, ValidationError, money, jdate_input
from ..web import render, redirect

router = APIRouter()


def _back(form, default):
    b = form.get("back") or default
    return b if b.startswith("/") and not b.startswith("//") else default


# ---------- نوشته روزانه ----------
@router.post("/notes")
async def note_add(request: Request, db: Session = Depends(get_db), user=Depends(require_roles("admin", "teacher"))):
    form = await read_form(request)
    day = parse_jdate(form.get("date"), "تاریخ") or date.today()
    sids = [int(x) for x in form.getlist("student_id") if str(x).isdigit()]
    if not sids:
        raise ValidationError("هنرجو را انتخاب کنید.")
    cid = int(form.get("class_id")) if str(form.get("class_id") or "").isdigit() else None
    for sid in sids:
        records.add_note(db, user, sid, form.get("text", ""), day, cid)
    audit(db, request, user, "note_add", f"{len(sids)} هنرجو")
    db.commit()
    flash(request, "نوشته در پرونده‌ی آموزشی ثبت شد.")
    return redirect(_back(form, "/"))


@router.post("/notes/{nid}/delete")
async def note_delete(nid: int, request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    form = await read_form(request)
    records.delete_note(db, user, nid)
    db.commit()
    flash(request, "نوشته حذف شد.")
    return redirect(_back(form, "/"))


# ---------- کارت‌به‌کارت ----------
@router.post("/student/claims")
async def claim_create(request: Request, db: Session = Depends(get_db), user=Depends(require_roles("student"))):
    form = await read_form(request)
    up = form.get("receipt")
    data = await up.read() if up is not None and hasattr(up, "read") else None
    records.create_claim(db, user, parse_int(form.get("enrollment_id"), "ثبت‌نام", 1, required=True),
                         parse_int(form.get("amount"), "مبلغ", 1, 10**11, required=True),
                         parse_jdate(form.get("date"), "تاریخ پرداخت") or date.today(),
                         form.get("tracking", ""), form.get("card_last4", ""), form.get("note", ""), data)
    audit(db, request, user, "claim_create")
    db.commit()
    flash(request, "پرداخت شما ثبت شد و پس از بررسی مدیر در حسابتان اعمال می‌شود.")
    return redirect("/student/finance")


@router.get("/office/claims")
def claims(request: Request, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    st = request.query_params.get("status", "pending")
    q = select(PaymentClaim).options(selectinload(PaymentClaim.enrollment).selectinload(Enrollment.student),
                                     selectinload(PaymentClaim.enrollment).selectinload(Enrollment.klass)) \
        .order_by(PaymentClaim.created_at.desc())
    if st in ("pending", "approved", "rejected"):
        q = q.where(PaymentClaim.status == st)
    items = [records.claim_dict(c, True) for c in db.scalars(q.limit(200)).all()]
    return render(request, "extras/claims.html", {"items": items, "status": st, "card": records.get_card(db)})


@router.post("/office/claims/{cid}/{action}")
async def claim_action(cid: int, action: str, request: Request, db: Session = Depends(get_db),
                       user=Depends(require_roles("admin"))):
    form = await read_form(request)
    if action == "approve":
        p = records.approve_claim(db, user, cid)
        flash(request, f"پرداخت {money(p.amount)} تومان تأیید و ثبت شد.")
    elif action == "reject":
        records.reject_claim(db, user, cid, form.get("reason", ""))
        flash(request, "درخواست رد شد.", "warning")
    else:
        raise NotFound()
    audit(db, request, user, f"claim_{action}", f"claim={cid}")
    db.commit()
    return redirect("/office/claims")


@router.get("/office/claims/{cid}/receipt")
def claim_receipt(cid: int, db: Session = Depends(get_db), user=Depends(current_user)):
    c = db.get(PaymentClaim, cid)
    if not c or not (user.role == "admin" or (user.student and c.enrollment.student_id == user.student.id)):
        raise NotFound("رسید پیدا نشد.")
    p = records.receipt_path(c)
    if not p:
        raise NotFound("عکس رسید ثبت نشده است.")
    return FileResponse(p)


@router.post("/office/card")
async def card_save(request: Request, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    form = await read_form(request)
    records.set_card(db, form)
    audit(db, request, user, "card_settings")
    db.commit()
    flash(request, "کارت بانکی آموزشگاه ذخیره شد.")
    return redirect("/office/claims")


# ---------- گزارش روزانه کارکنان ----------
@router.get("/daily")
def daily(request: Request, db: Session = Depends(get_db), user=Depends(require_roles("admin", "secretary", "teacher"))):
    if user.role == "admin":
        day = parse_jdate(request.query_params.get("date"), "تاریخ") or date.today()
        items = db.scalars(select(StaffReport).options(selectinload(StaffReport.author))
                           .where(StaffReport.date == day).order_by(StaffReport.updated_at)).all()
        sent = {r.author_id for r in items}
        missing = [u for u in db.scalars(select(User).where(User.role.in_(["teacher", "secretary"]),
                                                            User.is_active.is_(True))).all() if u.id not in sent]
        return render(request, "extras/daily_admin.html", {
            "day": day, "items": items, "missing": missing, "prev": day - timedelta(days=1),
            "next": day + timedelta(days=1), "is_today": day == date.today()})
    items = db.scalars(select(StaffReport).where(StaffReport.author_id == user.id)
                       .order_by(StaffReport.date.desc()).limit(30)).all()
    today = next((r for r in items if r.date == date.today()), None)
    return render(request, "extras/daily_staff.html", {"items": items, "today": today})


@router.post("/daily")
async def daily_save(request: Request, db: Session = Depends(get_db), user=Depends(require_roles("secretary", "teacher"))):
    form = await read_form(request)
    text = require_text(form.get("text"), "متن گزارش", 6000)
    r = db.scalar(select(StaffReport).where(StaffReport.author_id == user.id, StaffReport.date == date.today()))
    if r and r.status == "seen":
        raise ValidationError("مدیر این گزارش را خوانده است و دیگر قابل ویرایش نیست.")
    if r:
        r.text, r.updated_at = text, datetime.now()
    else:
        db.add(StaffReport(author_id=user.id, date=date.today(), text=text))
    db.commit()
    flash(request, "گزارش روزانه برای مدیر ارسال شد.")
    return redirect("/daily")


@router.post("/daily/{rid}/seen")
async def daily_seen(rid: int, request: Request, db: Session = Depends(get_db), user=Depends(require_roles("admin"))):
    form = await read_form(request)
    r = db.get(StaffReport, rid)
    if not r:
        raise NotFound("گزارش پیدا نشد.")
    r.status, r.seen_by, r.seen_at = "seen", user.id, datetime.now()
    r.admin_comment = opt_text(form.get("comment"), 2000)
    db.commit()
    return redirect(f"/daily?date={jdate_input(r.date)}")
