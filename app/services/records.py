"""پرونده‌ی آموزشی، نوشته‌های روزانه، کارت بانکی آموزشگاه و اعلام پرداخت کارت‌به‌کارت."""
import secrets
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..models import (DailyNote, Evaluation, Attendance, ClassSession, ClassGroup, Enrollment, Student,
                      PaymentClaim, Payment, Setting)
from ..security import Forbidden, NotFound
from ..utils import ValidationError, jdate_only, jdate_long, label, fa, opt_text, require_text, to_en_digits

# ---------------- پرونده آموزشی ----------------


def student_record(db: Session, student_id: int, limit_days: int = 60):
    """تاریخچه‌ی آموزشی هنرجو به ترتیب روز (جدیدترین بالا)."""
    items = []
    for n in db.scalars(select(DailyNote).options(selectinload(DailyNote.author), selectinload(DailyNote.klass))
                        .where(DailyNote.student_id == student_id)
                        .order_by(DailyNote.date.desc(), DailyNote.id.desc()).limit(200)).all():
        items.append({"date": n.date, "kind": "note", "id": n.id, "text": n.text,
                      "author": n.author.full_name if n.author else "", "author_id": n.author_id,
                      "cls": n.klass.title if n.klass else ""})
    for ev in db.scalars(select(Evaluation).options(selectinload(Evaluation.teacher), selectinload(Evaluation.klass))
                         .where(Evaluation.student_id == student_id)
                         .order_by(Evaluation.created_at.desc()).limit(100)).all():
        items.append({"date": ev.created_at.date(), "kind": "evaluation", "id": ev.id, "title": ev.title,
                      "text": ev.comment, "score": ev.score, "author": ev.teacher.full_name if ev.teacher else "",
                      "cls": ev.klass.title if ev.klass else ""})
    for se, a in db.execute(select(ClassSession, Attendance)
                            .join(Attendance, (Attendance.session_id == ClassSession.id) &
                                  (Attendance.student_id == student_id))
                            .options(selectinload(ClassSession.klass))
                            .order_by(ClassSession.date.desc()).limit(120)).all():
        items.append({"date": se.date, "kind": "attendance", "status": a.status,
                      "status_label": label("attendance", a.status) if se.status == "held" else "جلسه لغو شد",
                      "text": a.note, "topic": se.topic, "cls": se.klass.title if se.klass else "",
                      "canceled": se.status == "canceled"})
    order = {"note": 0, "evaluation": 1, "attendance": 2}
    items.sort(key=lambda x: (x["date"], -order[x["kind"]]), reverse=True)
    days = []
    for it in items:
        if not days or days[-1]["date"] != it["date"]:
            if len(days) >= limit_days:
                break
            days.append({"date": it["date"], "date_j": jdate_long(it["date"]), "items": []})
        days[-1]["items"].append(it)
    return days


def teacher_student_ids(db: Session, teacher_id: int):
    return set(db.scalars(select(Enrollment.student_id).join(ClassGroup, ClassGroup.id == Enrollment.class_id)
                          .where(ClassGroup.teacher_id == teacher_id, Enrollment.status != "withdrawn")).all())


def check_note_access(db: Session, user, student_id: int, class_id=None):
    """مدیر برای همه، استاد فقط برای هنرجویان کلاس‌های خودش."""
    if not db.get(Student, student_id):
        raise NotFound("هنرجو پیدا نشد.")
    if user.role == "admin":
        if class_id and not db.get(ClassGroup, class_id):
            raise ValidationError("کلاس نامعتبر است.")
        return
    if user.role == "teacher":
        if student_id not in teacher_student_ids(db, user.id):
            raise Forbidden("این هنرجو در کلاس‌های شما نیست.")
        if class_id:
            k = db.get(ClassGroup, class_id)
            if not k or k.teacher_id != user.id:
                raise Forbidden("این کلاس متعلق به شما نیست.")
        return
    raise Forbidden("فقط مدیر و استادها می‌توانند برای هنرجو نوشته بگذارند.")


