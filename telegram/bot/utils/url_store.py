"""
url_store.py — TTL-based URL store با محدودیت حافظه
جایگزین _url_store ساده که leak می‌کرد
"""
import time
import threading
import hashlib
from typing import Optional

_TTL = 3600          # 1 ساعت
_MAX_ENTRIES = 5000  # حداکثر ۵۰۰۰ URL

_store: dict[str, tuple[str, float]] = {}  # key → (url, expire_ts)
_lock = threading.Lock()


def store_url(url: str) -> str:
    """ذخیره URL و برگشت کلید ۱۰ کاراکتری."""
    key = hashlib.md5(url.encode()).hexdigest()[:10]
    expire = time.time() + _TTL
    with _lock:
        _store[key] = (url, expire)
        # اگه cache پر شد، قدیمی‌ترین‌ها رو حذف کن
        if len(_store) > _MAX_ENTRIES:
            _evict()
    return key


def get_url(key: str) -> Optional[str]:
    """دریافت URL از روی کلید. اگه منقضی شده یا نبود None."""
    with _lock:
        entry = _store.get(key)
        if not entry:
            return None
        url, expire = entry
        if time.time() > expire:
            del _store[key]
            return None
        return url


def _evict():
    """حذف ۲۰٪ قدیمی‌ترین ورودی‌ها — باید با lock صدا زده بشه."""
    now = time.time()
    # اول منقضی‌ها رو حذف کن
    expired = [k for k, (_, exp) in _store.items() if now > exp]
    for k in expired:
        del _store[k]
    # اگه هنوز پره، قدیمی‌ترین‌ها رو حذف کن
    if len(_store) > _MAX_ENTRIES:
        sorted_keys = sorted(_store, key=lambda k: _store[k][1])
        to_remove = sorted_keys[:len(_store) // 5]
        for k in to_remove:
            del _store[k]


def cleanup_expired():
    """پاک‌سازی دستی — می‌شه در job queue صدا زد."""
    with _lock:
        now = time.time()
        expired = [k for k, (_, exp) in _store.items() if now > exp]
        for k in expired:
            del _store[k]
    return len(expired)
