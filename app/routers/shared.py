"""منطق مشترک بین پنل‌ها: دسترسی به کلاس، حضور و غیاب، ارزشیابی، محاسبات."""
from datetime import date

from sqlalchemy import select, func
from sqlalchemy.orm import Session, selectinload

from ..models import ClassGroup, Enrollment, ClassSession, Attendance, Evaluation, Student, Payment
from ..security import Forbidden, NotFound, audit, flash
from ..utils import parse_jdate, parse_int, opt_text, ValidationError, weekday_index, jdate_only

PAGE_SIZE = 30


def get_class(db: Session, cid: int, user) -> ClassGroup:
    k = db.get(ClassGroup, cid)
    if not k:
        raise NotFound("کلاس پیدا نشد.")
    if user.role == "teacher" and k.teacher_id != user.id:
        raise Forbidden("این کلاس به شما تعلق ندارد.")
    if user.role == "student":
        raise Forbidden()
    return k


def class_roster(db: Session, k: ClassGroup, include_withdrawn=False):
    q = select(Enrollment).options(selectinload(Enrollment.student), selectinload(Enrollment.payments)) \
        .where(Enrollment.class_id == k.id)
    if not include_withdrawn:
        q = q.where(Enrollment.status != "withdrawn")
    return sorted(db.scalars(q).all(), key=lambda e: (e.student.last_name, e.student.first_name))


def attendance_summary(db: Session, class_id: int):
    """{student_id: {"present": n, "absent": n, ...}}"""
    rows = db.execute(
        select(Attendance.student_id, Attendance.status, func.count())
        .join(ClassSession, ClassSession.id == Attendance.session_id)
        .where(ClassSession.class_id == class_id, ClassSession.status == "held")
        .group_by(Attendance.student_id, Attendance.status)).all()
    out = {}
    for sid, st, n in rows:
        out.setdefault(sid, {})[st] = n
    return out


def attendance_context(db: Session, k: ClassGroup, day: date):
    session = db.scalar(select(ClassSession).where(ClassSession.class_id == k.id, ClassSession.date == day))
    marks = {}
    if session:
        marks = {a.student_id: a for a in session.attendance}
    roster = [e for e in class_roster(db, k) if e.status == "active"]
    is_class_day = str(weekday_index(day)) in (k.weekdays or "").split(",")
    return {"klass": k, "day": day, "session": session, "marks": marks, "roster": roster,
            "is_class_day": is_class_day}


def save_attendance(db: Session, request, user, k: ClassGroup, form):
    day = parse_jdate(form.get("date"), "تاریخ جلسه", required=True)
    if day > date.today():
        raise ValidationError("ثبت حضور و غیاب برای روزهای آینده ممکن نیست.")
    if k.status == "canceled":
        raise ValidationError("این کلاس لغو شده است.")
    session = db.scalar(select(ClassSession).where(ClassSession.class_id == k.id, ClassSession.date == day))
    if not session:
        session = ClassSession(class_id=k.id, date=day, created_by=user.id)
        db.add(session)
        db.flush()
    session.topic = opt_text(form.get("topic"), 200)
    session.status = "canceled" if form.get("canceled") == "1" else "held"
    roster = [e for e in class_roster(db, k) if e.status == "active"]
    existing = {a.student_id: a for a in session.attendance}
    for e in roster:
        st = form.get(f"st_{e.student_id}", "present")
        if st not in ("present", "absent", "late", "excused"):
            st = "present"
        note = opt_text(form.get(f"note_{e.student_id}"), 200)
        a = existing.get(e.student_id)
        if a:
            a.status, a.note = st, note
        else:
            db.add(Attendance(session_id=session.id, student_id=e.student_id, status=st, note=note))
    audit(db, request, user, "attendance_save", f"class={k.id} date={day}")
    db.commit()
    flash(request, f"حضور و غیاب جلسه‌ی {jdate_only(day)} ذخیره شد.")
    return day


def add_evaluation(db: Session, request, user, k: ClassGroup, form):
    try:
        sid = int(form.get("student_id") or 0)
    except ValueError:
        sid = 0
    if sid not in {e.student_id for e in class_roster(db, k)}:
        raise ValidationError("هنرجو را از فهرست کلاس انتخاب کنید.")
    score_raw = form.get("score", "")
    score = parse_int(score_raw, "نمره", 0, 20) if str(score_raw).strip() else None
    comment = opt_text(form.get("comment"), 2000)
    title = opt_text(form.get("title"), 120)
    if score is None and not comment:
        raise ValidationError("نمره یا توضیح ارزشیابی را وارد کنید.")
    db.add(Evaluation(student_id=sid, class_id=k.id, teacher_id=user.id, title=title, score=score, comment=comment))
    audit(db, request, user, "evaluation_add", f"class={k.id} student={sid}")
    db.commit()
    flash(request, "ارزشیابی ثبت شد.")


def class_evaluations(db: Session, k: ClassGroup):
    return db.scalars(select(Evaluation).options(selectinload(Evaluation.student))
                      .where(Evaluation.class_id == k.id).order_by(Evaluation.created_at.desc())).all()


