"""احراز هویت، سطح دسترسی، CSRF و محدودیت تلاش ورود."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import Depends, Request
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .db import get_db
from .models import User, LoginAttempt, AuditLog

PBKDF2_ITER = 240_000
HOME_BY_ROLE = {"admin": "/admin", "secretary": "/office", "teacher": "/teacher", "student": "/student"}


def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), PBKDF2_ITER)
    return f"pbkdf2_sha256${PBKDF2_ITER}${salt}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, it, salt, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it))
        return hmac.compare_digest(dk.hex(), h)
    except Exception:
        return False


def password_problem(pw: str):
    if len(pw) < 8:
        return "رمز عبور باید حداقل ۸ کاراکتر باشد."
    if pw.isdigit() or pw.isalpha():
        return "رمز عبور باید ترکیبی از حرف و عدد باشد."
    return None


def random_password(n=10):
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    while True:
        p = "".join(secrets.choice(alphabet) for _ in range(n))
        if not password_problem(p):
            return p


# ---------- استثناها ----------
class LoginRequired(Exception):
    pass


class Forbidden(Exception):
    def __init__(self, message="شما به این بخش دسترسی ندارید."):
        self.message = message


class CsrfError(Exception):
    pass


class NotFound(Exception):
    def __init__(self, message="مورد درخواستی پیدا نشد."):
        self.message = message


# ---------- نشست ----------
def client_ip(request: Request):
    # پشت nginx، uvicorn با --proxy-headers آی‌پی واقعی را در request.client می‌گذارد؛
    # هدرهای ارسالی کاربر مستقیماً اعتماد نمی‌شوند.
    return request.client.host if request.client else ""


def csrf_token(request: Request):
    if "session" not in request.scope:
        return ""
    tok = request.session.get("csrf")
    if not tok:
        tok = secrets.token_urlsafe(24)
        request.session["csrf"] = tok
    return tok


async def read_form(request: Request):
    form = await request.form()
    sent = form.get("csrf_token", "")
    if not sent or not hmac.compare_digest(str(sent), request.session.get("csrf", "")):
        raise CsrfError()
    return form


def flash(request: Request, message: str, kind: str = "success"):
    request.session.setdefault("flash", []).append({"m": message, "k": kind})


def pop_flashes(request: Request):
    if "session" not in request.scope:
        return []
    return request.session.pop("flash", [])


def login_user(request: Request, user: User):
    request.session.clear()
    request.session["uid"] = user.id
    request.session["sv"] = user.session_version
    request.session["ts"] = datetime.now().timestamp()
    csrf_token(request)


def logout_user(request: Request):
    request.session.clear()


def get_optional_user(request: Request, db: Session = Depends(get_db)):
    from .config import settings
    uid = request.session.get("uid")
    if not uid:
        return None
    ts = request.session.get("ts", 0)
    if datetime.now().timestamp() - ts > settings.SESSION_HOURS * 3600:
        request.session.clear()
        return None
    user = db.get(User, uid)
    if not user or not user.is_active or request.session.get("sv") != user.session_version:
        request.session.clear()
        return None
    request.state.user = user
    return user


def current_user(request: Request, user=Depends(get_optional_user)):
    if not user:
        raise LoginRequired()
    if user.must_change_password and request.url.path not in ("/account/password", "/logout"):
        raise _MustChangePassword()
    return user


class _MustChangePassword(Exception):
    pass


def require_roles(*roles):
    def dep(user: User = Depends(current_user)):
        if user.role not in roles:
            raise Forbidden()
        return user
    return dep


# ---------- محدودیت تلاش ورود ----------
MAX_FAILS_PER_IP = 10
MAX_FAILS_PER_USER = 5
WINDOW_MIN = 15


def too_many_attempts(db: Session, ip: str, username: str):
    since = datetime.now() - timedelta(minutes=WINDOW_MIN)
    by_ip = db.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.ip == ip, LoginAttempt.success.is_(False), LoginAttempt.created_at > since))
    by_user = db.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.username == username, LoginAttempt.success.is_(False), LoginAttempt.created_at > since))
    return by_ip >= MAX_FAILS_PER_IP or by_user >= MAX_FAILS_PER_USER


def record_attempt(db: Session, ip: str, username: str, success: bool):
    db.add(LoginAttempt(ip=ip, username=username[:64], success=success))
    if success:
        # پاک‌کردن رکوردهای قدیمی
        db.query(LoginAttempt).filter(LoginAttempt.created_at < datetime.now() - timedelta(days=7)).delete()
    db.commit()


def audit(db: Session, request: Request, user, action: str, details: str = ""):
    db.add(AuditLog(user_id=user.id if user else None, action=action, details=details[:500],
                    ip=client_ip(request) if request else ""))
