import asyncio
import structlog
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
import database as db
from config import config

log = structlog.get_logger()

WELCOME_MESSAGE = """
👋 *خوش آمدید به ربات دانلودر!*

رسانه را از بیشتر پلتفرم‌ها دانلود می‌کند.

*نحوه استفاده:*  فقط لینک بفرستید ✨

*دستورات:*
/help — پلتفرم‌های پشتیبانی
/search — جستجو در یوتیوب
/playlist — دانلود پلی‌لیست
/quality — کیفیت پیش‌فرض
/history — ۱۰ دانلود اخیر
/stats — آمار دانلودها
/settings — تنظیمات

⚠️ محدودیت Telegram: *۵۰MB* — فایل‌های بزرگ‌تر به قسمت‌های جداگانه تقسیم می‌شوند.
"""

SUPPORTED_PLATFORMS = """
🎬 *پلتفرم‌های پشتیبانی شده:*

📺 *ویدیو:*
• YouTube — Instagram — TikTok
• Twitter/X — Facebook — Vimeo
• Dailymotion — Twitch — Reddit
• Pinterest — Bilibili — Rumble

🎵 *موزیک:*
• SoundCloud — Spotify (پیش‌نمایش)
• Bandcamp — Mixcloud

📡 *لایو:*
• Twitch (کلیپ) — YouTube Live

🌐 *۱۸۰۰+ سایت دیگر پشتیبانی می‌شود!*

💡 *ویژگی‌ها:*
• انتخاب کیفیت قبل از دانلود
• نمایش حجم تخمینی هر کیفیت
• دانلود با زیرنویس
• تقسیم خودکار فایل‌های بزرگ
• جستجوی YouTube
• دانلود پلی‌لیست
"""


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await db.upsert_user(user.id, user.username, user.first_name)
    await update.message.reply_text(WELCOME_MESSAGE, parse_mode=ParseMode.MARKDOWN)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(SUPPORTED_PLATFORMS, parse_mode=ParseMode.MARKDOWN)


