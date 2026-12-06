#!/usr/bin/env bash
# نصب / به‌روزرسانی سامانه آموزشگاه هنرهای تجسمی مهدیه لطف‌اللهی
# اجرا (روی Ubuntu 22.04/24.04 یا Debian 12، با کاربر root):
#   bash <(curl -fsSL https://raw.githubusercontent.com/nufilter/lotfolahi-art/main/install.sh)
set -euo pipefail

# برای مخزن خصوصی: قبل از دستور نصب بنویسید  export GH_TOKEN=توکن_گیت‌هاب
if [ -n "${GH_TOKEN:-}" ]; then
  REPO="${ART_REPO:-https://x-access-token:${GH_TOKEN}@github.com/nufilter/lotfolahi-art.git}"
else
  REPO="${ART_REPO:-https://github.com/nufilter/lotfolahi-art.git}"
fi
BRANCH="${ART_BRANCH:-main}"
DIR="/opt/artschool"
SVC="artschool"

g(){ printf "\033[1;32m%s\033[0m\n" "$*"; }
y(){ printf "\033[1;33m%s\033[0m\n" "$*"; }
r(){ printf "\033[1;31m%s\033[0m\n" "$*"; }
ask(){ local p="$1" d="${2:-}" v; read -r -p "$p${d:+ [$d]}: " v </dev/tty || true; echo "${v:-$d}"; }

[ "$(id -u)" -eq 0 ] || { r "این اسکریپت باید با root اجرا شود (sudo -i)."; exit 1; }
command -v apt-get >/dev/null || { r "فقط Ubuntu/Debian پشتیبانی می‌شود."; exit 1; }

g "▶ نصب پیش‌نیازها…"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git sqlite3 curl ca-certificates >/dev/null

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"
if [ -f "$SELF_DIR/app/main.py" ] && [ "$SELF_DIR" != "$DIR" ]; then
  g "▶ نصب از پوشه‌ی محلی $SELF_DIR …"
  mkdir -p "$DIR"
  tar -C "$SELF_DIR" --exclude=./venv --exclude=./data --exclude=./backups --exclude=./.env -cf - . | tar -C "$DIR" -xf -
elif [ -d "$DIR/.git" ]; then
  g "▶ به‌روزرسانی کد…"
  if [ -n "${GH_TOKEN:-}" ]; then git -C "$DIR" remote set-url origin "$REPO"; fi
  git -C "$DIR" fetch -q origin "$BRANCH" || { r "دریافت کد ناموفق بود (برای مخزن خصوصی: GH_TOKEN=… artschool update)"; exit 1; }
  git -C "$DIR" reset -q --hard "origin/$BRANCH"
  if [ -n "${GH_TOKEN:-}" ]; then git -C "$DIR" remote set-url origin "${REPO/x-access-token:${GH_TOKEN}@/}"; fi
elif [ -f "$DIR/app/main.py" ]; then
  y "▶ کد موجود در $DIR استفاده می‌شود (برای نسخه‌ی جدید، فایل نصب جدید را اجرا کنید)."
else
  g "▶ دریافت کد…"
  git clone -q -b "$BRANCH" "$REPO" "$DIR"
  git -C "$DIR" remote set-url origin "${REPO/x-access-token:${GH_TOKEN:-}@/}"
fi
cd "$DIR"

g "▶ ساخت محیط پایتون…"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -r requirements.txt

# ---------- تنظیمات اولیه ----------
if [ ! -f .env ]; then
  echo
  y "— تنظیمات اولیه —"
  DOMAIN=$(ask "دامنه‌ی سامانه (مثلاً panel.example.com) — اگر فعلاً دامنه ندارید خالی بگذارید" "")
  PORT=$(ask "پورت داخلی برنامه" "8000")
  if [ -n "$DOMAIN" ]; then
    BASE="https://$DOMAIN"
  else
    IP=$(curl -4 -fsS --max-time 5 https://api.ipify.org || hostname -I | awk '{print $1}')
    BASE="http://$IP:$PORT"
  fi
  venv/bin/python cli.py gen-env --base-url "$BASE" --port "$PORT"
  echo "DOMAIN=$DOMAIN" >> .env
fi
PORT=$(grep -E '^PORT=' .env | cut -d= -f2); PORT=${PORT:-8000}
DOMAIN=$(grep -E '^DOMAIN=' .env | cut -d= -f2 || true)
mkdir -p data backups
chmod 700 data backups
venv/bin/python cli.py init

# ---------- سرویس ----------
HOST="127.0.0.1"; [ -z "$DOMAIN" ] && HOST="0.0.0.0"
cat > /etc/systemd/system/$SVC.service <<EOF
[Unit]
Description=Mahdieh Lotfolahi Art School
After=network.target

[Service]
WorkingDirectory=$DIR
Environment=TZ=Asia/Tehran
ExecStart=$DIR/venv/bin/uvicorn app.main:app --host $HOST --port $PORT --proxy-headers --forwarded-allow-ips 127.0.0.1 --workers 1
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/$SVC-backup.service <<EOF
[Unit]
Description=Art school nightly backup
[Service]
Type=oneshot
Environment=TZ=Asia/Tehran
WorkingDirectory=$DIR
ExecStart=$DIR/venv/bin/python $DIR/cli.py backup
EOF
cat > /etc/systemd/system/$SVC-backup.timer <<EOF
[Unit]
Description=Art school nightly backup timer
[Timer]
OnCalendar=*-*-* 03:00:00
Persistent=true
[Install]
WantedBy=timers.target
EOF

# ---------- دستور مدیریت ----------
cat > /usr/local/bin/artschool <<'EOF'
#!/usr/bin/env bash
DIR=/opt/artschool
case "${1:-help}" in
  update)
    # اول کد جدید گرفته می‌شود، بعد نصب‌کننده‌ی جدید اجرا می‌شود (تا دستورهای تازه هم نصب شوند)
    if [ -d "$DIR/.git" ]; then
      git -C "$DIR" fetch -q origin main && git -C "$DIR" reset -q --hard origin/main || { echo "✗ دریافت کد ناموفق بود"; exit 1; }
    fi
    bash "$DIR/install.sh" ;;
  restart) systemctl restart artschool && echo "✓ ری‌استارت شد" ;;
  status)  systemctl --no-pager status artschool ;;
  logs)    journalctl -u artschool -n 200 --no-pager ;;
  apk)     cd "$DIR" && exec "$DIR/venv/bin/python" "$DIR/cli.py" apk "${@:2}" ;;
  help|-h|--help)
    cat <<H
