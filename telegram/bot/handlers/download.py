import os
import asyncio
import threading
import time
import uuid
import re
import structlog
from urllib.parse import urlparse
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Message
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

import database as db
from config import config
from downloader.detector import detect_platform, get_platform_emoji
from downloader.ytdlp_downloader import (
    download_media, download_audio_only, estimate_quality_sizes,
)
from utils.size_checker import check_file_size, format_size, format_duration
from utils.file_handler import (
    get_temp_path, delete_file, delete_files,
    compress_video, split_by_size, upload_to_transfer_sh,
)
from utils.url_store import store_url, get_url, cleanup_expired
from utils.concurrency import can_download, increment, decrement
from utils.rate_limiter import check_rate_limit

log = structlog.get_logger()

_cancel_flags: dict[str, threading.Event] = {}

MAX_BYTES = config.MAX_FILE_SIZE

QUALITY_LABELS = {
    "auto":  "🤖 بهترین کیفیت",
    "1080p": "🎬 1080p",
    "720p":  "📺 720p",
    "480p":  "📹 480p",
    "360p":  "📱 360p",
    "audio": "🎵 فقط صدا (MP3)",
    "sub":   "📝 با زیرنویس",
}
FALLBACK_CHAIN = ["auto", "720p", "480p", "360p"]


def is_valid_url(url: str) -> bool:
    try:
        p = urlparse(url)
        host = p.netloc or p.path.split("/")[0]
        if "." not in host:
            return False
        parts = host.split(".")
        if any(not re.match(r"^[a-zA-Z0-9\-]+$", x) for x in parts if x):
            return False
        return len(parts[-1]) >= 2
    except Exception:
        return False


def extract_all_urls(text: str) -> list[str]:
    found = []
    for m in re.findall(r"https?://[^\s]+", text):
        m = m.rstrip(".,;:!?)\"'>")
        if is_valid_url(m) and m not in found:
            found.append(m)
    return found


def _friendly_err(err: str) -> str:
    e = err.lower()
    if any(x in e for x in ["no address", "failed to resolve", "name or service not known"]):
        return "❌ آدرس قابل دسترس نیست."
    if any(x in e for x in ["private", "login required", "sign in"]):
        return "🔒 محتوای خصوصی یا نیاز به ورود."
    if any(x in e for x in ["not available", "removed", "deleted"]):
        return "🚫 محتوا حذف شده یا در دسترس نیست."
    if any(x in e for x in ["copyright", "blocked"]):
        return "🚫 مسدود به دلیل حق مؤلف."
    if any(x in e for x in ["unsupported url", "no extractor"]):
        return "❌ لینک پشتیبانی نمی‌شود. (/help)"
    if "403" in e or "forbidden" in e:
        return "🚫 دسترسی ممنوع (403)."
    if "404" in e or "not found" in e:
        return "❌ محتوا پیدا نشد (404)."
    if "cancelled" in e or "canceled" in e:
        return "🚫 دانلود لغو شد."
    if "connection" in e or "timed out" in e:
        return "🌐 خطای شبکه. دوباره امتحان کنید."
    return f"❌ خطا: `{err[:150]}`"


def _size_badge(mb: float | None) -> str:
    if mb is None:
        return ""
    if mb > 47:
        return f" ⚠️{mb:.0f}MB"
    return f" ✅{mb:.0f}MB"


def _quality_keyboard(url: str, sizes: dict | None = None) -> InlineKeyboardMarkup:
    """Build quality keyboard using short key (stays within Telegram's 64-byte callback limit)."""
    k = store_url(url)
    s = sizes or {}
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"🤖 بهترین کیفیت{_size_badge(s.get('auto'))}",
            callback_data=f"dq_auto|{k}"
        )],
        [
            InlineKeyboardButton(
                f"🎬 1080p{_size_badge(s.get('1080p'))}",
                callback_data=f"dq_1080p|{k}"
            ),
            InlineKeyboardButton(
                f"📺 720p{_size_badge(s.get('720p'))}",
                callback_data=f"dq_720p|{k}"
            ),
        ],
        [
            InlineKeyboardButton(
                f"📹 480p{_size_badge(s.get('480p'))}",
                callback_data=f"dq_480p|{k}"
            ),
            InlineKeyboardButton(
                f"📱 360p{_size_badge(s.get('360p'))}",
                callback_data=f"dq_360p|{k}"
            ),
        ],
        [
            InlineKeyboardButton("🎵 فقط صدا (MP3)", callback_data=f"dq_audio|{k}"),
            InlineKeyboardButton("📝 با زیرنویس",   callback_data=f"dq_sub|{k}"),
        ],
    ])


