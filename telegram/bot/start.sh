#!/bin/bash
# =============================================
#  Telegram Downloader Bot - Start Script
# =============================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Load .env only if the token is not already provided by the environment
if [ -z "$TELEGRAM_BOT_TOKEN" ] && [ -f ".env" ]; then
    set -a
    . ./.env
    set +a
fi

if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
    echo "ERROR: TELEGRAM_BOT_TOKEN تنظیم نشده."
    echo "متغیر محیطی Render را تنظیم کنید یا فایل .env بسازید."
    echo ""
    echo "مثال Render:"
    echo "  TELEGRAM_BOT_TOKEN=توکن_شما"
    echo ""
    echo "مثال محلی:"
    echo "  echo 'TELEGRAM_BOT_TOKEN=توکن_شما' > .env"
    echo "  bash start.sh"
    exit 1
fi

mkdir -p temp

# Use bundled libs (no install needed)
export PYTHONPATH="$SCRIPT_DIR/libs:$PYTHONPATH"

echo "ربات در حال اجرا است... (Ctrl+C برای توقف)"
exec python3 main.py
