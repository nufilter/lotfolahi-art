#!/usr/bin/env bash
# ساخت اپ اندروید (APK) آموزشگاه — بدون Gradle، مستقیم با ابزارهای Android SDK.
# استفاده:  scripts/build_apk.sh <APP_URL> <OUTPUT_APK> <KEY_DIR>
#   APP_URL    آدرس سامانه، مثل https://panel.example.com
#   OUTPUT_APK مسیر فایل خروجی
#   KEY_DIR    پوشه‌ی کلید امضا (release.keystore) — باید همیشه ثابت بماند
#              تا نسخه‌های بعدی روی نسخه‌ی قبلی نصب شوند.
set -euo pipefail

APP_URL="${1:?APP_URL لازم است}"
OUT="${2:?مسیر خروجی لازم است}"
KEY_DIR="${3:?پوشه کلید لازم است}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/opt/android-sdk}}"
API=34
BT=34.0.0

log(){ printf "\033[1;32m▶ %s\033[0m\n" "$*"; }
trap 'printf "\033[1;31m✗ ساخت در خط %s متوقف شد: %s\033[0m\n" "$LINENO" "$BASH_COMMAND"' ERR
die(){ printf "\033[1;31m✗ %s\033[0m\n" "$*"; exit 1; }

case "$APP_URL" in http://*|https://*) ;; *) die "APP_URL باید با http:// یا https:// شروع شود";; esac

# ---------- پیش‌نیازها ----------
if ! command -v javac >/dev/null || ! command -v keytool >/dev/null; then
  command -v apt-get >/dev/null || die "JDK پیدا نشد؛ openjdk-17-jdk را نصب کنید."
  log "نصب JDK…"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openjdk-17-jdk-headless unzip zip >/dev/null
fi
JV=$(java -version 2>&1 | awk -F'"' '/version/{split($2,v,"."); print (v[1]=="1"?v[2]:v[1])}')
if [ "${JV:-0}" -lt 17 ]; then
  command -v apt-get >/dev/null || die "Java 17 یا جدیدتر لازم است (نسخه فعلی: $JV)."
  log "نصب Java 17 (نسخه فعلی $JV است)…"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openjdk-17-jdk-headless >/dev/null
  J17=$(ls -d /usr/lib/jvm/java-17-openjdk-*/bin 2>/dev/null | head -1)
  [ -n "$J17" ] && export PATH="$J17:$PATH" && export JAVA_HOME="${J17%/bin}"
fi
command -v zip >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq zip unzip >/dev/null

SDKM=""
for c in "$SDK/cmdline-tools/latest/bin/sdkmanager" "$SDK/cmdline-tools/bin/sdkmanager"; do [ -x "$c" ] && SDKM="$c" && break; done
if [ ! -f "$SDK/platforms/android-$API/android.jar" ] || [ ! -x "$SDK/build-tools/$BT/aapt2" ]; then
  if [ -z "$SDKM" ]; then
    log "دریافت Android command-line tools (یک‌بار، حدود ۱۵۰ مگابایت)…"
    mkdir -p "$SDK/cmdline-tools"
    tmp=$(mktemp -d)
    curl -fL --retry 3 -o "$tmp/clt.zip" https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
    unzip -q "$tmp/clt.zip" -d "$tmp"
    rm -rf "$SDK/cmdline-tools/latest"
    mv "$tmp/cmdline-tools" "$SDK/cmdline-tools/latest"
    rm -rf "$tmp"
    SDKM="$SDK/cmdline-tools/latest/bin/sdkmanager"
  fi
  log "نصب platform android-$API و build-tools $BT…"
  yes | "$SDKM" --sdk_root="$SDK" --licenses >/dev/null 2>&1 || true
  "$SDKM" --sdk_root="$SDK" "platforms;android-$API" "build-tools;$BT" | grep -vE '^\[|^$' || true
fi
PLAT="$SDK/platforms/android-$API/android.jar"
BTD="$SDK/build-tools/$BT"
[ -f "$PLAT" ] && [ -x "$BTD/aapt2" ] || die "Android SDK کامل نصب نشد."

