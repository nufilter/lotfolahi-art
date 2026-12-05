"""پشتیبان‌گیری از پایگاه داده (SQLite) با API امن backup — حین کار سرویس هم قابل اجراست."""
import sqlite3
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

from ..config import settings


def _db_path():
    url = settings.db_url
    if not url.startswith("sqlite:///"):
        raise RuntimeError("پشتیبان‌گیری داخلی فقط برای SQLite است؛ برای PostgreSQL از pg_dump استفاده کنید.")
    return Path(url.replace("sqlite:///", "", 1))


def create_backup():
    settings.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = settings.BACKUP_DIR / f"artschool-backup-{stamp}.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "artschool.db"
        src = sqlite3.connect(str(_db_path()))
        dst = sqlite3.connect(str(snap))
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        with tarfile.open(out, "w:gz") as tar:
            tar.add(snap, arcname="artschool.db")
            keys = settings.apk_dir / "keys"
            if keys.is_dir():  # کلید امضای اپ اندروید — بدون آن، آپدیت اپ روی گوشی‌ها نصب نمی‌شود
                tar.add(keys, arcname="android-keys")
    out.chmod(0o600)
    prune()
    return out


def list_backups():
    if not settings.BACKUP_DIR.exists():
        return []
    return sorted(settings.BACKUP_DIR.glob("artschool-backup-*.tar.gz"), reverse=True)


def prune():
    for old in list_backups()[settings.BACKUP_KEEP:]:
        old.unlink(missing_ok=True)


def restore_backup(archive: Path):
    target = _db_path()
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(archive, "r:gz") as tar:
            member = tar.getmember("artschool.db")
            tar.extract(member, tmp, filter="data")
            keys_dst = settings.apk_dir / "keys"
            key_members = [m for m in tar.getmembers() if m.name.startswith("android-keys/") and m.isfile()]
            if key_members and not (keys_dst / "release.keystore").exists():
                keys_dst.mkdir(parents=True, exist_ok=True)
                for m in key_members:
                    m.name = m.name.split("/", 1)[1]
                    tar.extract(m, keys_dst, filter="data")
        snap = Path(tmp) / "artschool.db"
        src = sqlite3.connect(str(snap))
        dst = sqlite3.connect(str(target))
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
