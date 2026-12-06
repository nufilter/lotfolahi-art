"""تقویم شمسی با برنامه‌ی کلاس‌ها و یادآوری‌ها (شخصی یا مشترک)."""
from datetime import date, timedelta

import jdatetime
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, or_, and_
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Reminder, ClassGroup, Enrollment
from ..security import current_user, read_form, flash, audit, NotFound, Forbidden
from ..utils import (ValidationError, require_text, opt_text, parse_jdate, parse_time, weekday_index, MONTHS,
                     WEEKDAYS, fa, to_en_digits)
from ..web import render, redirect

router = APIRouter()

# تعطیلات رسمی ثابتِ شمسی (تعطیلات قمری هر سال جابه‌جا می‌شوند و این‌جا نیستند)
SOLAR_HOLIDAYS = {(1, 1): "نوروز", (1, 2): "نوروز", (1, 3): "نوروز", (1, 4): "نوروز",
                  (1, 12): "روز جمهوری اسلامی", (1, 13): "سیزده‌به‌در", (3, 14): "رحلت امام خمینی",
                  (3, 15): "قیام ۱۵ خرداد", (11, 22): "پیروزی انقلاب", (12, 29): "ملی شدن صنعت نفت"}

SCOPES = {"personal": "فقط خودم", "all": "همه", "staff": "کارکنان", "students": "همه هنرجویان", "class": "یک کلاس"}


def user_class_ids(db: Session, user):
    if user.role == "teacher":
        return set(db.scalars(select(ClassGroup.id).where(ClassGroup.teacher_id == user.id)).all())
    if user.role == "student":
        sid = user.student.id if user.student else -1
        return set(db.scalars(select(Enrollment.class_id).where(Enrollment.student_id == sid,
                                                                Enrollment.status != "withdrawn")).all())
    return None  # همه‌ی کلاس‌ها


def visible_reminders(db: Session, user, start: date, end: date):
    q = select(Reminder).options(selectinload(Reminder.klass), selectinload(Reminder.owner)) \
        .where(Reminder.date >= start, Reminder.date <= end)
    mine = Reminder.owner_id == user.id
    if user.role in ("admin", "secretary"):
        cond = or_(mine, Reminder.scope != "personal")
    else:
        cids = list(user_class_ids(db, user) or [])
        groups = ["all", "staff"] if user.role == "teacher" else ["all", "students"]
        cond = or_(mine, Reminder.scope.in_(groups), and_(Reminder.scope == "class", Reminder.class_id.in_(cids)))
    return db.scalars(q.where(cond).order_by(Reminder.date, Reminder.time)).all()


def today_reminders(db: Session, user):
    t = date.today()
    return visible_reminders(db, user, t, t)


def schedule_classes(db: Session, user):
    q = select(ClassGroup).options(selectinload(ClassGroup.teacher)).where(ClassGroup.status.in_(["open", "running"]))
    ids = user_class_ids(db, user)
    if ids is not None:
        q = q.where(ClassGroup.id.in_(list(ids) or [-1]))
    return db.scalars(q).all()


def classes_on(classes, d: date):
    wd = str(weekday_index(d))
    out = [k for k in classes if wd in (k.weekdays or "").split(",")
           and (not k.start_date or k.start_date <= d) and (not k.end_date or k.end_date >= d)]
    return sorted(out, key=lambda k: k.start_time or "")


def can_share(user, scope):
    if scope == "personal":
        return True
    if scope in ("all", "staff", "students"):
        return user.role in ("admin", "secretary")
    if scope == "class":
        return user.role in ("admin", "secretary", "teacher")
    return False


def _int(v, d):
    try:
        return int(to_en_digits(v or ""))
    except ValueError:
        return d