# ---------- آماده‌سازی ----------
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
cp -r "$ROOT/android/." "$W/"
VCODE=$(date -u +%y%m%d%H)           # همیشه افزایشی
VNAME="1.$(date -u +%Y%m%d.%H%M)"
CLEAR=false; ORIGIN="https://app.lotfolahi.local"
case "$APP_URL" in http://*) CLEAR=true; ORIGIN="http://app.lotfolahi.local";; esac
sed -i "s#__VERSION_CODE__#$VCODE#; s#__VERSION_NAME__#$VNAME#; s#__CLEARTEXT__#$CLEAR#" "$W/AndroidManifest.xml"
ESC_URL=$(printf '%s' "$APP_URL" | sed 's/\\/\\\\/g; s/"/\\"/g')
cat > "$W/src/ir/lotfolahi/art/Config.java" <<EOF
package ir.lotfolahi.art;

final class Config {
    static final String APP_URL = "$ESC_URL";
    static final String APP_ORIGIN = "$ORIGIN";
    static final String VERSION = "$VNAME";
    private Config() {}
}
EOF

log "قرار دادن صفحات اپ داخل APK…"
mkdir -p "$W/assets/www/static"
cp -r "$ROOT/android/www/." "$W/assets/www/"
for d in css fonts img; do cp -r "$ROOT/app/static/$d" "$W/assets/www/static/"; done
rm -rf "$W/www"
printf 'window.APP_CONFIG = { api: "%s", version: "%s" };\n' "$ESC_URL" "$VNAME" > "$W/assets/www/config.js"

log "کامپایل منابع…"
"$BTD/aapt2" compile --dir "$W/res" -o "$W/res.zip"
mkdir -p "$W/gen" "$W/classes" "$W/dex"
"$BTD/aapt2" link -I "$PLAT" --manifest "$W/AndroidManifest.xml" -o "$W/base.apk" "$W/res.zip" \
  --java "$W/gen" --auto-add-overlay -A "$W/assets"

log "کامپایل جاوا…"
javac -encoding UTF-8 -source 8 -target 8 -Xlint:-options -nowarn -bootclasspath "$PLAT" -d "$W/classes" \
  $(find "$W/src" "$W/gen" -name '*.java')

log "تبدیل به dex…"
"$BTD/d8" --release --min-api 21 --lib "$PLAT" --output "$W/dex" $(find "$W/classes" -name '*.class')
(cd "$W/dex" && zip -q -j "$W/base.apk" classes.dex)

"$BTD/zipalign" -f -p 4 "$W/base.apk" "$W/aligned.apk"

# ---------- امضا ----------
mkdir -p "$KEY_DIR"
chmod 700 "$KEY_DIR"
KS="$KEY_DIR/release.keystore"
KP="$KEY_DIR/keystore.pass"
if [ ! -f "$KS" ]; then
  log "ساخت کلید امضای دائمی…"
  python3 -c "import secrets; print(secrets.token_hex(16), end='')" > "$KP"
  chmod 600 "$KP"
  keytool -genkeypair -noprompt -keystore "$KS" -storetype PKCS12 -alias art -keyalg RSA -keysize 2048 \
    -validity 20000 -storepass "$(cat "$KP")" -keypass "$(cat "$KP")" \
    -dname "CN=Mahdieh Lotfolahi Art, O=Mahdieh Lotfolahi Art, C=IR" >/dev/null
  chmod 600 "$KS"
fi
log "امضای APK…"
"$BTD/apksigner" sign --ks "$KS" --ks-key-alias art --ks-pass "file:$KP" \
  --out "$W/signed.apk" "$W/aligned.apk"
"$BTD/apksigner" verify "$W/signed.apk"

mkdir -p "$(dirname "$OUT")"
cp "$W/signed.apk" "$OUT.tmp" && mv "$OUT.tmp" "$OUT"
printf '{"version":"%s","code":%s,"url":"%s","built":"%s"}\n' "$VNAME" "$VCODE" "$APP_URL" "$(date -u +%FT%TZ)" > "$OUT.json"
log "✓ اپ ساخته شد: $OUT  ($(du -h "$OUT" | cut -f1)، نسخه $VNAME)"
