#!/bin/bash
# =============================================
#  Telegram Downloader Bot - Setup Script
# =============================================

set -e

echo "=== نصب پیش‌نیازها ==="

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: Python 3 یافت نشد. لطفاً Python 3.10+ نصب کنید."
    exit 1
fi

PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "Python $PYTHON_VERSION پیدا شد."

# Check ffmpeg
if ! command -v ffmpeg &>/dev/null; then
    echo "نصب ffmpeg..."
    if command -v apt-get &>/dev/null; then
        sudo apt-get update -q && sudo apt-get install -y ffmpeg
    elif command -v yum &>/dev/null; then
        sudo yum install -y ffmpeg
    else
        echo "WARNING: ffmpeg یافت نشد. لطفاً دستی نصب کنید."
    fi
else
    echo "ffmpeg یافت شد."
fi

# Install Python packages
echo ""
echo "=== نصب کتابخانه‌های Python ==="
pip3 install --upgrade pip
pip3 install -r requirements.txt

# Setup env
if [ ! -f ".env" ]; then
    echo ""
    echo "=== تنظیم متغیرهای محیطی ==="
    echo "TELEGRAM_BOT_TOKEN را وارد کنید:"
    read -r TOKEN
    echo "TELEGRAM_BOT_TOKEN=$TOKEN" > .env
    echo "# شناسه عددی ادمین (با کاما جدا شود)" >> .env
    echo "# ADMIN_USER_IDS=123456789" >> .env
    echo "# فایل cookies برای محتوای محدود (اختیاری)" >> .env
    echo "# COOKIES_FILE=/path/to/cookies.txt" >> .env
    echo ""
    echo ".env ساخته شد."
fi

mkdir -p temp

echo ""
echo "✅ نصب کامل شد!"
echo ""
echo "برای اجرا:  bash start.sh"
echo "یا:         source .env && python3 main.py"