def todays_classes(db: Session, teacher_id=None):
    today = date.today()
    wd = str(weekday_index(today))
    q = select(ClassGroup).options(selectinload(ClassGroup.course), selectinload(ClassGroup.teacher)) \
        .where(ClassGroup.status.in_(["open", "running"]))
    if teacher_id:
        q = q.where(ClassGroup.teacher_id == teacher_id)
    out = []
    for k in db.scalars(q).all():
        if wd not in (k.weekdays or "").split(","):
            continue
        if k.start_date and k.start_date > today:
            continue
        if k.end_date and k.end_date < today:
            continue
        out.append(k)
    return sorted(out, key=lambda k: k.start_time or "")


def total_paid(db: Session, since=None, until=None):
    q = select(func.coalesce(func.sum(Payment.amount), 0))
    if since:
        q = q.where(Payment.paid_at >= since)
    if until:
        q = q.where(Payment.paid_at < until)
    return db.scalar(q) or 0


def outstanding_enrollments(db: Session):
    ens = db.scalars(select(Enrollment).options(selectinload(Enrollment.student), selectinload(Enrollment.payments),
                                                selectinload(Enrollment.klass))
                     .where(Enrollment.status != "withdrawn")).all()
    return sorted([e for e in ens if e.balance > 0], key=lambda e: -e.balance)


def paginate(db: Session, q, page: int):
    page = max(page, 1)
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    items = db.scalars(q.limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).all()
    pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)
    return items, {"page": page, "pages": pages, "total": total}


def student_search(db: Session, term: str):
    from sqlalchemy import or_
    from ..utils import to_en_digits
    term = to_en_digits(term or "").strip()
    q = select(Student).order_by(Student.created_at.desc())
    if term:
        like = f"%{term}%"
        q = q.where(or_(Student.first_name.like(like), Student.last_name.like(like), Student.phone.like(like),
                        (Student.first_name + " " + Student.last_name).like(like), Student.national_code.like(like)))
    return q


# ================= تراز مالی =================
def student_ledger(db: Session, student_id: int):
    """دفتر حساب هنرجو: بدهکار (شهریه) و بستانکار (پرداخت) با مانده‌ی جاری.
    ثبت‌نام‌های «انصراف» شهریه‌ای ایجاد نمی‌کنند ولی پرداخت‌هایشان حساب می‌شود (ممکن است بستانکار شود)."""
    ens = db.scalars(select(Enrollment).options(selectinload(Enrollment.klass), selectinload(Enrollment.payments))
                     .where(Enrollment.student_id == student_id)).all()
    rows = []
    for e in ens:
        if e.status != "withdrawn":
            desc = f"شهریه «{e.klass.title}»"
            if e.discount:
                from ..utils import money as _m
                desc += f" (با {_m(e.discount)} تومان تخفیف)"
            rows.append({"date": e.enrolled_at, "desc": desc, "debit": e.payable, "credit": 0, "kind": "charge",
                         "enrollment": e})
        for p in e.payments:
            from ..utils import label as _l
            rows.append({"date": p.paid_at, "desc": f"پرداخت ({_l('method', p.method)}) — {e.klass.title}",
                         "debit": 0, "credit": p.amount, "kind": "payment", "payment": p, "enrollment": e})
    rows.sort(key=lambda r: (r["date"], 0 if r["kind"] == "charge" else 1))
    bal = 0
    for r in rows:
        bal += r["debit"] - r["credit"]
        r["balance"] = bal
    charged = sum(r["debit"] for r in rows)
    paid = sum(r["credit"] for r in rows)
    return {"rows": rows, "charged": charged, "paid": paid, "balance": charged - paid,
            "status": finance_status(charged - paid), "enrollments": ens}


def finance_status(balance):
    if balance > 0:
        return "debtor"
    if balance < 0:
        return "creditor"
    return "settled"


FIN_LABEL = {"debtor": "بدهکار", "settled": "تسویه", "creditor": "بستانکار"}


def all_student_balances(db: Session):
    """برای هر هنرجو: جمع شهریه، پرداختی، مانده — با چند کوئری تجمیعی (سریع)."""
    from sqlalchemy import case
    payable = func.coalesce(func.sum(case((Enrollment.status != "withdrawn", Enrollment.fee - Enrollment.discount),
                                          else_=0)), 0)
    charges = dict(db.execute(select(Enrollment.student_id, payable).group_by(Enrollment.student_id)).all())
    paid = dict(db.execute(select(Enrollment.student_id, func.coalesce(func.sum(Payment.amount), 0))
                           .join(Payment, Payment.enrollment_id == Enrollment.id)
                           .group_by(Enrollment.student_id)).all())
    out = []
    for s in db.scalars(select(Student).order_by(Student.last_name, Student.first_name)).all():
        c, p = int(charges.get(s.id, 0)), int(paid.get(s.id, 0))
        if c == 0 and p == 0:
            st = "none"
        else:
            st = finance_status(c - p)
        out.append({"s": s, "charged": c, "paid": p, "balance": c - p, "status": st})
    return out
