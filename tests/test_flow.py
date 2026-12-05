"""آزمون سرتاسری: از ساخت مدیر تا پرداخت آنلاین (با درگاه شبیه‌سازی‌شده)."""
import re

from app.db import SessionLocal, init_db
from app.models import User, Student, ClassGroup, Enrollment, Payment, SmsLog, Course
from app.security import hash_password

PW = {}


def temp_pw(html):
    m = re.search(r"نام کاربری: (\S+) \| رمز موقت: ([a-z0-9]+)", html)
    assert m, "temporary password not shown"
    return m.group(1), m.group(2)


def change_pw(b, old, new):
    r = b.get("/account/password")
    assert r.status_code == 200
    r = b.post("/account/password", {"current": old, "new": new, "repeat": new})
    assert r.status_code == 200, r.text[:500]
    return r


def test_00_bootstrap():
    init_db()
    db = SessionLocal()
    db.add(User(username="boss", full_name="مدیر اصلی", role="admin", password_hash=hash_password("Boss12345")))
    db.commit()


def test_01_auth_basics(browser):
    b = browser()
    r = b.get("/admin", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    r = b.login("boss", "wrong-pass1")
    assert r.status_code == 401 and "نام کاربری یا رمز عبور اشتباه است" in r.text
    r = b.c.post("/login", data={"username": "boss", "password": "x"})
    assert r.status_code == 400 and "فرم منقضی شده" in r.text  # بدون CSRF
    r = b.login("boss", "Boss12345")
    assert r.status_code == 200 and "پنل مدیریت" in r.text
    assert b.get("/nope").status_code == 404 and "صفحه پیدا نشد" in b.get("/nope").text


def test_02_admin_creates_staff(browser):
    b = browser()
    b.login("boss", "Boss12345")
    r = b.post("/admin/users/new", {"role": "secretary", "username": "monshi", "full_name": "منشی آموزشگاه"})
    PW["monshi"] = temp_pw(r.text)[1]
    r = b.post("/admin/users/new", {"role": "teacher", "username": "ostad", "full_name": "استاد رضایی",
                                    "specialty": "طراحی"})
    PW["ostad"] = temp_pw(r.text)[1]
    r = b.post("/admin/users/new", {"role": "teacher", "username": "ostad2", "full_name": "استاد دوم"})
    PW["ostad2"] = temp_pw(r.text)[1]
    r = b.post("/admin/users/new", {"role": "teacher", "username": "ostad", "full_name": "تکراری"})
    assert r.status_code == 422 and "قبلاً استفاده شده" in r.text
    r = b.post("/admin/users/new", {"role": "teacher", "username": "x y", "full_name": "نامعتبر"})
    assert r.status_code == 422 and "نام کاربری باید" in r.text
    r = b.post("/office/courses/new", {"title": "طراحی سیاه‌قلم", "category": "طراحی", "default_fee": "2,000,000",
                                       "default_sessions": "۸"})
    assert "ثبت شد" in r.text


def test_03_secretary_flow(browser):
    b = browser()
    r = b.login("monshi", PW["monshi"])
    assert "باید رمز موقت را" in r.text  # اجبار به تغییر رمز
    assert b.get("/office", follow_redirects=False).headers["location"] == "/account/password"
    r = change_pw(b, PW["monshi"], "Monshi123")
    assert "پنل دفتر آموزشگاه" in r.text
    PW["monshi"] = "Monshi123"
    r = b.get("/admin/users")
    assert r.status_code == 403 and "دسترسی ندارید" in r.text

    # منشی شهریه نمی‌بیند و نمی‌تواند تعیین کند
    r = b.post("/office/courses/new", {"title": "درس منشی", "default_fee": "999"})
    db = SessionLocal()
    assert db.query(Course).filter_by(title="درس منشی").one().default_fee == 0
    assert "تومان" not in b.get("/office/courses").text
    course = db.query(Course).filter_by(title="طراحی سیاه‌قلم").one()
    teacher = db.query(User).filter_by(username="ostad").one()
    t2 = db.query(User).filter_by(username="ostad2").one()
    r = b.post("/office/classes/new", {"course_id": course.id, "teacher_id": teacher.id, "title": "سیاه‌قلم عصر",
                                       "weekdays": ["0", "2"], "start_time": "16:00", "end_time": "15:00",
                                       "capacity": "2"})
    assert r.status_code == 422 and "ساعت پایان باید بعد" in r.text
    r = b.post("/office/classes/new", {"course_id": course.id, "teacher_id": teacher.id, "title": "سیاه‌قلم عصر",
                                       "weekdays": ["0", "1", "2", "3", "4", "5", "6"], "start_time": "16:00",
                                       "end_time": "18:00", "capacity": "2", "start_date": "۱۴۰۳/۰۱/۰۱",
                                       "status": "running"})
    assert "ساخته شد" in r.text
    r = b.post("/office/classes/new", {"course_id": course.id, "teacher_id": t2.id, "title": "کلاس دیگر",
                                       "weekdays": ["1"], "capacity": "5"})
    db.expire_all()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    assert k.fee == 2_000_000 and k.sessions_count == 8

    r = b.post("/office/students/new", {"first_name": "نگار", "last_name": "احمدی", "phone": "۰۹۱۲۱۲۳۴۵۶۷",
                                        "national_code": "1234567890", "create_account": "1"})
    assert r.status_code == 422 and "کد ملی" in r.text
    r = b.post("/office/students/new", {"first_name": "نگار", "last_name": "احمدی", "phone": "+989121234567",
                                        "birth_date": "1385/02/30", "create_account": "1"})
    user, pw = temp_pw(r.text)
    assert user == "09121234567"
    PW["student"] = pw
    r = b.post("/office/students/new", {"first_name": "علی", "last_name": "کریمی", "phone": "09351112233"})
    r = b.post("/office/students/new", {"first_name": "مینا", "last_name": "شریفی", "phone": "0935111223"})
    assert r.status_code == 422 and "۱۱ رقم" in r.text
    r = b.post("/office/students/new", {"first_name": "سوم", "last_name": "نفر", "phone": "09350000003"})

    db.expire_all()
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    s2 = db.query(Student).filter_by(first_name="علی").one()
    s3 = db.query(Student).filter_by(first_name="سوم").one()
    r = b.post(f"/office/classes/{k.id}/enroll", {"student_id": s1.id, "discount": "200000"})
    assert "ثبت‌نام شد" in r.text and "تومان" not in r.text
    db.expire_all()
    assert db.query(Enrollment).filter_by(student_id=s1.id).one().discount == 0  # تخفیف منشی اعمال نمی‌شود
    r = b.post("/office/enroll", {"class_id": k.id, "student_id": s2.id})
    assert "ثبت‌نام شد" in r.text
    r = b.post(f"/office/classes/{k.id}/enroll", {"student_id": s1.id})
    assert r.status_code == 422 and "قبلاً" in r.text
    r = b.post(f"/office/classes/{k.id}/enroll", {"student_id": s3.id})
    assert r.status_code == 422 and "ظرفیت" in r.text

    e1 = db.query(Enrollment).filter_by(student_id=s1.id).one()
    # منشی به هیچ بخش مالی دسترسی ندارد
    for url in ("/office/payments", "/office/debts", "/office/finance", f"/office/enrollments/{e1.id}/pay"):
        assert b.get(url).status_code == 403, url
    assert b.post(f"/office/enrollments/{e1.id}/pay", {"amount": "1000"}).status_code == 403
    assert b.post(f"/office/enrollments/{e1.id}/remind").status_code == 403
    r = b.get(f"/office/students/{s1.id}")
    assert "تومان" not in r.text and "تراز" not in r.text
    assert "دریافتی" not in b.get("/office").text
    r = b.post("/office/sms", {"target": "class", "class_id": k.id, "text": "جلسه فردا لغو است"})
    assert "پیکربندی نشده" in r.text
    assert b.post("/office/sms", {"target": "debtors", "text": "x"}).status_code == 403
    r = b.get(f"/office/students?q=احمدی")
    assert "نگار احمدی" in r.text and "علی کریمی" not in r.text


def test_03b_admin_finance(browser):
    b = browser()
    b.login("boss", "Boss12345")
    db = SessionLocal()
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    e1 = db.query(Enrollment).filter_by(student_id=s1.id).one()
    r = b.post(f"/office/enrollments/{e1.id}/update", {"fee": "2000000", "discount": "200000", "status": "active"})
    assert "به‌روزرسانی شد" in r.text
    r = b.post(f"/office/enrollments/{e1.id}/pay", {"amount": "5,000,000", "method": "cash"})
    assert r.status_code == 422 and "بیشتر" in r.text
    r = b.post(f"/office/enrollments/{e1.id}/pay", {"amount": "۱٬۰۰۰٬۰۰۰", "method": "pos", "reference": "1234"})
    assert "رسید پرداخت" in r.text and "۱٬۰۰۰٬۰۰۰" in r.text and "۸۰۰٬۰۰۰" in r.text  # مانده
    r = b.get("/office/debts")
    assert "نگار احمدی" in r.text and "علی کریمی" in r.text
    r = b.get("/office/payments")
    assert "۱٬۰۰۰٬۰۰۰" in r.text
    # منشی نمی‌تواند پرداخت را حذف کند
    r = b.post(f"/office/enrollments/{e1.id}/remind", {"back": "/office/debts"})
    assert "پیکربندی نشده" in r.text
    db.expire_all()
    assert db.query(SmsLog).filter_by(status="disabled").count() == 3
    # تراز مالی
    r = b.get(f"/office/students/{s1.id}")
    assert "تراز مالی" in r.text and "بدهکار" in r.text and "۸۰۰٬۰۰۰" in r.text
    r = b.get("/office/finance?status=debtor")
    assert "نگار احمدی" in r.text and "علی کریمی" in r.text
    r = b.get("/office/finance?status=settled")
    assert "نگار احمدی" not in r.text


def test_04_teacher_flow(browser):
    b = browser()
    b.login("ostad", PW["ostad"])
    r = change_pw(b, PW["ostad"], "Ostad12345")
    assert "کلاس‌های امروز" in r.text and "سیاه‌قلم عصر" in r.text
    db = SessionLocal()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    other = db.query(ClassGroup).filter_by(title="کلاس دیگر").one()
    assert b.get(f"/teacher/classes/{other.id}").status_code == 403
    assert b.get("/office/students").status_code == 403
    r = b.get(f"/teacher/classes/{k.id}")
    assert "نگار احمدی" in r.text and "تومان" not in r.text  # استاد اطلاعات مالی نمی‌بیند
    r = b.get(f"/teacher/classes/{k.id}/attendance")
    assert r.status_code == 200
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    s2 = db.query(Student).filter_by(first_name="علی").one()
    import jdatetime
    today = jdatetime.date.today().strftime("%Y/%m/%d")
    r = b.post(f"/teacher/classes/{k.id}/attendance", {"date": today, "topic": "هاشور",
                                                       f"st_{s1.id}": "present", f"st_{s2.id}": "absent"})
    assert "ذخیره شد" in r.text and "۱ غایب" in r.text
    tomorrow = (jdatetime.date.today() + jdatetime.timedelta(days=1)).strftime("%Y/%m/%d")
    r = b.post(f"/teacher/classes/{k.id}/attendance", {"date": tomorrow})
    assert r.status_code == 422 and "آینده" in r.text
    r = b.post(f"/teacher/classes/{k.id}/evaluations", {"student_id": s1.id, "score": "25"})
    assert r.status_code == 422 and "بیشتر از ۲۰" in r.text
    r = b.post(f"/teacher/classes/{k.id}/evaluations", {"student_id": s1.id, "score": "18", "title": "تمرین ۱",
                                                        "comment": "عالی بود"})
    assert "ارزشیابی ثبت شد" in r.text
    r = b.post("/announcements", {"title": "تمرین هفته", "body": "یک طبیعت بی‌جان بکشید", "class_id": k.id})
    assert "منتشر شد" in r.text
    r = b.post("/announcements", {"title": "نفوذ", "class_id": other.id})
    assert r.status_code == 422


def test_05_admin_announcement_and_reports(browser):
    b = browser()
    b.login("boss", "Boss12345")
    b.post("/announcements", {"title": "تعطیلی کارکنان", "audience": "staff"})
    b.post("/announcements", {"title": "نمایشگاه هنرجویان", "audience": "students"})
    for url in ("/admin", "/admin/reports", "/admin/users", "/admin/settings", "/admin/audit", "/admin/backups",
                "/admin/integrations", "/admin/demo", "/admin/more", "/office/classes", "/office/courses",
                "/office/sms", "/announcements", "/account"):
        r = b.get(url)
        assert r.status_code == 200, url
    r = b.post("/admin/backups")
    assert "ساخته شد" in r.text
    name = re.search(r"artschool-backup-[\d\-]+\.tar\.gz", r.text).group(0)
    r = b.get(f"/admin/backups/{name}")
    assert r.status_code == 200 and r.content[:2] == b"\x1f\x8b"
    assert b.get("/admin/backups/../../etc/passwd").status_code == 404


def test_06_student_flow(browser):
    b = browser()
    r0 = b.login("09121234567", PW["student"])
    assert "اشتباه" not in r0.text and "تلاش" not in r0.text, re.findall(r'alert[^>]*>([^<]+)', r0.text)
    r = change_pw(b, PW["student"], "Negar1234")
    assert "سلام، نگار" in r.text and "۸۰۰٬۰۰۰" in r.text
    r = b.get("/announcements")
    assert "نمایشگاه هنرجویان" in r.text and "تمرین هفته" in r.text and "تعطیلی کارکنان" not in r.text
    db = SessionLocal()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    r = b.get(f"/student/classes/{k.id}")
    assert "عالی بود" in r.text and "حاضر" in r.text
    other = db.query(ClassGroup).filter_by(title="کلاس دیگر").one()
    assert b.get(f"/student/classes/{other.id}").status_code == 404
    r = b.get("/student/payments")
    assert "پرداخت آنلاین" not in r.text and "دفتر آموزشگاه" in r.text
    e1 = db.query(Enrollment).filter_by(class_id=k.id).first()
    r = b.post(f"/student/pay/{e1.id}", {"amount": "100000"})
    assert r.status_code == 422 and "فعال نشده" in r.text
    for u in ("/office", "/teacher", "/admin"):
        assert b.get(u).status_code == 403


def test_07_teacher_announcements_visibility(browser):
    b = browser()
    b.login("ostad", "Ostad12345")
    r = b.get("/announcements")
    assert "تعطیلی کارکنان" in r.text and "نمایشگاه هنرجویان" not in r.text


def test_08_online_payment_mocked(browser, monkeypatch):
    from app.config import settings
    from app.services import payment
    monkeypatch.setattr(settings, "PAYMENT_GATEWAY", "zarinpal")
    monkeypatch.setattr(settings, "ZARINPAL_MERCHANT_ID", "x" * 36)
    monkeypatch.setattr(payment, "request_payment", lambda *a, **k: ("A000TEST", "https://gw.example/StartPay/A000TEST"))
    monkeypatch.setattr(payment, "verify_payment", lambda amount, auth: (True, "REF777"))
    b = browser()
    b.login("09121234567", "Negar1234")
    r = b.get("/student/payments")
    assert "پرداخت آنلاین" in r.text
    db = SessionLocal()
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    e1 = db.query(Enrollment).filter_by(student_id=s1.id).one()
    r = b.post(f"/student/pay/{e1.id}", {"amount": "900000"}, follow_redirects=False)
    assert r.status_code == 422  # بیش از مانده
    r = b.post(f"/student/pay/{e1.id}", {"amount": "800000"}, follow_redirects=False)
    assert r.status_code == 303 and "StartPay" in r.headers["location"]
    from app.models import OnlinePayment
    op = db.query(OnlinePayment).order_by(OnlinePayment.id.desc()).first()
    r = b.get(f"/payment/callback?op={op.id}&Authority=WRONG&Status=OK")
    assert r.status_code == 400
    r = b.get(f"/payment/callback?op={op.id}&Authority=A000TEST&Status=OK")
    assert "REF777" in r.text
    r = b.get(f"/payment/callback?op={op.id}&Authority=A000TEST&Status=OK")
    assert "قبلاً تأیید" in r.text
    db.expire_all()
    assert db.get(Enrollment, e1.id).balance == 0
    assert db.query(Payment).filter_by(method="online").count() == 1


def test_09_demo_isolation(browser):
    b = browser()
    b.login("boss", "Boss12345")
    db = SessionLocal()
    real_students = db.query(Student).count()
    real_pay = db.query(Payment).count()
    r = b.post("/admin/demo/seed")
    assert "داده‌ی آزمایشی ساخته شد" in r.text
    r = b.get("/office/students")
    assert "آزمایشی" in r.text
    r = b.post("/admin/demo/purge", {"confirm": "نه"})
    assert r.status_code == 422
    r = b.post("/admin/demo/purge", {"confirm": "حذف"})
    assert "پاک شد" in r.text
    db.expire_all()
    assert db.query(Student).count() == real_students and db.query(Payment).count() == real_pay
    assert db.query(User).filter_by(is_demo=True).count() == 0


def test_10_deactivate_and_bruteforce(browser):
    b = browser()
    b.login("boss", "Boss12345")
    db = SessionLocal()
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    st = browser()
    st.login("09121234567", "Negar1234")
    assert st.get("/student").status_code == 200
    b.post(f"/office/students/{s1.id}/status")
    r = st.get("/student", follow_redirects=False)
    assert r.status_code == 303  # نشست قبلی باطل شد
    r = st.login("09121234567", "Negar1234")
    assert "غیرفعال" in r.text
    x = browser()
    for _ in range(5):
        x.login("ostad2", "bad-password1")
    r = x.login("ostad2", PW["ostad2"])
    assert r.status_code == 429 and "۱۵ دقیقه" in r.text
    # مدیر نمی‌تواند خودش را غیرفعال کند
    boss = db.query(User).filter_by(username="boss").one()
    r = b.post(f"/admin/users/{boss.id}/toggle")
    assert r.status_code == 422


def test_11_static_and_pwa(browser):
    b = browser()
    assert b.get("/manifest.webmanifest").json()["dir"] == "rtl"
    assert b.get("/static/css/app.css").status_code == 200
    assert b.get("/sw.js").status_code == 200
    assert b.get("/healthz").json() == {"ok": True}


def test_12_android_app_pages(browser):
    from app.config import settings
    b = browser()
    r = b.get("/app")
    assert r.status_code == 200 and "هنوز آماده نشده" in r.text
    assert b.get("/app/lotfolahi-art.apk").status_code == 404
    assert "دریافت اپ اندروید" not in b.get("/login").text
    settings.apk_dir.mkdir(parents=True, exist_ok=True)
    settings.apk_path.write_bytes(b"PK\x03\x04fake")
    settings.apk_path.with_name("lotfolahi-art.apk.json").write_text('{"version":"1.20261205.1900","url":"x"}')
    try:
        assert "دریافت اپ اندروید" in b.get("/login").text
        r = b.get("/app")
        assert "دانلود اپ" in r.text and "۱.۲۰۲۶۱۲۰۵.۱۹۰۰" in r.text
        r = b.get("/app/lotfolahi-art.apk")
        assert r.status_code == 200 and r.headers["content-type"] == "application/vnd.android.package-archive"
        r = b.c.get("/app", headers={"user-agent": "Mozilla LotfolahiArtApp/1"})
        assert "از داخل اپ" in r.text
        assert "دریافت اپ اندروید" not in b.c.get("/login", headers={"user-agent": "x LotfolahiArtApp/1"}).text
        b.login("boss", "Boss12345")
        assert b.get("/admin/app").status_code == 200
        # کلید امضا داخل پشتیبان
        keys = settings.apk_dir / "keys"
        keys.mkdir(exist_ok=True)
        (keys / "release.keystore").write_bytes(b"k")
        from app.services.backup import create_backup
        import tarfile
        with tarfile.open(create_backup()) as t:
            assert "android-keys/release.keystore" in t.getnames()
    finally:
        settings.apk_path.unlink()



def test_13_calendar_and_reminders(browser):
    import jdatetime
    today = jdatetime.date.today()
    t = today.strftime("%Y/%m/%d")
    a = browser(); a.login("boss", "Boss12345")
    r = a.get("/calendar")
    assert r.status_code == 200 and "تقویم" in r.text
    r = a.post("/calendar/reminders", {"title": "نمایشگاه پایان ترم", "date": t, "scope": "students"})
    assert "یادآوری ثبت شد" in r.text and "نمایشگاه پایان ترم" in r.text
    a.post("/calendar/reminders", {"title": "جلسه کارکنان", "date": t, "scope": "staff", "time": "09:30"})
    a.post("/calendar/reminders", {"title": "یادداشت خصوصی مدیر", "date": t})
    tch = browser(); tch.login("ostad", "Ostad12345")
    r = tch.get("/calendar")
    assert "جلسه کارکنان" in r.text and "نمایشگاه پایان ترم" not in r.text and "خصوصی مدیر" not in r.text
    assert "سیاه‌قلم عصر" in r.text  # کلاس هر روز برنامه دارد
    r = tch.post("/calendar/reminders", {"title": "برای همه", "date": t, "scope": "all"})
    assert r.status_code == 403
    r = tch.post("/calendar/reminders", {"title": "آوردن زغال", "date": t, "scope": "class",
                                         "class_id": SessionLocal().query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one().id})
    assert "یادآوری ثبت شد" in r.text
    r = tch.get("/teacher")
    assert "یادآوری‌های امروز" in r.text and "آوردن زغال" in r.text
    r = tch.get(f"/calendar?y={today.year}&m=1&d=1")
    assert "نوروز" in r.text
    assert tch.get("/calendar?y=abc&m=99").status_code == 200


def test_14_attendance_section(browser):
    tch = browser(); tch.login("ostad", "Ostad12345")
    r = tch.get("/attendance")
    assert "سیاه‌قلم عصر" in r.text and "کارنامه حضور" in r.text and "کلاس دیگر" not in r.text
    db = SessionLocal()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    other = db.query(ClassGroup).filter_by(title="کلاس دیگر").one()
    r = tch.get(f"/attendance/class/{k.id}")
    assert r.status_code == 200 and "نگار احمدی" in r.text and "✗" in r.text
    assert tch.get(f"/attendance/class/{other.id}").status_code == 403
    sec = browser(); sec.login("monshi", "Monshi123")
    assert "کلاس دیگر" in sec.get("/attendance").text


def test_15_themes(browser):
    b = browser(); b.login("boss", "Boss12345")
    r = b.post("/account/theme", {"theme": "starry"})
    assert 'data-theme="starry"' in r.text
    assert b.post("/account/theme", {"theme": "nope"}).status_code == 422
    r = b.get("/account")
    assert "شب پرستاره" in r.text and "تذهیب" in r.text
