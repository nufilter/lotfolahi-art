from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from .config import settings

_url = settings.db_url
_connect_args = {"check_same_thread": False, "timeout": 30} if _url.startswith("sqlite") else {}
engine = create_engine(_url, connect_args=_connect_args, pool_pre_ping=True)

if _url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate():
    """افزودن ستون‌های جدید به جدول‌های موجود (create_all ستون اضافه نمی‌کند)."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    if "users" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("users")}
        if "theme" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN theme VARCHAR(20) DEFAULT ''"))


def init_db():
    from . import models  # noqa: F401
    _migrate()
    Base.metadata.create_all(bind=engine)
    from .models import Setting
    db = SessionLocal()
    try:
        if not db.get(Setting, "schema_version"):
            db.add(Setting(key="schema_version", value="2"))
        else:
            db.get(Setting, "schema_version").value = "2"
        db.commit()
    finally:
        db.close()
