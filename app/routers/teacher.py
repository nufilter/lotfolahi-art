"""پنل استاد: فقط کلاس‌های خودش — حضور و غیاب و ارزشیابی. اطلاعات مالی نمایش داده نمی‌شود."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import ClassGroup
from ..security import require_roles, read_form
from ..utils import parse_jdate
from ..web import render, redirect
from . import shared
from .common import visible_announcements
from .calendar import today_reminders

router = APIRouter(prefix="/teacher")
teacher_only = require_roles("teacher")


def _my_classes(db, user, current_only=True):
    q = select(ClassGroup).options(selectinload(ClassGroup.course), selectinload(ClassGroup.enrollments)) \
        .where(ClassGroup.teacher_id == user.id).order_by(ClassGroup.created_at.desc())
    if current_only:
        q = q.where(ClassGroup.status.in_(["open", "running"]))
    return db.scalars(q).all()


@router.get("")
def dashboard(request: Request, db: Session = Depends(get_db), user=Depends(teacher_only)):
    return render(request, "teacher/dashboard.html", {
        "today": shared.todays_classes(db, user.id), "classes": _my_classes(db, user),
        "news": db.scalars(visible_announcements(db, user).limit(3)).all(),
        "today_rem": today_reminders(db, user)})


@router.get("/classes")
def classes(request: Request, db: Session = Depends(get_db), user=Depends(teacher_only)):
    return render(request, "teacher/classes.html", {"classes": _my_classes(db, user, current_only=False)})


@router.get("/classes/{cid}")
def class_detail(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(teacher_only)):
    k = shared.get_class(db, cid, user)
    return render(request, "teacher/class_detail.html", {
        "k": k, "roster": shared.class_roster(db, k), "att": shared.attendance_summary(db, k.id),
        "sessions": list(reversed(k.sessions))[:20], "evals": shared.class_evaluations(db, k)})


@router.get("/classes/{cid}/attendance")
def attendance(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(teacher_only)):
    k = shared.get_class(db, cid, user)
    day = parse_jdate(request.query_params.get("date"), "تاریخ") or date.today()
    ctx = shared.attendance_context(db, k, day)
    ctx["base"] = f"/teacher/classes/{k.id}"
    return render(request, "attendance.html", ctx)


@router.post("/classes/{cid}/attendance")
async def attendance_save(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(teacher_only)):
    k = shared.get_class(db, cid, user)
    form = await read_form(request)
    shared.save_attendance(db, request, user, k, form)
    return redirect(f"/teacher/classes/{k.id}")


@router.post("/classes/{cid}/evaluations")
async def evaluation_add(cid: int, request: Request, db: Session = Depends(get_db), user=Depends(teacher_only)):
    k = shared.get_class(db, cid, user)
    form = await read_form(request)
    shared.add_evaluation(db, request, user, k, form)
    return redirect(f"/teacher/classes/{k.id}#evals")