def month_data(db: Session, user, y=None, m=None, d=None):
    today = jdatetime.date.today()
    y = _int(y, today.year)
    m = _int(m, today.month)
    if not (1 <= m <= 12) or not (1300 <= y <= 1500):
        y, m = today.year, today.month
    first = jdatetime.date(y, m, 1)
    nxt = jdatetime.date(y + (m == 12), m % 12 + 1, 1)
    ndays = (nxt.togregorian() - first.togregorian()).days
    d_sel = _int(d, today.day if (y, m) == (today.year, today.month) else 1)
    d_sel = min(max(d_sel, 1), ndays)

    g_start = first.togregorian()
    g_end = g_start + timedelta(days=ndays - 1)
    rems = visible_reminders(db, user, g_start, g_end)
    by_day = {}
    for r in rems:
        by_day.setdefault(jdatetime.date.fromgregorian(date=r.date).day, []).append(r)
    classes = schedule_classes(db, user)

    cells = [None] * first.weekday()  # jdatetime: شنبه = ۰
    for dd in range(1, ndays + 1):
        g = g_start + timedelta(days=dd - 1)
        cells.append({"d": dd, "today": (y, m, dd) == (today.year, today.month, today.day),
                      "fri": weekday_index(g) == 6, "holiday": SOLAR_HOLIDAYS.get((m, dd)),
                      "rem": len(by_day.get(dd, [])), "cls": len(classes_on(classes, g)) > 0})
    while len(cells) % 7:
        cells.append(None)

    sel_g = g_start + timedelta(days=d_sel - 1)
    upcoming = visible_reminders(db, user, date.today(), date.today() + timedelta(days=14))
    prev_y, prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
    next_y, next_m = (y + 1, 1) if m == 12 else (y, m + 1)
    share_classes = classes if user.role in ("admin", "secretary", "teacher") else []
    return {
        "y": y, "m": m, "month_name": MONTHS[m - 1], "cells": cells, "d_sel": d_sel,
        "sel_g": sel_g, "sel_j": jdatetime.date(y, m, d_sel), "sel_holiday": SOLAR_HOLIDAYS.get((m, d_sel)),
        "sel_rems": by_day.get(d_sel, []), "sel_classes": classes_on(classes, sel_g),
        "upcoming": upcoming, "prev": (prev_y, prev_m), "next": (next_y, next_m),
        "today_j": today, "scopes": {k: v for k, v in SCOPES.items() if can_share(user, k)},
        "share_classes": share_classes, "weekday_names": WEEKDAYS}


def create_reminder(db: Session, user, form):
    day = parse_jdate(form.get("date"), "تاریخ", required=True)
    title = require_text(form.get("title"), "عنوان یادآوری", 160)
    scope = form.get("scope") or "personal"
    if scope not in SCOPES or not can_share(user, scope):
        raise Forbidden("شما اجازه‌ی ساخت این نوع یادآوری را ندارید.")
    class_id = None
    if scope == "class":
        class_id = _int(form.get("class_id"), 0)
        allowed = {k.id for k in schedule_classes(db, user)}
        if user.role in ("admin", "secretary"):
            allowed |= set(db.scalars(select(ClassGroup.id)).all())
        if class_id not in allowed:
            raise ValidationError("کلاس را انتخاب کنید.")
    r = Reminder(owner_id=user.id, title=title, note=opt_text(form.get("note"), 2000), date=day,
                 time=parse_time(form.get("time"), "ساعت"), scope=scope, class_id=class_id, is_demo=user.is_demo)
    db.add(r)
    return r


def delete_reminder(db: Session, user, rid: int):
    r = db.get(Reminder, rid)
    if not r:
        raise NotFound("یادآوری پیدا نشد.")
    if r.owner_id != user.id and user.role != "admin":
        raise Forbidden("فقط سازنده‌ی یادآوری یا مدیر می‌تواند آن را حذف کند.")
    db.delete(r)
    return r


@router.get("/calendar")
def calendar(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    q = request.query_params
    return render(request, "calendar.html", month_data(db, user, q.get("y"), q.get("m"), q.get("d")))


@router.post("/calendar/reminders")
async def reminder_create(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    form = await read_form(request)
    r = create_reminder(db, user, form)
    if r.scope != "personal":
        audit(db, request, user, "reminder_shared", f"{r.scope}: {r.title}")
    db.commit()
    flash(request, "یادآوری ثبت شد.")
    j = jdatetime.date.fromgregorian(date=r.date)
    return redirect(f"/calendar?y={j.year}&m={j.month}&d={j.day}")


@router.post("/calendar/reminders/{rid}/delete")
async def reminder_delete(rid: int, request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    await read_form(request)
    r = delete_reminder(db, user, rid)
    j = jdatetime.date.fromgregorian(date=r.date)
    db.commit()
    flash(request, "یادآوری حذف شد.")
    return redirect(f"/calendar?y={j.year}&m={j.month}&d={j.day}")
