"""
concurrency.py — Thread-safe concurrency counters
جایگزین _active و _global که race condition داشتن
"""
import threading
from config import config

_lock = threading.Lock()
_active: dict[int, int] = {}
_global_count: int = 0

MAX_GLOBAL   = config.MAX_CONCURRENT_GLOBAL
MAX_PER_USER = config.MAX_CONCURRENT_PER_USER


def can_download(user_id: int) -> tuple[bool, str]:
    """
    بررسی امکان دانلود جدید.
    برگشت: (allowed, error_message)
    """
    with _lock:
        if _global_count >= MAX_GLOBAL:
            return False, "⚠️ ربات مشغول است. کمی صبر کنید."
        if _active.get(user_id, 0) >= MAX_PER_USER:
            return False, f"⚠️ {MAX_PER_USER} دانلود همزمان دارید."
        return True, ""


def increment(user_id: int):
    """ثبت شروع دانلود جدید."""
    global _global_count
    with _lock:
        _active[user_id] = _active.get(user_id, 0) + 1
        _global_count += 1


def decrement(user_id: int):
    """ثبت پایان دانلود."""
    global _global_count
    with _lock:
        _active[user_id] = max(0, _active.get(user_id, 0) - 1)
        _global_count = max(0, _global_count - 1)
        if _active[user_id] == 0:
            del _active[user_id]


def get_stats() -> dict:
    with _lock:
        return {
            "global": _global_count,
            "per_user": dict(_active),
        }
