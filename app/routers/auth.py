from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..security import (get_optional_user, current_user, read_form, login_user, logout_user, verify_password,
                        hash_password, password_problem, too_many_attempts, record_attempt, client_ip, audit,
                        flash, HOME_BY_ROLE)
from ..utils import to_en_digits
from ..web import render, redirect

router = APIRouter()


def _safe_next(nxt, user):
    allowed = {"admin": ("/admin", "/office", "/announcements", "/account"),
               "secretary": ("/office", "/announcements", "/account"),
               "teacher": ("/teacher", "/announcements", "/account"),
               "student": ("/student", "/announcements", "/account")}[user.role]
    if nxt and nxt.startswith("/") and not nxt.startswith("//") and nxt.startswith(allowed):
        return nxt
    return HOME_BY_ROLE[user.role]


@router.get("/")
def index(user=Depends(get_optional_user)):
    if user:
        return redirect(HOME_BY_ROLE[user.role])
    return redirect("/login")


@router.get("/login")
def login_page(request: Request, user=Depends(get_optional_user)):
    if user:
        return redirect(HOME_BY_ROLE[user.role])
    return render(request, "login.html", {"next": request.query_params.get("next", "")})


@router.post("/login")
async def login_submit(request: Request, db: Session = Depends(get_db)):
    form = await read_form(request)
    username = to_en_digits(form.get("username", "")).strip().lower()
    password = form.get("password", "")
    nxt = form.get("next", "")
    ip = client_ip(request)
    ctx = {"next": nxt, "username": username}
    if not username or not password:
        return render(request, "login.html", {**ctx, "error": "نام کاربری و رمز عبور را وارد کنید."}, 400)
    if too_many_attempts(db, ip, username):
        return render(request, "login.html", {**ctx, "error": "تعداد تلاش‌های ناموفق زیاد بود. "
                                                            "لطفاً ۱۵ دقیقه دیگر دوباره تلاش کنید."}, 429)
    user = db.scalar(select(User).where(User.username == username))
    if not user or not verify_password(password, user.password_hash):
        record_attempt(db, ip, username, False)
        return render(request, "login.html", {**ctx, "error": "نام کاربری یا رمز عبور اشتباه است."}, 401)
    if not user.is_active:
        record_attempt(db, ip, username, False)
        return render(request, "login.html", {**ctx, "error": "حساب کاربری شما غیرفعال است. با آموزشگاه تماس بگیرید."}, 403)
    record_attempt(db, ip, username, True)
    user.last_login_at = datetime.now()
    audit(db, request, user, "login")
    db.commit()
    login_user(request, user)
    if user.must_change_password:
        return redirect("/account/password")
    return redirect(_safe_next(nxt, user))


@router.post("/logout")
async def logout(request: Request):
    await read_form(request)
    logout_user(request)
    return redirect("/login")


@router.get("/account")
def account(request: Request, user=Depends(current_user)):
    return render(request, "account.html", {})


@router.get("/account/password")
def password_page(request: Request, user=Depends(get_optional_user)):
    if not user:
        return redirect("/login")
    return render(request, "password.html", {"forced": user.must_change_password})


@router.post("/account/password")
async def password_submit(request: Request, db: Session = Depends(get_db), user=Depends(get_optional_user)):
    if not user:
        return redirect("/login")
    form = await read_form(request)
    cur, new, rep = form.get("current", ""), form.get("new", ""), form.get("repeat", "")
    err = None
    if not verify_password(cur, user.password_hash):
        err = "رمز عبور فعلی اشتباه است."
    elif new != rep:
        err = "رمز جدید و تکرار آن یکسان نیستند."
    elif new == cur:
        err = "رمز جدید باید با رمز فعلی متفاوت باشد."
    else:
        err = password_problem(new)
    if err:
        return render(request, "password.html", {"forced": user.must_change_password, "error": err}, 400)
    user.password_hash = hash_password(new)
    user.must_change_password = False
    user.session_version += 1
    audit(db, request, user, "password_change")
    db.commit()
    login_user(request, user)
    flash(request, "رمز عبور با موفقیت تغییر کرد.")
    return redirect(HOME_BY_ROLE[user.role])


@router.post("/account/theme")
async def set_theme(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    from ..web import THEMES
    from ..utils import ValidationError
    form = await read_form(request)
    t = form.get("theme", "")
    if t not in THEMES:
        raise ValidationError("تم انتخاب‌شده معتبر نیست.")
    user.theme = t
    db.commit()
    flash(request, f"تم «{THEMES[t][0]}» فعال شد.")
    resp = redirect("/account#themes")
    resp.set_cookie("art_theme", t, max_age=3600 * 24 * 365, samesite="lax")
    return resp