def add_note(db: Session, user, student_id: int, text: str, day: date | None = None, class_id=None):
    check_note_access(db, user, student_id, class_id)
    text = require_text(text, "متن نوشته", 3000)
    day = day or date.today()
    if day > date.today():
        raise ValidationError("نوشته برای روزهای آینده ممکن نیست.")
    n = DailyNote(student_id=student_id, class_id=class_id or None, author_id=user.id, date=day, text=text)
    db.add(n)
    return n


def delete_note(db: Session, user, note_id: int):
    n = db.get(DailyNote, note_id)
    if not n:
        raise NotFound("نوشته پیدا نشد.")
    if not (user.role == "admin" or n.author_id == user.id):
        raise Forbidden("فقط نویسنده یا مدیر می‌تواند این نوشته را حذف کند.")
    db.delete(n)


def can_view_record(db: Session, user, student_id: int):
    if user.role in ("admin", "secretary"):
        return True
    if user.role == "teacher":
        return student_id in teacher_student_ids(db, user.id)
    if user.role == "student":
        return bool(user.student and user.student.id == student_id)
    return False


# ---------------- کارت بانکی آموزشگاه ----------------
CARD_KEYS = ("card_number", "card_holder", "card_bank", "card_sheba")


def get_card(db: Session):
    data = {k: "" for k in CARD_KEYS}
    for s in db.scalars(select(Setting).where(Setting.key.in_([f"pay_{k}" for k in CARD_KEYS]))).all():
        data[s.key[4:]] = s.value
    data["enabled"] = bool(data["card_number"])
    data["card_display"] = "-".join(data["card_number"][i:i + 4] for i in range(0, len(data["card_number"]), 4))
    return data


def set_card(db: Session, form):
    num = "".join(ch for ch in to_en_digits(form.get("card_number", "")) if ch.isdigit())
    if num and len(num) != 16:
        raise ValidationError("شماره کارت باید ۱۶ رقم باشد.")
    sheba = to_en_digits(form.get("card_sheba", "")).replace(" ", "").upper()
    if sheba and not (sheba.startswith("IR") and len(sheba) == 26 and sheba[2:].isdigit()):
        raise ValidationError("شماره شبا باید با IR شروع شود و ۲۶ کاراکتر باشد.")
    vals = {"card_number": num, "card_holder": opt_text(form.get("card_holder"), 80),
            "card_bank": opt_text(form.get("card_bank"), 40), "card_sheba": sheba}
    if num and not vals["card_holder"]:
        raise ValidationError("نام صاحب کارت را وارد کنید.")
    for k, v in vals.items():
        row = db.get(Setting, f"pay_{k}")
        if row:
            row.value = v
        else:
            db.add(Setting(key=f"pay_{k}", value=v))


# ---------------- اعلام پرداخت کارت‌به‌کارت ----------------
RECEIPT_DIR = lambda: settings.DATA_DIR / "uploads" / "receipts"  # noqa: E731
MAX_RECEIPT = 6 * 1024 * 1024


def _image_ext(data: bytes):
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def save_receipt(data: bytes):
    if not data:
        return ""
    if len(data) > MAX_RECEIPT:
        raise ValidationError("حجم عکس رسید حداکثر ۶ مگابایت است.")
    ext = _image_ext(data)
    if not ext:
        raise ValidationError("عکس رسید باید JPG یا PNG باشد.")
    d = RECEIPT_DIR()
    d.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(12)}.{ext}"
    (d / name).write_bytes(data)
    return name


def receipt_path(claim: PaymentClaim):
    if not claim.receipt_file or "/" in claim.receipt_file or ".." in claim.receipt_file:
        return None
    p = RECEIPT_DIR() / claim.receipt_file
    return p if p.exists() else None


