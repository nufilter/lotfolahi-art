"""بخش حضور و غیاب: کلاس‌های امروز، آمار هر کلاس، کارنامه‌ی حضور، و دید هنرجو."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import ClassGroup, ClassSession, Attendance, Enrollment
from ..security import current_user, Forbidden
from ..web import render
from . import shared

router = APIRouter()


def _rate(counts):
    total = sum(counts.values())
    if not total:
        return None
    return round((counts.get("present", 0) + counts.get("late", 0)) * 100 / total)


def take_url(user, k):
    return f"/teacher/classes/{k.id}/attendance" if user.role == "teacher" else f"/office/classes/{k.id}/attendance"


@router.get("/attendance")
def attendance_home(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    if user.role == "student":
        return _student_view(request, db, user)
    q = select(ClassGroup).options(selectinload(ClassGroup.enrollments), selectinload(ClassGroup.teacher),
                                   selectinload(ClassGroup.sessions)) \
        .where(ClassGroup.status.in_(["open", "running"])).order_by(ClassGroup.title)
    if user.role == "teacher":
        q = q.where(ClassGroup.teacher_id == user.id)
    classes = db.scalars(q).all()
    rows = []
    for k in classes:
        summ = shared.attendance_summary(db, k.id)
        agg = {}
        for c in summ.values():
            for st, n in c.items():
                agg[st] = agg.get(st, 0) + n
        rows.append({"k": k, "rate": _rate(agg), "absent": agg.get("absent", 0),
                     "held": sum(1 for s in k.sessions if s.status == "held"),
                     "students": sum(1 for e in k.enrollments if e.status == "active"), "url": take_url(user, k)})
    today = shared.todays_classes(db, user.id if user.role == "teacher" else None)
    return render(request, "attendance/home.html", {"rows": rows, "today": today, "take_url": take_url})


def _student_view(request, db, user):
    s = user.student
    if not s:
        raise Forbidden("حساب شما به پرونده‌ی هنرجویی متصل نیست.")
    ens = db.scalars(select(Enrollment).options(selectinload(Enrollment.klass))
                     .where(Enrollment.student_id == s.id, Enrollment.status != "withdrawn")).all()
    cls = []
    for e in ens:
        c = shared.attendance_summary(db, e.class_id).get(s.id, {})
        cls.append({"e": e, "c": c, "rate": _rate(c)})
    recent = db.execute(select(ClassSession, Attendance)
                        .join(Attendance, (Attendance.session_id == ClassSession.id) & (Attendance.student_id == s.id))
                        .options(selectinload(ClassSession.klass))
                        .order_by(ClassSession.date.desc()).limit(30)).all()
    return render(request, "attendance/student.html", {"cls": cls, "recent": recent})


@router.get("/attendance/class/{cid}")
def attendance_matrix(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    if user.role == "student":
        raise Forbidden()
    k = shared.get_class(db, cid, user)
    sessions = db.scalars(select(ClassSession).where(ClassSession.class_id == k.id)
                          .order_by(ClassSession.date.desc()).limit(14)).all()[::-1]
    marks = {}
    if sessions:
        for a in db.scalars(select(Attendance).where(Attendance.session_id.in_([x.id for x in sessions]))).all():
            marks[(a.student_id, a.session_id)] = a.status
    roster = shared.class_roster(db, k)
    summ = shared.attendance_summary(db, k.id)
    rates = {e.student_id: _rate(summ.get(e.student_id, {})) for e in roster}
    return render(request, "attendance/matrix.html", {"k": k, "sessions": sessions, "marks": marks,
                                                      "roster": roster, "summ": summ, "rates": rates,
                                                      "take": take_url(user, k)})
