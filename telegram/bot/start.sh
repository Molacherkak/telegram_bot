#!/bin/bash
# =============================================
#  Telegram Downloader Bot - Start Script
# =============================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Load .env if exists
if [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
    echo "ERROR: TELEGRAM_BOT_TOKEN تنظیم نشده."
    echo "فایل .env را بسازید یا متغیر محیطی را تنظیم کنید."
    echo ""
    echo "مثال:"
    echo "  echo 'TELEGRAM_BOT_TOKEN=توکن_شما' > .env"
    echo "  bash start.sh"
    exit 1
fi

mkdir -p temp

# Use bundled libs (no install needed)
export PYTHONPATH="$SCRIPT_DIR/libs:$PYTHONPATH"

echo "ربات در حال اجرا است... (Ctrl+C برای توقف)"
exec python3 main.py
