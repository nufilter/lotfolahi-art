"""آزمون API اپ اندروید — پس از test_flow اجرا می‌شود و از همان داده‌ها استفاده می‌کند."""
import jdatetime
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Student, ClassGroup, Enrollment, Payment, PaymentClaim, User


class Api:
    def __init__(self, app, u=None, p=None):
        self.c = TestClient(app, raise_server_exceptions=False)
        self.h = {}
        if u:
            r = self.c.post("/api/v1/login", json={"username": u, "password": p})
            assert r.status_code == 200, r.text
            self.h = {"Authorization": "Bearer " + r.json()["token"]}

    def get(self, url, **kw):
        return self.c.get("/api/v1" + url, headers=self.h, **kw)

    def post(self, url, json=None, **kw):
        return self.c.post("/api/v1" + url, json=json if json is not None else {}, headers=self.h, **kw)

    def delete(self, url):
        return self.c.delete("/api/v1" + url, headers=self.h)


def today():
    return jdatetime.date.today().strftime("%Y/%m/%d")


def test_a_auth(app):
    a = Api(app)
    r = a.post("/login", {"username": "boss", "password": "bad"})
    assert r.status_code == 422 and "اشتباه" in r.json()["error"]
    assert a.get("/me").status_code == 401
    # CORS برای مبدأ اپ
    r = a.c.options("/api/v1/me", headers={"Origin": "https://app.lotfolahi.local",
                                           "Access-Control-Request-Method": "GET",
                                           "Access-Control-Request-Headers": "authorization"})
    assert r.headers.get("access-control-allow-origin") == "https://app.lotfolahi.local"
    r = a.c.options("/api/v1/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") != "https://evil.example"
    b = Api(app, "boss", "Boss12345")
    me = b.get("/me").json()
    assert me["user"]["role"] == "admin" and "starry" in me["themes"]
    assert b.post("/logout").status_code == 200
    assert b.get("/me").status_code == 401


def test_b_roles_and_finance_lock(app):
    sec = Api(app, "monshi", "Monshi123")
    h = sec.get("/home").json()
    assert "finance" not in h and "stats" in h
    for url in ("/finance", "/claims", "/settings/card", "/users", "/reports"):
        assert sec.get(url).status_code == 403, url
    db = SessionLocal()
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    d = sec.get(f"/students/{s1.id}").json()
    assert "ledger" not in d and "balance" not in d["enrollments"][0] and "fee" not in d["enrollments"][0]
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    assert "fee" not in sec.get(f"/classes/{k.id}").json()["class"]
    assert all("balance" not in r for r in sec.get(f"/classes/{k.id}").json()["roster"])
    adm = Api(app, "boss", "Boss12345")
    assert "ledger" in adm.get(f"/students/{s1.id}").json()
    assert adm.get("/finance").json()["totals"]["debtor"] >= 1


def test_c_notes_and_record(app):
    db = SessionLocal()
    s1 = db.query(Student).filter_by(first_name="نگار").one()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    t = Api(app, "ostad", "Ostad12345")
    r = t.post("/notes", {"student_id": s1.id, "class_id": k.id, "text": "امروز سایه‌روشن را خیلی خوب کار کرد"})
    assert r.status_code == 200, r.text
    sec = Api(app, "monshi", "Monshi123")
    assert sec.post("/notes", {"student_id": s1.id, "text": "x"}).status_code == 403
    adm = Api(app, "boss", "Boss12345")
    ids = [s.id for s in db.query(Student).filter(Student.first_name.in_(["نگار", "علی"])).all()]
    r = adm.post("/notes", {"student_ids": ids, "text": "جلسه‌ی بعد بوم ۳۰×۴۰ بیاورید"})
    assert "۲" in r.json()["message"]
    d = adm.get(f"/students/{s1.id}").json()
    texts = [it.get("text") for day in d["record"] for it in day["items"]]
    assert "امروز سایه‌روشن را خیلی خوب کار کرد" in texts
    # استاد به هنرجوی خارج از کلاسش دسترسی ندارد
    other = db.query(Student).filter_by(first_name="سوم").one()
    assert t.post("/notes", {"student_id": other.id, "text": "x"}).status_code == 403
    assert t.get(f"/students/{other.id}").status_code == 403


