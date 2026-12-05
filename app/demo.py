"""داده‌های آزمایشی — همه با is_demo=True و برچسب «آزمایشی» ساخته می‌شوند و با یک دستور پاک می‌شوند."""
import random
from datetime import date, datetime, timedelta

from sqlalchemy import select, delete

from .models import (User, Student, Course, ClassGroup, Enrollment, Payment, Announcement, ClassSession,
                     Attendance, Evaluation, OnlinePayment)
from .security import hash_password, random_password
from .utils import weekday_index

TAG = " (آزمایشی)"


def seed_demo(db):
    if db.scalar(select(Student).where(Student.is_demo.is_(True)).limit(1)):
        raise ValueError("داده‌ی آزمایشی از قبل وجود دارد. ابتدا آن را پاک کنید.")
    rnd = random.Random(7)
    creds = []

    teachers = []
    for i, (name, spec) in enumerate([("استاد نمونه یک", "نقاشی رنگ روغن"), ("استاد نمونه دو", "طراحی و سیاه‌قلم")], 1):
        pw = random_password()
        t = User(username=f"demo_teacher{i}", password_hash=hash_password(pw), full_name=name + TAG,
                 role="teacher", specialty=spec, is_demo=True, phone=f"0990000000{i}")
        db.add(t)
        teachers.append(t)
        creds.append((t.username, pw, "استاد"))
    db.flush()

    courses = [Course(title="نقاشی رنگ روغن" + TAG, category="نقاشی", level="مقدماتی", default_fee=1_800_000,
                      default_sessions=8, is_demo=True),
               Course(title="طراحی سیاه‌قلم" + TAG, category="طراحی", level="مقدماتی", default_fee=1_500_000,
                      default_sessions=8, is_demo=True),
               Course(title="آبرنگ کودکان" + TAG, category="کودک", level="۷ تا ۱۲ سال", default_fee=1_200_000,
                      default_sessions=10, is_demo=True)]
    db.add_all(courses)
    db.flush()

    today = date.today()
    wd = weekday_index(today)
    start = today - timedelta(days=21)
    classes = [
        ClassGroup(course_id=courses[0].id, teacher_id=teachers[0].id, title="رنگ روغن — گروه عصر" + TAG,
                   weekdays=f"{wd},{(wd + 3) % 7}", start_time="16:00", end_time="18:00", start_date=start,
                   capacity=8, fee=1_800_000, sessions_count=8, room="کلاس ۱", status="running", is_demo=True),
        ClassGroup(course_id=courses[1].id, teacher_id=teachers[1].id, title="سیاه‌قلم — گروه صبح" + TAG,
                   weekdays=f"{(wd + 1) % 7},{(wd + 4) % 7}", start_time="10:00", end_time="12:00", start_date=start,
                   capacity=10, fee=1_500_000, sessions_count=8, room="کلاس ۲", status="running", is_demo=True),
        ClassGroup(course_id=courses[2].id, teacher_id=teachers[0].id, title="آبرنگ کودکان" + TAG,
                   weekdays=f"{(wd + 2) % 7}", start_time="17:00", end_time="18:30",
                   start_date=today + timedelta(days=10), capacity=12, fee=1_200_000, sessions_count=10,
                   status="open", is_demo=True),
    ]
    db.add_all(classes)
    db.flush()

    first = ["سارا", "مریم", "علی", "زهرا", "رضا", "نگار", "پارسا", "هستی", "آرمان", "یاسمن"]
    students = []
    for i, fn in enumerate(first, 1):
        s = Student(first_name=fn, last_name="نمونه" + TAG, phone=f"0991{i:07d}", is_demo=True,
                    guardian_name="ولی آزمایشی" if i > 7 else "")
        db.add(s)
        students.append(s)
    db.flush()
    for s in students[:2]:
        pw = random_password()
        u = User(username=s.phone, password_hash=hash_password(pw), full_name=s.full_name, phone=s.phone,
                 role="student", is_demo=True)
        db.add(u)
        db.flush()
        s.user_id = u.id
        creds.append((u.username, pw, "هنرجو"))

    for idx, s in enumerate(students):
        k = classes[0] if idx < 6 else classes[1]
        e = Enrollment(student_id=s.id, class_id=k.id, fee=k.fee, discount=200_000 if idx == 3 else 0, is_demo=True)
        db.add(e)
        db.flush()
        paid = [k.fee, k.fee // 2, 0][idx % 3]
        if paid:
            db.add(Payment(enrollment_id=e.id, amount=paid, method=rnd.choice(["cash", "card", "pos"]),
                           paid_at=datetime.now() - timedelta(days=rnd.randint(0, 20)), is_demo=True,
                           note="پرداخت آزمایشی"))
    if len(students) > 6:
        db.add(Enrollment(student_id=students[0].id, class_id=classes[2].id, fee=classes[2].fee, is_demo=True))
    db.flush()

    # چند جلسه‌ی گذشته با حضور و غیاب
    for k in classes[:2]:
        days = [int(x) for x in k.weekdays.split(",")]
        d = k.start_date
        while d < today:
            if weekday_index(d) in days:
                sess = ClassSession(class_id=k.id, date=d, topic="جلسه‌ی آزمایشی", created_by=k.teacher_id)
                db.add(sess)
                db.flush()
                for e in k.enrollments:
                    db.add(Attendance(session_id=sess.id, student_id=e.student_id,
                                      status=rnd.choices(["present", "absent", "late"], [8, 1, 1])[0]))
            d += timedelta(days=1)
    db.add(Evaluation(student_id=students[0].id, class_id=classes[0].id, teacher_id=teachers[0].id,
                      title="تمرین طبیعت بی‌جان", score=18, comment="ترکیب‌بندی خوب؛ روی سایه‌ها بیشتر کار شود."))
    db.add(Announcement(title="اطلاعیه‌ی آزمایشی", body="این یک اطلاعیه‌ی نمونه برای بررسی سامانه است.",
                        audience="all", is_demo=True))
    db.commit()
    return creds


def purge_demo(db):
    demo_classes = select(ClassGroup.id).where(ClassGroup.is_demo.is_(True))
    demo_students = select(Student.id).where(Student.is_demo.is_(True))
    demo_enr = select(Enrollment.id).where((Enrollment.is_demo.is_(True)) |
                                           (Enrollment.class_id.in_(demo_classes)) |
                                           (Enrollment.student_id.in_(demo_students)))
    counts = {}
    db.execute(delete(OnlinePayment).where(OnlinePayment.enrollment_id.in_(demo_enr)))
    counts["payments"] = db.execute(delete(Payment).where(Payment.enrollment_id.in_(demo_enr))).rowcount
    db.execute(delete(Evaluation).where(Evaluation.class_id.in_(demo_classes) | Evaluation.student_id.in_(demo_students)))
    db.execute(delete(Attendance).where(Attendance.student_id.in_(demo_students)))
    db.execute(delete(Attendance).where(Attendance.session_id.in_(
        select(ClassSession.id).where(ClassSession.class_id.in_(demo_classes)))))
    db.execute(delete(ClassSession).where(ClassSession.class_id.in_(demo_classes)))
    counts["enrollments"] = db.execute(delete(Enrollment).where(Enrollment.id.in_(demo_enr))).rowcount
    db.execute(delete(Announcement).where(Announcement.is_demo.is_(True) | Announcement.class_id.in_(demo_classes)))
    counts["classes"] = db.execute(delete(ClassGroup).where(ClassGroup.is_demo.is_(True))).rowcount
    counts["students"] = db.execute(delete(Student).where(Student.is_demo.is_(True))).rowcount
    used = select(ClassGroup.course_id)
    counts["courses"] = db.execute(delete(Course).where(Course.is_demo.is_(True), Course.id.not_in(used))).rowcount
    # کلاس‌های واقعیِ متعلق به استاد آزمایشی، بدون استاد می‌شوند
    demo_users = select(User.id).where(User.is_demo.is_(True))
    db.query(ClassGroup).filter(ClassGroup.teacher_id.in_(demo_users)).update({ClassGroup.teacher_id: None},
                                                                              synchronize_session=False)
    counts["users"] = db.execute(delete(User).where(User.is_demo.is_(True))).rowcount
    db.commit()
    return counts
