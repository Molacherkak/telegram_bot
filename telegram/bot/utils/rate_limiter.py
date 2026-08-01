"""
rate_limiter.py — Rate limiting per-user/per-second
جلوگیری از flood درخواست‌ها در بازه زمانی کوتاه
"""
import time
import asyncio
from collections import defaultdict, deque
import threading

_lock = threading.Lock()

# per-user: timestamps آخرین درخواست‌ها
_user_timestamps: dict[int, deque] = defaultdict(lambda: deque(maxlen=20))

# تنظیمات
WINDOW_SECONDS = 60        # پنجره زمانی
MAX_PER_WINDOW = 5         # حداکثر درخواست در پنجره
COOLDOWN_SECONDS = 10      # اگه بیشتر از حد زد، چند ثانیه صبر کنه


def check_rate_limit(user_id: int) -> tuple[bool, int]:
    """
    بررسی rate limit.
    برگشت: (allowed, wait_seconds)
    - allowed=True → مجاز
    - allowed=False → باید wait_seconds ثانیه صبر کنه
    """
    now = time.time()
    with _lock:
        dq = _user_timestamps[user_id]
        # حذف timestamp های قدیمی‌تر از پنجره
        while dq and now - dq[0] > WINDOW_SECONDS:
            dq.popleft()

        if len(dq) >= MAX_PER_WINDOW:
            oldest = dq[0]
            wait = int(WINDOW_SECONDS - (now - oldest)) + 1
            return False, wait

        dq.append(now)
        return True, 0


def cleanup_old_entries():
    """پاک‌سازی کاربرانی که مدتیه درخواست نداشتن."""
    now = time.time()
    with _lock:
        inactive = [
            uid for uid, dq in _user_timestamps.items()
            if not dq or now - dq[-1] > WINDOW_SECONDS * 10
        ]
        for uid in inactive:
            del _user_timestamps[uid]
    return len(inactive)
