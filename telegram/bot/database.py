"""
database.py — async SQLite via aiosqlite
همه توابع async هستن تا event loop رو بلاک نکنن
"""
import aiosqlite
import asyncio
from datetime import date
from typing import Optional, List
from config import config
import structlog

log = structlog.get_logger()

_DB_PATH = config.DB_PATH


# ─── Init ──────────────────────────────────────────────────────────────────────

async def init_db():
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id    INTEGER PRIMARY KEY,
                username   TEXT,
                first_name TEXT,
                is_premium INTEGER DEFAULT 0,
                is_banned  INTEGER DEFAULT 0,
                preferred_quality TEXT DEFAULT 'auto',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Migrate older DBs
        try:
            await db.execute("ALTER TABLE users ADD COLUMN is_banned INTEGER DEFAULT 0")
        except Exception:
            pass

        await db.execute("""
            CREATE TABLE IF NOT EXISTS downloads (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                url        TEXT NOT NULL,
                platform   TEXT,
                title      TEXT,
                file_size  INTEGER,
                status     TEXT DEFAULT 'pending',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS daily_limits (
                user_id INTEGER NOT NULL,
                date    TEXT    NOT NULL,
                count   INTEGER DEFAULT 0,
                PRIMARY KEY (user_id, date)
            )
        """)
        # Index for faster history/dupe queries
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_dl_user_created ON downloads (user_id, created_at DESC)"
        )
        await db.commit()
    log.info("Database initialized", path=_DB_PATH)


# ─── User ops ──────────────────────────────────────────────────────────────────

async def upsert_user(user_id: int, username: Optional[str], first_name: Optional[str]):
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("""
            INSERT INTO users (user_id, username, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username   = excluded.username,
                first_name = excluded.first_name
        """, (user_id, username, first_name))
        await db.commit()


async def get_user(user_id: int) -> Optional[dict]:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_user_quality(user_id: int) -> str:
    user = await get_user(user_id)
    return user["preferred_quality"] if user else "auto"


async def set_user_quality(user_id: int, quality: str):
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute(
            "UPDATE users SET preferred_quality = ? WHERE user_id = ?",
            (quality, user_id)
        )
        await db.commit()


async def check_and_increment_limit(user_id: int, is_premium: bool) -> bool:
    today = date.today().isoformat()
    limit = config.PREMIUM_DAILY_LIMIT if is_premium else config.FREE_DAILY_LIMIT
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT count FROM daily_limits WHERE user_id = ? AND date = ?",
            (user_id, today)
        )
        row = await cur.fetchone()
        current = row["count"] if row else 0
        if current >= limit:
            return False
        if row:
            await db.execute(
                "UPDATE daily_limits SET count = count + 1 WHERE user_id = ? AND date = ?",
                (user_id, today)
            )
        else:
            await db.execute(
                "INSERT INTO daily_limits (user_id, date, count) VALUES (?, ?, 1)",
                (user_id, today)
            )
        await db.commit()
        return True


async def add_download(user_id: int, url: str, platform: str,
                       title: str, file_size: int, status: str):
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("""
            INSERT INTO downloads (user_id, url, platform, title, file_size, status)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, url, platform, title, file_size, status))
        await db.commit()


async def get_user_history(user_id: int, limit: int = 10) -> list:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""
            SELECT * FROM downloads WHERE user_id = ?
            ORDER BY created_at DESC LIMIT ?
        """, (user_id, limit))
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def get_stats(user_id: int) -> dict:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        total = (await (await db.execute(
            "SELECT COUNT(*) as cnt FROM downloads WHERE user_id = ?", (user_id,)
        )).fetchone())["cnt"]
        today_count = (await (await db.execute("""
            SELECT COUNT(*) as cnt FROM downloads
            WHERE user_id = ? AND DATE(created_at) = DATE('now')
        """, (user_id,))).fetchone())["cnt"]
        row = await (await db.execute(
            "SELECT count FROM daily_limits WHERE user_id = ? AND date = DATE('now')",
            (user_id,)
        )).fetchone()
        used_today = row["count"] if row else 0
        return {"total": total, "today": today_count, "used_today": used_today}


async def get_global_stats() -> dict:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async def _cnt(sql, *args):
            return (await (await db.execute(sql, args)).fetchone())["cnt"]
        users     = await _cnt("SELECT COUNT(*) as cnt FROM users")
        downloads = await _cnt("SELECT COUNT(*) as cnt FROM downloads")
        success   = await _cnt("SELECT COUNT(*) as cnt FROM downloads WHERE status LIKE 'success%'")
        failed    = await _cnt("SELECT COUNT(*) as cnt FROM downloads WHERE status IN ('failed','timeout','send_failed')")
        today     = await _cnt("SELECT COUNT(*) as cnt FROM downloads WHERE DATE(created_at) = DATE('now')")
        return {"users": users, "downloads": downloads,
                "success": success, "failed": failed, "today": today}


async def get_platform_stats() -> list:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""
            SELECT platform, COUNT(*) as cnt FROM downloads
            WHERE platform IS NOT NULL AND platform != ''
            GROUP BY platform ORDER BY cnt DESC LIMIT 10
        """)
        return [dict(r) for r in await cur.fetchall()]


async def get_all_user_ids() -> List[int]:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT user_id FROM users WHERE is_banned = 0 OR is_banned IS NULL"
        )
        return [r["user_id"] for r in await cur.fetchall()]


async def ban_user(user_id: int):
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute(
            "INSERT INTO users (user_id, is_banned) VALUES (?, 1) "
            "ON CONFLICT(user_id) DO UPDATE SET is_banned = 1",
            (user_id,)
        )
        await db.commit()


async def unban_user(user_id: int):
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("UPDATE users SET is_banned = 0 WHERE user_id = ?", (user_id,))
        await db.commit()


async def is_banned(user_id: int) -> bool:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT is_banned FROM users WHERE user_id = ?", (user_id,)
        )
        row = await cur.fetchone()
        return bool(row and row["is_banned"])


async def get_recent_download(user_id: int, url: str, hours: int = 24) -> Optional[dict]:
    """Return most recent successful download of this URL by user within N hours, or None."""
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""
            SELECT * FROM downloads
            WHERE user_id = ? AND url = ?
              AND status IN ('success', 'partial', 'cloud')
              AND created_at >= datetime('now', ? || ' hours')
            ORDER BY created_at DESC LIMIT 1
        """, (user_id, url, f"-{hours}"))
        row = await cur.fetchone()
        return dict(row) if row else None
