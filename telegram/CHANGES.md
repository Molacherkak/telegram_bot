# تغییرات نسخه بهبودیافته

## مشکلات رفع‌شده

### 🔴 حیاتی
1. **Memory Leak در `_url_store`** — جایگزینی با `url_store.py` که TTL دارد (۱ ساعت) و حداکثر ۵۰۰۰ ورودی نگه می‌دارد.
2. **دیتابیس sync در محیط async** — مهاجرت کامل `database.py` به `aiosqlite` (تمام توابع async شدند).
3. **Race condition در counters** — جایگزینی با `concurrency.py` که از `threading.Lock` استفاده می‌کند.
4. **عدم rate limiting کوتاه‌مدت** — اضافه شدن `rate_limiter.py` (حداکثر ۵ درخواست در ۶۰ ثانیه).

### 🟡 بهبودها
5. **Cleanup جامع** — job قدیمی فقط فایل temp پاک می‌کرد؛ الان URL cache و rate limiter هم پاک می‌شوند.
6. **Init async دیتابیس** — استفاده از `post_init` به جای `init_db()` sync در `main()`.
7. **Broadcast با sleep** — جلوگیری از Flood در ارسال انبوه با `asyncio.sleep(0.05)`.
8. **آمار concurrency در ادمین** — نمایش تعداد دانلودهای فعال در `/admin` و `/gstats`.

## فایل‌های جدید
- `bot/utils/url_store.py` — TTL-based URL cache
- `bot/utils/concurrency.py` — Thread-safe concurrency counters
- `bot/utils/rate_limiter.py` — Per-user rate limiting

## فایل‌های تغییریافته
- `bot/database.py` — کامل async با aiosqlite
- `bot/main.py` — post_init async، cleanup job جامع
- `bot/handlers/download.py` — استفاده از ماژول‌های جدید
- `bot/handlers/commands.py` — همه db calls async
- `bot/handlers/admin.py` — همه db calls async + آمار concurrency
- `bot/requirements.txt` — اضافه شدن `aiosqlite==0.20.0`
