#!/usr/bin/env bash
# اجرای محلی در حالت توسعه با داده و حساب‌های آزمایشی.
# حساب‌ها فقط در خروجی همین اسکریپت نمایش داده می‌شوند و همه با برچسب «آزمایشی» ساخته می‌شوند.
set -e
cd "$(dirname "$0")/.."
export APP_ENV=development DATA_DIR="$PWD/data-dev" BACKUP_DIR="$PWD/data-dev/backups" ART_ENV_FILE=/dev/null
export SECRET_KEY="dev-only-$(whoami)"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q -r requirements.txt
if ! venv/bin/python cli.py list-admins | grep -q demo_admin; then
  DEMO_PW="Demo-admin-1405" venv/bin/python cli.py create-admin --username demo_admin --name "مدیر آزمایشی" --password-env DEMO_PW --demo
  venv/bin/python cli.py seed-demo
  echo
  echo "حساب مدیر آزمایشی (فقط محیط توسعه):  demo_admin  /  Demo-admin-1405"
fi
echo "→ http://localhost:8000"
exec venv/bin/uvicorn app.main:app --reload --port 8000