async def cmd_quality(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    current = await db.get_user_quality(user.id)
    keyboard = [
        [InlineKeyboardButton("🤖 خودکار (پیشنهادی)", callback_data="quality_auto")],
        [
            InlineKeyboardButton("🎬 1080p", callback_data="quality_1080p"),
            InlineKeyboardButton("📺 720p",  callback_data="quality_720p"),
        ],
        [
            InlineKeyboardButton("📹 480p",  callback_data="quality_480p"),
            InlineKeyboardButton("📱 360p",  callback_data="quality_360p"),
        ],
        [InlineKeyboardButton("🎵 فقط صدا", callback_data="quality_audio")],
    ]
    names = {"auto": "خودکار", "1080p": "1080p", "720p": "720p",
             "480p": "480p", "360p": "360p", "audio": "فقط صدا"}
    await update.message.reply_text(
        f"🎛️ *تنظیم کیفیت پیش‌فرض*\n\nکیفیت فعلی: `{names.get(current, current)}`\n\nانتخاب کنید:",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    history = await db.get_user_history(user.id, limit=10)
    if not history:
        await update.message.reply_text("📂 تاریخچه‌ای وجود ندارد.")
        return
    text = "📋 *۱۰ دانلود اخیر:*\n\n"
    for i, item in enumerate(history, 1):
        title = (item["title"] or "بدون عنوان")[:35]
        plat = item.get("platform", "?")
        mb = (item.get("file_size") or 0) / 1024 / 1024
        ico = "✅" if item["status"] in ("success", "partial") else "❌"
        text += f"{i}. {ico} *{title}*\n   📦 {mb:.1f}MB | {plat}\n\n"
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_data = await db.get_user(user.id)
    is_premium = bool(user_data and user_data.get("is_premium"))
    stats = await db.get_stats(user.id)
    limit = config.PREMIUM_DAILY_LIMIT if is_premium else config.FREE_DAILY_LIMIT
    used = stats.get("used_today", 0)
    tier = "💎 پریمیوم" if is_premium else "🆓 رایگان"
    await update.message.reply_text(
        f"📊 *آمار دانلودهای شما:*\n\n"
        f"📥 کل دانلودها: *{stats['total']}*\n"
        f"📅 امروز: *{stats['today']}*\n"
        f"🔢 امروز: *{used} / {limit}*\n"
        f"✅ باقی‌مانده: *{max(0, limit - used)}*\n"
        f"👤 نوع حساب: {tier}",
        parse_mode=ParseMode.MARKDOWN,
    )


async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    quality = await db.get_user_quality(user.id)
    names = {"auto": "خودکار", "1080p": "1080p", "720p": "720p",
             "480p": "480p", "360p": "360p", "audio": "فقط صدا"}
    await update.message.reply_text(
        f"⚙️ *تنظیمات:*\n\n"
        f"🎛️ کیفیت پیش‌فرض: `{names.get(quality, quality)}`\n\n"
        f"تغییر: /quality",
        parse_mode=ParseMode.MARKDOWN,
    )


async def cmd_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📞 *پشتیبانی*\n\n"
        "• لینک را بررسی کنید\n"
        "• برخی محتواها خصوصی یا محدود هستند\n"
        "• فایل‌های بزرگ به قسمت‌های ۴۷MB تقسیم می‌شوند\n"
        "• برای زیرنویس دکمه 📝 را انتخاب کنید",
        parse_mode=ParseMode.MARKDOWN,
    )


# ─── Search ────────────────────────────────────────────────────────────────────

async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not context.args:
        await update.message.reply_text(
            "🔍 *جستجوی YouTube*\n\n"
            "استفاده: `/search <عبارت جستجو>`\n\n"
            "مثال: `/search lofi music`",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    query_text = " ".join(context.args)
    await db.upsert_user(user.id, user.username, user.first_name)
    msg = await update.message.reply_text(f"🔍 در حال جستجو: *{query_text}*...", parse_mode=ParseMode.MARKDOWN)

    try:
        from downloader.ytdlp_downloader import search_youtube
        results = await search_youtube(query_text, limit=6)
    except Exception:
        results = []

    if not results:
        await msg.edit_text("❌ نتیجه‌ای یافت نشد.")
        return

    text = f"🔍 *نتایج جستجو برای:* `{query_text}`\n\n"
    buttons = []
    for i, r in enumerate(results, 1):
        dur = _fmt_dur(r.get("duration"))
        views = _fmt_views(r.get("views"))
        text += f"{i}. *{r['title']}*\n   ⏱ {dur} | 👁 {views} | 📺 {r.get('uploader','?')}\n\n"
        buttons.append([InlineKeyboardButton(
            f"{i}. {r['title'][:35]}",
            callback_data=f"search_dl|{i-1}",
        )])

    context.bot_data[f"search_{user.id}"] = results
    await msg.edit_text(
        text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def handle_search_dl(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user

    parts = query.data.split("|", 1)
    if len(parts) != 2:
        return
    idx = int(parts[1])
    results = context.bot_data.get(f"search_{user.id}", [])
    if idx >= len(results):
        await query.edit_message_text("❌ نتیجه منقضی شد. دوباره /search را اجرا کنید.")
        return

    url = results[idx]["url"]
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass

    from downloader.detector import detect_platform, get_platform_emoji
    from handlers.download import _show_info_keyboard
    platform = detect_platform(url)
    emoji = get_platform_emoji(platform)
    await _show_info_keyboard(query.message, url, platform, emoji)


# ─── Playlist ──────────────────────────────────────────────────────────────────

async def cmd_playlist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not context.args:
        await update.message.reply_text(
            "📋 *دانلود پلی‌لیست*\n\n"
            "استفاده: `/playlist <url> [تعداد]`\n\n"
            "مثال:\n`/playlist https://youtube.com/playlist?list=... 3`\n\n"
            "حداکثر ۵ ویدیو",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    url = context.args[0]
    max_count = 5
    if len(context.args) > 1:
        try:
            max_count = min(5, int(context.args[1]))
        except ValueError:
            pass

    await db.upsert_user(user.id, user.username, user.first_name)
    msg = await update.message.reply_text(f"📋 در حال بررسی پلی‌لیست (حداکثر {max_count} ویدیو)...")

    try:
        from downloader.ytdlp_downloader import get_playlist_entries
        entries = await get_playlist_entries(url, max_count)
    except Exception:
        entries = []

    if not entries:
        await msg.edit_text("❌ پلی‌لیستی پیدا نشد یا لینک نامعتبر است.")
        return

    text = f"📋 *{len(entries)} ویدیو پیدا شد:*\n\n"
    for i, e in enumerate(entries, 1):
        text += f"{i}. {e['title']}\n"
    text += "\nبرای شروع دانلود دکمه زیر را بزنید:"

    pl_key = f"pl_{user.id}"
    context.bot_data[pl_key] = entries
    context.bot_data[f"{pl_key}_quality"] = "720p"

    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("📥 دانلود همه (720p)", callback_data=f"pl_dl|{pl_key}|720p"),
        InlineKeyboardButton("🎵 همه MP3",          callback_data=f"pl_dl|{pl_key}|audio"),
    ]])
    await msg.edit_text(text, parse_mode=ParseMode.MARKDOWN, reply_markup=kb)


async def handle_playlist_dl(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user

    parts = query.data.split("|")
    if len(parts) != 3:
        return
    _, pl_key, quality = parts
    entries = context.bot_data.get(pl_key, [])
    if not entries:
        await query.edit_message_text("❌ لیست منقضی شد. دوباره /playlist را اجرا کنید.")
        return

    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass

    audio_only = quality == "audio"
    status = await query.message.reply_text(f"📋 شروع دانلود {len(entries)} ویدیو...")

    from handlers.download import _run_download
    from utils.concurrency import increment, decrement
    from downloader.detector import detect_platform
    for i, entry in enumerate(entries, 1):
        v_url = entry["url"]
        v_title = entry["title"]
        await status.edit_text(
            f"📋 دانلود {i} از {len(entries)}\n*{v_title}*...",
            parse_mode=ParseMode.MARKDOWN,
        )
        part_status = await query.message.reply_text(
            f"⬇️ [{i}/{len(entries)}] *{v_title}*",
            parse_mode=ParseMode.MARKDOWN,
        )
        increment(user.id)
        try:
            await _run_download(
                url=v_url, quality=quality, user=user,
                status_msg=part_status, platform=detect_platform(v_url),
                audio_only=audio_only,
            )
        except Exception as e:
            await part_status.edit_text(f"❌ ناموفق: {str(e)[:80]}")
        finally:
            decrement(user.id)

    await status.edit_text(f"✅ پلی‌لیست کامل شد! ({len(entries)} ویدیو)")


# ─── Quality callback ──────────────────────────────────────────────────────────

async def handle_quality_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    quality = query.data.replace("quality_", "")
    await db.upsert_user(user.id, user.username, user.first_name)
    await db.set_user_quality(user.id, quality)
    names = {"auto": "خودکار", "1080p": "1080p", "720p": "720p",
             "480p": "480p", "360p": "360p", "audio": "فقط صدا"}
    await query.edit_message_text(
        f"✅ کیفیت پیش‌فرض به *{names.get(quality, quality)}* تغییر یافت.",
        parse_mode=ParseMode.MARKDOWN,
    )


# ─── Helpers ───────────────────────────────────────────────────────────────────

def _fmt_dur(seconds) -> str:
    if not seconds:
        return "?"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _fmt_views(v) -> str:
    if not v:
        return "?"
    if v >= 1_000_000:
        return f"{v/1_000_000:.1f}M"
    if v >= 1_000:
        return f"{v/1_000:.0f}K"
    return str(v)