def _cancel_keyboard(dl_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("❌ لغو دانلود", callback_data=f"cancel|{dl_id}")
    ]])


# ─── URL handler ───────────────────────────────────────────────────────────────

async def handle_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    user = msg.from_user

    if await db.is_banned(user.id):
        await msg.reply_text("🚫 از استفاده از ربات مسدود شده‌اید.")
        return

    # Rate limit check
    allowed, wait_secs = check_rate_limit(user.id)
    if not allowed:
        await msg.reply_text(
            f"⏱ خیلی سریع! لطفاً {wait_secs} ثانیه صبر کنید.",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    urls = extract_all_urls(msg.text.strip())
    if not urls:
        return

    await db.upsert_user(user.id, user.username, user.first_name)
    user_data = await db.get_user(user.id)
    is_premium = bool(user_data and user_data.get("is_premium"))

    for url in urls:
        # Anti-duplicate check
        recent = await db.get_recent_download(user.id, url, hours=24)
        if recent:
            title = recent.get("title") or url[:60]
            k = store_url(url)
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("🔄 دانلود مجدد", callback_data=f"dq_auto|{k}"),
                InlineKeyboardButton("❌ لغو",          callback_data="dismiss"),
            ]])
            await msg.reply_text(
                f"♻️ این ویدیو را دیروز/امروز دانلود کرده‌اید:\n*{title}*\n\nدوباره دانلود شود؟",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=kb,
            )
            continue

        if not await db.check_and_increment_limit(user.id, is_premium):
            limit = config.PREMIUM_DAILY_LIMIT if is_premium else config.FREE_DAILY_LIMIT
            await msg.reply_text(
                f"⚠️ به محدودیت روزانه ({limit} دانلود) رسیده‌اید."
            )
            return

        platform = detect_platform(url)
        emoji = get_platform_emoji(platform)
        await _show_info_keyboard(msg, url, platform, emoji)


async def _show_info_keyboard(msg, url: str, platform: str, emoji: str):
    """نمایش keyboard کیفیت با تخمین حجم."""
    wait = await msg.reply_text(f"{emoji} در حال بررسی لینک...")
    sizes = await estimate_quality_sizes(url)
    kb = _quality_keyboard(url, sizes)
    try:
        await wait.edit_text(
            f"{emoji} *{platform.title()}* — کیفیت را انتخاب کنید:",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=kb,
        )
    except Exception:
        await msg.reply_text(
            f"{emoji} کیفیت را انتخاب کنید:",
            reply_markup=kb,
        )


# ─── Quality pick callback ─────────────────────────────────────────────────────