دستورهای سامانه آموزشگاه:
  artschool update                 به‌روزرسانی به آخرین نسخه
  artschool restart | status | logs
  artschool apk                    ساخت / به‌روزرسانی اپ اندروید
  artschool create-admin           ساخت مدیر جدید
  artschool reset-password <user>  رمز موقت جدید برای یک کاربر
  artschool list-admins
  artschool config                 تنظیم پیامک / درگاه / دامنه
  artschool backup                 ساخت نسخه پشتیبان
  artschool restore <file>         بازیابی از پشتیبان
  artschool seed-demo | purge-demo داده آزمایشی
H
    ;;
  *) cd "$DIR" && exec "$DIR/venv/bin/python" "$DIR/cli.py" "$@" ;;
esac
EOF
chmod +x /usr/local/bin/artschool

systemctl daemon-reload
systemctl enable -q $SVC $SVC-backup.timer
systemctl restart $SVC
systemctl start $SVC-backup.timer

# ---------- nginx + HTTPS ----------
if [ -n "$DOMAIN" ] && [ ! -f /etc/nginx/sites-available/$SVC ]; then
  g "▶ پیکربندی nginx برای $DOMAIN …"
  apt-get install -y -qq nginx certbot python3-certbot-nginx >/dev/null
  cat > /etc/nginx/sites-available/$SVC <<EOF
server {
    listen 80;
    server_name $DOMAIN;
    client_max_body_size 5m;
    location / {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 60s;
    }
}
EOF
  ln -sf /etc/nginx/sites-available/$SVC /etc/nginx/sites-enabled/$SVC
  nginx -t && systemctl reload nginx
  EMAIL=$(ask "ایمیل برای گواهی SSL (Let's Encrypt)" "")
  if [ -n "$EMAIL" ] && certbot --nginx -d "$DOMAIN" -m "$EMAIL" --agree-tos --non-interactive --redirect; then
    g "✓ HTTPS فعال شد."
  else
    y "⚠ گواهی SSL گرفته نشد. مطمئن شوید رکورد DNS دامنه به این سرور اشاره می‌کند، سپس اجرا کنید:"
    y "   certbot --nginx -d $DOMAIN"
    sed -i "s#^BASE_URL=.*#BASE_URL=http://$DOMAIN#; s#^COOKIE_SECURE=.*#COOKIE_SECURE=false#" .env
    systemctl restart $SVC
  fi
fi

# ---------- حساب مدیر ----------
sleep 2
if ! venv/bin/python cli.py list-admins | grep -q .; then
  echo
  y "— ساخت حساب مدیر اصلی —"
  venv/bin/python cli.py create-admin </dev/tty
fi

BASE=$(grep -E '^BASE_URL=' .env | cut -d= -f2)
if [ ! -f data/app/lotfolahi-art.apk ]; then
  echo
  B=$(ask "اپ اندروید هم ساخته شود؟ (چند دقیقه طول می‌کشد) y/n" "y")
  if [ "$B" = "y" ] || [ "$B" = "Y" ]; then
    /usr/local/bin/artschool apk || y "⚠ ساخت اپ ناموفق بود؛ بعداً با «artschool apk» دوباره امتحان کنید."
  fi
fi
if curl -fsS --max-time 5 "http://127.0.0.1:$PORT/healthz" >/dev/null; then
  echo
  g "════════════════════════════════════════"
  g " ✓ سامانه آماده است:  $BASE"
  g "════════════════════════════════════════"
  echo "  راهنمای دستورها:  artschool help"
else
  r "سرویس بالا نیامد. خطاها:  journalctl -u $SVC -n 50"
  exit 1
fi
