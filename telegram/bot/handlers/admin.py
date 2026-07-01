import asyncio
import structlog
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
import database as db
from config import config
from utils.concurrency import get_stats as get_concurrency_stats

log = structlog.get_logger()


def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_USER_IDS


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.message.reply_text("⛔ دسترسی ندارید.")
        return

    stats = await db.get_global_stats()
    cc = get_concurrency_stats()
    text = (
        "🔧 *پنل ادمین*\n\n"
        f"👥 کل کاربران: *{stats['users']}*\n"
        f"📥 کل دانلودها: *{stats['downloads']}*\n"
        f"✅ موفق: *{stats['success']}*\n"
        f"❌ ناموفق: *{stats['failed']}*\n"
        f"📅 دانلود امروز: *{stats['today']}*\n"
        f"⚡ دانلود فعال: *{cc['global']}*\n\n"
        "*دستورات:*\n"
        "/broadcast `<متن>` - ارسال به همه\n"
        "/ban `<user_id>` - مسدود کردن\n"
        "/unban `<user_id>` - رفع مسدودیت\n"
        "/gstats - آمار کامل"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.message.reply_text("⛔ دسترسی ندارید.")
        return

    if not context.args:
        await update.message.reply_text("استفاده: /broadcast <متن پیام>")
        return

    text = " ".join(context.args)
    user_ids = await db.get_all_user_ids()
    sent = 0
    failed = 0

    status = await update.message.reply_text(f"📢 در حال ارسال به {len(user_ids)} کاربر...")
    for uid in user_ids:
        try:
            await context.bot.send_message(
                uid, f"📢 *اطلاعیه:*\n\n{text}",
                parse_mode=ParseMode.MARKDOWN
            )
            sent += 1
        except Exception:
            failed += 1
        # جلوگیری از flood
        await asyncio.sleep(0.05)

    await status.edit_text(f"✅ ارسال شد:\n✔️ موفق: {sent}\n❌ ناموفق: {failed}")


async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.message.reply_text("⛔ دسترسی ندارید.")
        return

    if not context.args:
        await update.message.reply_text("استفاده: /ban <user_id>")
        return

    try:
        target_id = int(context.args[0])
        await db.ban_user(target_id)
        await update.message.reply_text(f"✅ کاربر {target_id} مسدود شد.")
    except ValueError:
        await update.message.reply_text("❌ شناسه کاربر نامعتبر.")


async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.message.reply_text("⛔ دسترسی ندارید.")
        return

    if not context.args:
        await update.message.reply_text("استفاده: /unban <user_id>")
        return

    try:
        target_id = int(context.args[0])
        await db.unban_user(target_id)
        await update.message.reply_text(f"✅ مسدودیت کاربر {target_id} برداشته شد.")
    except ValueError:
        await update.message.reply_text("❌ شناسه کاربر نامعتبر.")


async def cmd_gstats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.message.reply_text("⛔ دسترسی ندارید.")
        return

    stats = await db.get_global_stats()
    platform_breakdown = await db.get_platform_stats()
    cc = get_concurrency_stats()

    text = (
        "📊 *آمار کامل ربات*\n\n"
        f"👥 کاربران: *{stats['users']}*\n"
        f"📥 کل دانلود: *{stats['downloads']}*\n"
        f"✅ موفق: *{stats['success']}*\n"
        f"❌ ناموفق: *{stats['failed']}*\n"
        f"📅 امروز: *{stats['today']}*\n"
        f"⚡ دانلود فعال الان: *{cc['global']}*\n\n"
        "*پلتفرم‌ها:*\n"
    )
    for row in platform_breakdown[:8]:
        text += f"  • {row['platform']}: {row['cnt']}\n"
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