async def handle_quality_pick(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user

    if await db.is_banned(user.id):
        await query.answer("🚫 مسدود شده‌اید.", show_alert=True)
        return

    data = query.data  # dq_<quality>|<key>
    parts = data.split("|", 1)
    if len(parts) != 2:
        return

    quality = parts[0].replace("dq_", "")
    key = parts[1]
    url = get_url(key)
    if not url:
        await query.answer("❌ لینک منقضی شده. لینک را دوباره بفرستید.", show_alert=True)
        return

    audio_only = quality == "audio"
    with_sub = quality == "sub"
    if with_sub:
        quality = "720p"

    can, reason = can_download(user.id)
    if not can:
        await query.answer(reason, show_alert=True)
        return

    label = QUALITY_LABELS.get(quality, quality)
    if with_sub:
        label = "📝 720p + زیرنویس"

    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass

    status = await query.message.reply_text(
        f"⬇️ شروع دانلود: *{label}*...",
        parse_mode=ParseMode.MARKDOWN,
    )

    await db.upsert_user(user.id, user.username, user.first_name)
    increment(user.id)
    try:
        await _run_download(
            url=url, quality=quality, user=user,
            status_msg=status, platform=detect_platform(url),
            audio_only=audio_only, with_subtitles=with_sub,
        )
    finally:
        decrement(user.id)


async def handle_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("⏹ لغو در حال انجام...")
    parts = query.data.split("|", 1)
    if len(parts) != 2:
        return
    dl_id = parts[1]
    flag = _cancel_flags.get(dl_id)
    if flag:
        flag.set()
        await query.edit_message_text("🚫 دانلود لغو شد.")
    else:
        await query.edit_message_text("⚠️ دانلود قبلاً تمام شده.")


async def handle_dismiss(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    try:
        await query.delete_message()
    except Exception:
        await query.edit_message_reply_markup(reply_markup=None)


# ─── Core download ─────────────────────────────────────────────────────────────

async def _run_download(
    url: str, quality: str, user,
    status_msg: Message, platform: str,
    audio_only: bool = False, with_subtitles: bool = False,
    _retry: int = 0,
):
    uid = str(uuid.uuid4())[:8]
    dl_id = f"{user.id}_{uid}"
    output_tpl = get_temp_path(f"{dl_id}.%(ext)s")
    start_time = time.time()
    last_edit = [0.0]
    last_bytes = [0]
    last_ts = [time.time()]
    cancel_ev = threading.Event()
    _cancel_flags[dl_id] = cancel_ev

    async def on_progress(pct, downloaded, total):
        if cancel_ev.is_set():
            raise InterruptedError("cancelled")
        now = time.time()
        if now - last_edit[0] < 3.5:
            return
        last_edit[0] = now
        bar = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
        dl_mb = downloaded / 1024 / 1024
        tot_mb = total / 1024 / 1024
        dt = now - last_ts[0]
        speed = (downloaded - last_bytes[0]) / dt / 1024 / 1024 if dt > 0 else 0
        eta = (total - downloaded) / (downloaded / (now - start_time) + 0.001) if downloaded > 0 else 0
        last_bytes[0] = downloaded
        last_ts[0] = now
        eta_str = f"{int(eta)}ث" if eta < 60 else f"{int(eta/60)}د"
        try:
            await status_msg.edit_text(
                f"⬇️ *دانلود در حال انجام...*\n"
                f"[{bar}] {pct:.0f}%\n"
                f"{dl_mb:.1f} / {tot_mb:.1f} MB  •  🚀 {speed:.1f} MB/s  •  ⏳ {eta_str}",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=_cancel_keyboard(dl_id),
            )
        except Exception:
            pass

    # ── Download ───────────────────────────────────────────────────────────────
    try:
        if audio_only:
            ok, result = await download_audio_only(url, output_tpl, on_progress)
        else:
            ok, result = await download_media(url, output_tpl, quality, on_progress, with_subtitles)
    except asyncio.TimeoutError:
        _cancel_flags.pop(dl_id, None)
        await status_msg.edit_text("⏰ زمان دانلود تمام شد (۵ دقیقه).", reply_markup=None)
        await db.add_download(user.id, url, platform, "", 0, "timeout")
        return
    except InterruptedError:
        _cancel_flags.pop(dl_id, None)
        await db.add_download(user.id, url, platform, "", 0, "cancelled")
        return
    finally:
        _cancel_flags.pop(dl_id, None)

    if not ok or not result or not os.path.exists(result):
        err = result if isinstance(result, str) else "خطای ناشناخته"
        # Smart fallback
        if not audio_only and _retry < 2:
            try:
                idx = FALLBACK_CHAIN.index(quality)
                next_q = FALLBACK_CHAIN[idx + 1]
            except (ValueError, IndexError):
                next_q = "360p"
            await status_msg.edit_text(
                f"⚠️ دانلود با این کیفیت ناموفق.\n🔄 تلاش با *{QUALITY_LABELS.get(next_q, next_q)}*...",
                parse_mode=ParseMode.MARKDOWN, reply_markup=None,
            )
            await _run_download(url, next_q, user, status_msg, platform, _retry=_retry + 1)
            return
        await status_msg.edit_text(_friendly_err(err), parse_mode=ParseMode.MARKDOWN, reply_markup=None)
        await db.add_download(user.id, url, platform, "", 0, "failed")
        return

    file_path = result
    actual_size = os.path.getsize(file_path)
    title = os.path.splitext(os.path.basename(file_path))[0]

    # ── Handle large file ──────────────────────────────────────────────────────
    if actual_size > MAX_BYTES:
        over_mb = actual_size / 1024 / 1024

        if _retry < 1:
            await status_msg.edit_text(
                f"📦 حجم فایل: *{over_mb:.1f}MB*\n🔧 در حال فشرده‌سازی...",
                parse_mode=ParseMode.MARKDOWN, reply_markup=None,
            )
            compressed = get_temp_path(f"{dl_id}_c.mp4")
            ok_c = await compress_video(file_path, compressed, target_mb=45)
            await delete_file(file_path)

            if ok_c and os.path.exists(compressed) and os.path.getsize(compressed) <= MAX_BYTES:
                file_path = compressed
                actual_size = os.path.getsize(file_path)
            else:
                await delete_file(compressed)
                await status_msg.edit_text(
                    f"📦 فشرده‌سازی ناموفق.\n✂️ *در حال تقسیم به قسمت‌های ۴۷MB...*",
                    parse_mode=ParseMode.MARKDOWN, reply_markup=None,
                )
                if quality not in ["360p", "480p"]:
                    await _run_download(url, "480p", user, status_msg, platform, _retry=1)
                    return
                parts = await split_by_size(file_path, max_mb=47)
                await delete_file(file_path)
                if not parts:
                    await status_msg.edit_text("❌ تقسیم فایل ناموفق بود.", reply_markup=None)
                    await db.add_download(user.id, url, platform, title, actual_size, "failed")
                    return
                await _send_parts(parts, status_msg, title, user, url, platform, start_time)
                return
        else:
            await status_msg.edit_text(
                f"✂️ *تقسیم فایل {over_mb:.0f}MB به {int(over_mb/47)+1} قسمت...*",
                parse_mode=ParseMode.MARKDOWN, reply_markup=None,
            )
            parts = await split_by_size(file_path, max_mb=47)
            await delete_file(file_path)
            if not parts:
                await status_msg.edit_text("❌ تقسیم ناموفق.", reply_markup=None)
                await db.add_download(user.id, url, platform, title, actual_size, "failed")
                return
            await _send_parts(parts, status_msg, title, user, url, platform, start_time)
            return

    # ── Send single file ───────────────────────────────────────────────────────
    await status_msg.edit_text("📤 در حال ارسال...", reply_markup=None)
    await _send_single(file_path, status_msg, title, actual_size, user, url, platform, start_time)


async def _send_single(file_path, status_msg, title, size, user, url, platform, t0):
    elapsed = time.time() - t0
    caption = f"📥 {title[:200]}\n📦 {size/1024/1024:.1f}MB  •  ⏱ {elapsed:.0f}s"
    ext = os.path.splitext(file_path)[1].lower()
    status = "success"
    try:
        with open(file_path, "rb") as f:
            if ext in (".mp3", ".m4a", ".ogg", ".flac", ".wav", ".aac"):
                await status_msg.reply_audio(audio=f, caption=caption)
            else:
                await status_msg.reply_video(video=f, caption=caption, supports_streaming=True)
        await status_msg.edit_text(f"✅ ارسال شد!  ⏱ {elapsed:.0f} ثانیه")
    except Exception:
        try:
            with open(file_path, "rb") as f:
                await status_msg.reply_document(document=f, caption=caption)
            await status_msg.edit_text(f"✅ ارسال شد (سند)!  ⏱ {elapsed:.0f} ثانیه")
        except Exception as e2:
            await status_msg.edit_text(f"❌ ارسال ناموفق: {str(e2)[:100]}")
            status = "send_failed"
    finally:
        await delete_file(file_path)
    await db.add_download(user.id, url, platform, title, size, status)


async def _send_parts(parts, status_msg, title, user, url, platform, t0):
    n = len(parts)
    await status_msg.edit_text(
        f"📤 ارسال *{n} قسمت* — لطفاً صبر کنید...",
        parse_mode=ParseMode.MARKDOWN, reply_markup=None,
    )
    total_size = sum(os.path.getsize(p) for p in parts if os.path.exists(p))
    success = 0
    for i, part in enumerate(parts, 1):
        if not os.path.exists(part):
            continue
        sz = os.path.getsize(part)
        cap = f"📦 قسمت {i} از {n}\n📌 {title[:80]}\n📦 {sz/1024/1024:.1f}MB"
        try:
            with open(part, "rb") as f:
                await status_msg.reply_video(video=f, caption=cap, supports_streaming=True)
            success += 1
        except Exception:
            try:
                with open(part, "rb") as f:
                    await status_msg.reply_document(document=f, caption=cap)
                success += 1
            except Exception as e:
                await status_msg.reply_text(f"❌ ارسال قسمت {i} ناموفق: {str(e)[:80]}")
        finally:
            await delete_file(part)

    elapsed = time.time() - t0
    await status_msg.edit_text(
        f"✅ *{success} از {n} قسمت* ارسال شد!  ⏱ {elapsed:.0f} ثانیه",
        parse_mode=ParseMode.MARKDOWN,
    )
    await db.add_download(user.id, url, platform, title, total_size,
                          "success" if success == n else "partial")


# ─── Legacy callback ───────────────────────────────────────────────────────────

async def handle_option_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    parts = query.data.split("|", 1)
    if len(parts) != 2:
        return
    action, url = parts
    if action == "dl_audio":
        can, reason = can_download(user.id)
        if not can:
            await query.answer(reason, show_alert=True)
            return
        status = await query.message.reply_text("🎵 در حال دانلود صدا...")
        increment(user.id)
        try:
            await _run_download(url, "audio", user, status, detect_platform(url), audio_only=True)
        finally:
            decrement(user.id)
