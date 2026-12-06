import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from .config import settings, BASE_DIR
from .db import init_db, SessionLocal
from .security import LoginRequired, Forbidden, CsrfError, NotFound, _MustChangePassword, HOME_BY_ROLE
from .utils import ValidationError
from .web import render, redirect, load_brand_overrides

log = logging.getLogger("artschool")
APP_ORIGIN = "https://app.lotfolahi.local"


def _is_api(request):
    return request.url.path.startswith("/api/")


def _json_err(status, msg):
    return JSONResponse({"error": msg}, status_code=status)


def create_app():
    if not settings.SECRET_KEY:
        if settings.is_dev:
            settings.SECRET_KEY = secrets.token_urlsafe(32)
        else:
            raise RuntimeError("SECRET_KEY در فایل .env تنظیم نشده است.")

    @asynccontextmanager
    async def lifespan(_app):
        init_db()
        db = SessionLocal()
        try:
            load_brand_overrides(db)
        finally:
            db.close()
        yield

    app = FastAPI(title="Mahdieh Lotfolahi Art", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY, session_cookie="art_session",
                       max_age=settings.SESSION_HOURS * 3600, same_site="lax", https_only=settings.COOKIE_SECURE)

    app.add_middleware(GZipMiddleware, minimum_size=800)
    # اپ اندروید صفحاتش را از داخل خودش (این مبدأ ساختگی) باز می‌کند و فقط داده را از API می‌گیرد
    from starlette.middleware.cors import CORSMiddleware
    app.add_middleware(CORSMiddleware, allow_origins=[APP_ORIGIN, APP_ORIGIN.replace("https://", "http://")], allow_methods=["GET", "POST", "DELETE"],
                       allow_headers=["Authorization", "Content-Type"], max_age=86400)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/static/"):
            resp.headers.setdefault("Cache-Control", "public, max-age=604800")
        elif "text/html" in resp.headers.get("content-type", ""):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    static_dir = BASE_DIR / "app" / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    if settings.is_dev:  # پیش‌نمایش صفحات اپ اندروید در مرورگر (فقط محیط توسعه)
        app.mount("/appdev", StaticFiles(directory=str(BASE_DIR / "android" / "www"), html=True), name="appdev")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(static_dir / "favicon.ico")

    @app.get("/sw.js", include_in_schema=False)
    def sw():
        return FileResponse(static_dir / "js" / "sw.js", media_type="application/javascript")

    @app.get("/healthz", include_in_schema=False)
    def health():
        return JSONResponse({"ok": True})

    from .routers import auth, common, admin, office, teacher, student, calendar, attendance, api, extras
    for r in (auth.router, common.router, admin.router, office.router, teacher.router, student.router,
              calendar.router, attendance.router, api.router, extras.router):
        app.include_router(r)

    # ---------- خطاها به فارسی ----------
    @app.exception_handler(LoginRequired)
    async def _login_required(request: Request, exc):
        if _is_api(request):
            return _json_err(401, "لطفاً دوباره وارد شوید.")
        nxt = request.url.path if request.method == "GET" else ""
        return redirect("/login" + (f"?next={nxt}" if nxt and nxt != "/" else ""))

    @app.exception_handler(_MustChangePassword)
    async def _must_change(request: Request, exc):
        return redirect("/account/password")

    @app.exception_handler(Forbidden)
    async def _forbidden(request: Request, exc: Forbidden):
        if _is_api(request):
            return _json_err(403, exc.message)
        return render(request, "error.html", {"code": 403, "title": "دسترسی غیرمجاز", "message": exc.message}, 403)

    @app.exception_handler(NotFound)
    async def _nf(request: Request, exc: NotFound):
        if _is_api(request):
            return _json_err(404, exc.message)
        return render(request, "error.html", {"code": 404, "title": "پیدا نشد", "message": exc.message}, 404)

    @app.exception_handler(CsrfError)
    async def _csrf(request: Request, exc):
        return render(request, "error.html", {"code": 400, "title": "نشست منقضی شده",
                                              "message": "فرم منقضی شده است. لطفاً صفحه را تازه کنید و دوباره تلاش کنید."}, 400)

    @app.exception_handler(ValidationError)
    async def _val(request: Request, exc: ValidationError):
        if _is_api(request):
            return _json_err(422, str(exc))
        return render(request, "error.html", {"code": 422, "title": "اطلاعات نامعتبر", "message": str(exc)}, 422)

    @app.exception_handler(RequestValidationError)
    async def _reqval(request: Request, exc):
        if _is_api(request):
            return _json_err(422, "اطلاعات ارسال‌شده کامل یا معتبر نیست.")
        return render(request, "error.html", {"code": 422, "title": "اطلاعات نامعتبر",
                                              "message": "اطلاعات ارسال‌شده کامل یا معتبر نیست."}, 422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        msgs = {404: ("صفحه پیدا نشد", "صفحه‌ای که دنبالش بودید وجود ندارد."),
                405: ("درخواست نامعتبر", "این نوع درخواست برای این صفحه پشتیبانی نمی‌شود.")}
        title, msg = msgs.get(exc.status_code, ("خطا", "درخواست قابل انجام نیست."))
        if _is_api(request):
            return _json_err(exc.status_code, msg)
        return render(request, "error.html", {"code": exc.status_code, "title": title, "message": msg}, exc.status_code)

    @app.exception_handler(Exception)
    async def _server(request: Request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        if _is_api(request):
            return _json_err(500, "مشکلی در سامانه پیش آمد. لطفاً دوباره تلاش کنید.")
        return render(request, "error.html", {"code": 500, "title": "خطای سامانه",
                                              "message": "مشکلی در سامانه پیش آمد. لطفاً دوباره تلاش کنید؛ "
                                                         "اگر تکرار شد به مدیر سامانه اطلاع دهید."}, 500)

    return app


app = create_app()