def create_claim(db: Session, user, enrollment_id: int, amount: int, paid_date: date, tracking: str,
                 card_last4: str, note: str, receipt: bytes | None):
    s = user.student
    e = db.get(Enrollment, enrollment_id)
    if not s or not e or e.student_id != s.id:
        raise NotFound("ثبت‌نام پیدا نشد.")
    if not get_card(db)["enabled"]:
        raise ValidationError("پرداخت کارت‌به‌کارت هنوز توسط مدیر فعال نشده است.")
    if amount < 1000:
        raise ValidationError("مبلغ را درست وارد کنید.")
    if paid_date > date.today():
        raise ValidationError("تاریخ پرداخت نمی‌تواند در آینده باشد.")
    tracking = to_en_digits(tracking or "").strip()[:60]
    card_last4 = "".join(c for c in to_en_digits(card_last4 or "") if c.isdigit())
    if card_last4 and len(card_last4) != 4:
        raise ValidationError("۴ رقم آخر کارت پرداخت‌کننده را وارد کنید.")
    if not tracking and not receipt:
        raise ValidationError("شماره پیگیری یا عکس رسید را وارد کنید.")
    pend = db.scalar(select(PaymentClaim).where(PaymentClaim.enrollment_id == e.id, PaymentClaim.status == "pending",
                                                PaymentClaim.tracking == tracking, PaymentClaim.amount == amount))
    if pend and tracking:
        raise ValidationError("این پرداخت قبلاً اعلام شده و در انتظار بررسی است.")
    c = PaymentClaim(enrollment_id=e.id, amount=amount, paid_date=paid_date, tracking=tracking,
                     card_last4=card_last4, note=opt_text(note, 300), receipt_file=save_receipt(receipt or b""))
    db.add(c)
    return c


def approve_claim(db: Session, user, claim_id: int, amount: int | None = None):
    c = db.get(PaymentClaim, claim_id)
    if not c:
        raise NotFound("درخواست پیدا نشد.")
    if c.status != "pending":
        raise ValidationError("این درخواست قبلاً بررسی شده است.")
    amt = amount or c.amount
    p = Payment(enrollment_id=c.enrollment_id, amount=amt, method="card",
                paid_at=datetime.combine(c.paid_date, datetime.now().time()),
                reference=c.tracking or (f"****{c.card_last4}" if c.card_last4 else ""),
                note="کارت‌به‌کارت — اعلام هنرجو", recorded_by=user.id, is_demo=c.enrollment.is_demo)
    db.add(p)
    db.flush()
    c.status, c.reviewed_by, c.reviewed_at, c.payment_id = "approved", user.id, datetime.now(), p.id
    return p


def reject_claim(db: Session, user, claim_id: int, reason: str):
    c = db.get(PaymentClaim, claim_id)
    if not c:
        raise NotFound("درخواست پیدا نشد.")
    if c.status != "pending":
        raise ValidationError("این درخواست قبلاً بررسی شده است.")
    c.status, c.reviewed_by, c.reviewed_at = "rejected", user.id, datetime.now()
    c.reject_reason = opt_text(reason, 300) or "واریز تأیید نشد."


CLAIM_LABEL = {"pending": "در انتظار بررسی", "approved": "تأیید شد", "rejected": "رد شد"}


def claim_dict(c: PaymentClaim, with_student=False):
    d = {"id": c.id, "amount": c.amount, "paid_date_j": jdate_only(c.paid_date), "tracking": c.tracking,
         "card_last4": c.card_last4, "note": c.note, "status": c.status, "status_label": CLAIM_LABEL[c.status],
         "reject_reason": c.reject_reason, "has_receipt": bool(c.receipt_file),
         "class_title": c.enrollment.klass.title, "created_j": jdate_only(c.created_at),
         "enrollment_id": c.enrollment_id}
    if with_student:
        d["student"] = c.enrollment.student.full_name
        d["student_id"] = c.enrollment.student_id
        d["balance"] = c.enrollment.balance
    return d
