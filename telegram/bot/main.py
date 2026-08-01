import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import structlog
from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, filters,
)

import database as db
from config import config
from handlers.commands import (
    cmd_start, cmd_help, cmd_quality, cmd_history,
    cmd_stats, cmd_settings, cmd_support,
    cmd_search, cmd_playlist,
    handle_quality_callback, handle_search_dl, handle_playlist_dl,
)
from handlers.download import (
    handle_url, handle_quality_pick,
    handle_cancel, handle_dismiss, handle_option_callback,
)
from handlers.admin import cmd_admin, cmd_broadcast, cmd_ban, cmd_unban, cmd_gstats
from utils.url_store import cleanup_expired
from utils.rate_limiter import cleanup_old_entries

# ── Structured logging ─────────────────────────────────────────────────────────
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
)
log = structlog.get_logger()


# ── Error handler ──────────────────────────────────────────────────────────────

async def error_handler(update, context):
    err = str(context.error) if context.error else ""
    if "Conflict" in err:
        return
    log.error("Unhandled error", error=err)


# ── Periodic jobs ──────────────────────────────────────────────────────────────

async def cleanup_job(context):
    """پاک‌سازی فایل‌های temp، URL cache، و rate limiter منقضی‌شده."""
    temp_dir = config.TEMP_DIR
    max_age = config.TEMP_MAX_AGE_SECONDS
    now = time.time()
    removed_files = 0
    try:
        for fname in os.listdir(temp_dir):
            fpath = os.path.join(temp_dir, fname)
            if os.path.isfile(fpath) and now - os.path.getmtime(fpath) > max_age:
                try:
                    os.remove(fpath)
                    removed_files += 1
                except Exception:
                    pass
    except Exception:
        pass

    removed_urls = cleanup_expired()
    removed_rl = cleanup_old_entries()

    if removed_files or removed_urls or removed_rl:
        log.info(
            "Cleanup done",
            temp_files=removed_files,
            url_cache=removed_urls,
            rate_limiter=removed_rl,
        )


# ── App builder ────────────────────────────────────────────────────────────────

def build_app() -> Application:
    app = Application.builder().token(config.TELEGRAM_BOT_TOKEN).build()

    # User commands
    app.add_handler(CommandHandler("start",    cmd_start))
    app.add_handler(CommandHandler("help",     cmd_help))
    app.add_handler(CommandHandler("quality",  cmd_quality))
    app.add_handler(CommandHandler("history",  cmd_history))
    app.add_handler(CommandHandler("stats",    cmd_stats))
    app.add_handler(CommandHandler("settings", cmd_settings))
    app.add_handler(CommandHandler("support",  cmd_support))
    app.add_handler(CommandHandler("search",   cmd_search))
    app.add_handler(CommandHandler("playlist", cmd_playlist))

    # Admin commands
    app.add_handler(CommandHandler("admin",     cmd_admin))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))
    app.add_handler(CommandHandler("ban",       cmd_ban))
    app.add_handler(CommandHandler("unban",     cmd_unban))
    app.add_handler(CommandHandler("gstats",    cmd_gstats))

    # Callbacks
    app.add_handler(CallbackQueryHandler(handle_quality_callback, pattern=r"^quality_"))
    app.add_handler(CallbackQueryHandler(handle_quality_pick,     pattern=r"^dq_"))
    app.add_handler(CallbackQueryHandler(handle_cancel,           pattern=r"^cancel\|"))
    app.add_handler(CallbackQueryHandler(handle_dismiss,          pattern=r"^dismiss$"))
    app.add_handler(CallbackQueryHandler(handle_search_dl,        pattern=r"^search_dl\|"))
    app.add_handler(CallbackQueryHandler(handle_playlist_dl,      pattern=r"^pl_dl\|"))
    app.add_handler(CallbackQueryHandler(handle_option_callback,  pattern=r"^dl_"))

    # URL messages
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & filters.Regex(r"https?://"),
        handle_url,
    ))

    app.add_error_handler(error_handler)
    return app


# ── Entry point ────────────────────────────────────────────────────────────────

async def post_init(app: Application):
    """اجرا بعد از شروع ربات — init async db."""
    await db.init_db()
    log.info("Database ready")


def main():
    log.info("Starting Telegram Downloader Bot v2")
    os.makedirs(config.TEMP_DIR, exist_ok=True)

    app = build_app()
    app.post_init = post_init

    # job queue: هر ۳۰ دقیقه یه بار cleanup
    app.job_queue.run_repeating(cleanup_job, interval=1800, first=60)

    log.info("Bot polling started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