def test_d_card_and_claims(app):
    adm = Api(app, "boss", "Boss12345")
    assert adm.post("/settings/card", {"card_number": "6037 9911 2233 4455", "card_holder": "مهدیه لطف‌اللهی",
                                       "card_bank": "ملی"}).status_code == 200
    assert adm.post("/settings/card", {"card_number": "1234"}).status_code == 422
    db = SessionLocal()
    # یک هنرجوی فعال با حساب برای آزمون
    s2 = db.query(Student).filter_by(first_name="علی").one()
    r = adm.post(f"/students/{s2.id}/account")
    acc = r.json()
    assert "sms_text" in acc
    st = Api(app, acc["username"], acc["password"])
    assert st.get("/home").status_code == 403  # تا تغییر رمز
    assert st.post("/me/password", {"current": acc["password"], "new": "Ali123456"}).status_code == 200
    f = st.get("/my/finance").json()
    assert f["card"]["card_display"] == "6037-9911-2233-4455" and f["ledger"]["balance"] > 0
    eid = f["enrollments"][0]["id"]
    bal = f["enrollments"][0]["balance"]
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = st.c.post("/api/v1/my/claims", headers=st.h, data={"enrollment_id": eid, "amount": "500000",
                                                           "date": today(), "tracking": "123456"},
                  files={"receipt": ("r.png", png, "image/png")})
    assert r.status_code == 200, r.text
    r = st.c.post("/api/v1/my/claims", headers=st.h, data={"enrollment_id": eid, "amount": "1000",
                                                           "date": today()},
                  files={"receipt": ("r.txt", b"hello", "text/plain")})
    assert r.status_code == 422 and "JPG" in r.json()["error"]
    claims = adm.get("/claims").json()["items"]
    c = [x for x in claims if x["tracking"] == "123456"][0]
    assert c["has_receipt"]
    assert adm.get(f"/claims/{c['id']}/receipt").status_code == 200
    assert Api(app, "monshi", "Monshi123").get(f"/claims/{c['id']}/receipt").status_code == 403
    assert adm.post(f"/claims/{c['id']}/approve").status_code == 200
    assert adm.post(f"/claims/{c['id']}/approve").status_code == 422
    f2 = st.get("/my/finance").json()
    assert f2["enrollments"][0]["balance"] == bal - 500000
    assert f2["claims"][0]["status"] == "approved"
    # هنرجو به مالی دیگران دسترسی ندارد
    assert st.get("/finance").status_code == 403 and st.get("/students").status_code == 403


def test_e_daily_reports(app):
    t = Api(app, "ostad", "Ostad12345")
    assert t.post("/daily-reports", {"text": ""}).status_code == 422
    r = t.post("/daily-reports", {"text": "کلاس سیاه‌قلم برگزار شد؛ دو نفر غایب بودند."})
    assert r.status_code == 200
    assert t.post("/daily-reports", {"text": "ویرایش: سه نفر غایب"}).status_code == 200
    assert t.get("/home").json()["report_today"] == "sent"
    sec = Api(app, "monshi", "Monshi123")
    sec.post("/daily-reports", {"text": "۴ ثبت‌نام جدید"})
    adm = Api(app, "boss", "Boss12345")
    assert adm.get("/home").json()["reports_unseen"] == 2
    d = adm.get("/daily-reports").json()
    assert len(d["items"]) == 2 and d["items"][0]["text"] == "ویرایش: سه نفر غایب"
    assert any(m["name"] == "استاد دوم" for m in d["missing"])
    rid = d["items"][0]["id"]
    assert adm.post(f"/daily-reports/{rid}/seen", {"comment": "ممنون"}).status_code == 200
    assert t.post("/daily-reports", {"text": "x"}).status_code == 422  # بعد از خوانده شدن قفل است
    mine = t.get("/daily-reports").json()
    assert mine["today"]["status"] == "seen" and mine["today"]["comment"] == "ممنون"
    assert t.post(f"/daily-reports/{rid}/seen").status_code == 403
    assert Api(app, "boss", "Boss12345").post("/daily-reports", {"text": "x"}).status_code == 403


def test_f_messaging(app):
    db = SessionLocal()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    other = db.query(ClassGroup).filter_by(title="کلاس دیگر").one()
    t = Api(app, "ostad", "Ostad12345")
    keys = [x["key"] for x in t.get("/messaging").json()["targets"]]
    assert "debtors" not in keys and "all_students" not in keys
    r = t.post("/messaging/recipients", {"target": "class", "class_id": k.id}).json()
    assert len(r["recipients"]) >= 1 and r["recipients"][0]["phone"].startswith("09")
    assert t.post("/messaging/recipients", {"target": "class", "class_id": other.id}).status_code == 403
    assert t.post("/messaging/recipients", {"target": "debtors"}).status_code == 422
    adm = Api(app, "boss", "Boss12345")
    assert "balance" in adm.post("/messaging/recipients", {"target": "debtors"}).json()["recipients"][0]


def test_g_attendance_calendar_classes(app):
    db = SessionLocal()
    k = db.query(ClassGroup).filter_by(title="سیاه‌قلم عصر").one()
    t = Api(app, "ostad", "Ostad12345")
    sheet = t.get(f"/attendance/{k.id}").json()
    marks = {str(r["student_id"]): {"status": "late"} for r in sheet["roster"]}
    assert t.post(f"/attendance/{k.id}", {"date": sheet["date"], "topic": "هاشور متقاطع", "marks": marks}).status_code == 200
    assert t.get(f"/attendance/{k.id}").json()["roster"][0]["status"] == "late"
    m = t.get(f"/attendance/{k.id}/matrix").json()
    assert m["rows"] and "late" in m["rows"][0]["marks"]
    c = t.get("/calendar").json()
    assert len(c["cells"]) % 7 == 0 and "personal" in c["scopes"]
    r = t.post("/reminders", {"title": "آماده‌کردن نمایشگاه", "date": today()})
    assert r.status_code == 200
    adm = Api(app, "boss", "Boss12345")
    form = adm.get("/classes/form").json()
    r = adm.post("/classes", {"course_id": form["courses"][0]["id"], "title": "کلاس از اپ",
                              "weekdays": ["2", "4"], "start_time": "15:00", "end_time": "17:00", "capacity": "6"})
    assert r.status_code == 200, r.text
    st_list = adm.get("/students?q=سوم").json()["items"]
    r = adm.post("/enroll", {"class_id": r.json()["id"], "student_id": st_list[0]["id"], "discount": "0"})
    assert r.status_code == 200, r.text
    assert adm.get("/announcements").status_code == 200
    assert adm.get("/reports").json()["months"]


