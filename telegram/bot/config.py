import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


def _load_dotenv_if_present() -> None:
    search_roots = [Path.cwd(), Path(__file__).resolve().parent, Path(__file__).resolve().parent.parent]
    seen: set[Path] = set()

    for base in search_roots:
        if base in seen:
            continue
        seen.add(base)

        current = base
        while True:
            env_path = current / ".env"
            if env_path.exists():
                for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("export "):
                        line = line[len("export "):].strip()
                    if "=" not in line:
                        continue

                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip()
                    if not key:
                        continue

                    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
                        value = value[1:-1]

                    os.environ.setdefault(key, value)
                break

            if current.parent == current:
                break
            current = current.parent


_load_dotenv_if_present()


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
