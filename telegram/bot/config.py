import os
from dataclasses import dataclass, field
from typing import List


@dataclass
class Config:
    TELEGRAM_BOT_TOKEN: str
    MAX_FILE_SIZE: int = 50 * 1024 * 1024
    MAX_FILE_SIZE_MB: int = 50
    DOWNLOAD_TIMEOUT: int = 300
    MAX_CONCURRENT_PER_USER: int = 3
    MAX_CONCURRENT_GLOBAL: int = 10
    TEMP_DIR: str = "bot/temp"
    DB_PATH: str = "bot/bot.db"

    FREE_DAILY_LIMIT: int = 1000
    PREMIUM_DAILY_LIMIT: int = 1000

    TRANSFER_SH_URL: str = "https://transfer.sh"
    ADMIN_USER_IDS: List[int] = field(default_factory=list)
    COOKIES_FILE: str = ""
    TEMP_MAX_AGE_SECONDS: int = 3600  # 1 hour


def load_config() -> Config:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN environment variable is not set")

    admin_raw = os.environ.get("ADMIN_USER_IDS", "")
    admin_ids = []
    for part in admin_raw.split(","):
        part = part.strip()
        if part.isdigit():
            admin_ids.append(int(part))

    return Config(
        TELEGRAM_BOT_TOKEN=token,
        ADMIN_USER_IDS=admin_ids,
        COOKIES_FILE=os.environ.get("COOKIES_FILE", ""),
    )


config = load_config()
