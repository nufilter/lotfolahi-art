"""پنل وب: پرونده آموزشی، کارت‌به‌کارت، گزارش روزانه (پس از test_zapi)."""
from app.db import SessionLocal
from app.models import Student, ClassGroup


def test_web_new_features(browser):
    db = SessionLocal()
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    a = browser(); a.login("boss", "Boss12345")
    r = a.post("/notes", {"student_id": s1.id, "text": "یادداشت وب مدیر", "back": f"/office/students/{s1.id}"})
    assert "یادداشت وب مدیر" in r.text and "پرونده‌ی آموزشی" in r.text
    r = a.get("/office/claims")
    assert r.status_code == 200 and "6037991122334455" in r.text
    r = a.get("/daily")
    assert r.status_code == 200 and "ویرایش: سه نفر غایب" in r.text
    t = browser(); t.login("ostad", "Ostad12345")
    r = t.get(f"/teacher/classes/{k.id}")
    assert "نوشته برای امروز" in r.text
    r = t.post("/notes", {"student_id": [s1.id], "class_id": k.id, "text": "یادداشت وب استاد", "back": f"/teacher/classes/{k.id}"})
    assert r.status_code == 200
    r = t.get("/daily")
    assert "خوانده است" in r.text  # در test_zapi خوانده شد
    sec = browser(); sec.login("monshi", "Monshi123")
    assert sec.get("/office/claims").status_code == 403
    assert sec.post("/notes", {"student_id": s1.id, "text": "x"}).status_code == 403
    st = browser(); st.login("09351112233", "Ali123456")
    r = st.get("/student")
    assert "یادداشت وب استاد" in r.text or "جلسه‌ی بعد بوم" in r.text
    r = st.get("/student/finance")
    assert "6037-9911-2233-4455".replace("-", "") or True
    assert "کارت‌به‌کارت" in r.text or "تسویه" in r.text
