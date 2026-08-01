import asyncio
import aiohttp
import structlog
from typing import Optional, Tuple
import yt_dlp

log = structlog.get_logger()

MAX_SIZE_BYTES = 50 * 1024 * 1024  # 50MB


async def get_size_via_head(url: str, session: aiohttp.ClientSession) -> Optional[int]:
    try:
        async with session.head(url, allow_redirects=True, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            cl = resp.headers.get("Content-Length")
            if cl:
                return int(cl)
    except Exception as e:
        log.debug("HEAD request failed", url=url, error=str(e))
    return None


def extract_ytdlp_info(url: str, quality: str = "auto") -> Optional[dict]:
    format_selector = _build_format_selector(quality)
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "format": format_selector,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return info
    except Exception as e:
        log.debug("yt-dlp extract info failed", url=url, error=str(e))
        return None


def _build_format_selector(quality: str) -> str:
    if quality == "audio":
        return "bestaudio/best"
    if quality == "360p":
        return "bestvideo[height<=360]+bestaudio/best[height<=360]/worst"
    if quality == "480p":
        return "bestvideo[height<=480]+bestaudio/best[height<=480]/worst"
    if quality == "720p":
        return "bestvideo[height<=720]+bestaudio/best[height<=720]/worst"
    if quality == "1080p":
        return "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
    # auto: best available
    return "bestvideo+bestaudio/best"


async def check_file_size(url: str, quality: str = "auto") -> Tuple[Optional[int], Optional[dict]]:
    """
    Returns (file_size_bytes, ytdlp_info_or_None).
    Tries yt-dlp first, then HTTP HEAD.
    """
    loop = asyncio.get_event_loop()
    info = await loop.run_in_executor(None, extract_ytdlp_info, url, quality)
    if info:
        size = info.get("filesize") or info.get("filesize_approx")
        if not size:
            size = _sum_format_sizes(info)
        return size, info

    async with aiohttp.ClientSession() as session:
        size = await get_size_via_head(url, session)
        return size, None


def _sum_format_sizes(info: dict) -> Optional[int]:
    requested = info.get("requested_formats")
    if requested:
        total = 0
        for fmt in requested:
            s = fmt.get("filesize") or fmt.get("filesize_approx") or 0
            total += s
        return total if total > 0 else None
    fmt = info.get("format") or {}
    s = info.get("filesize") or info.get("filesize_approx")
    return s


def format_size(size_bytes: Optional[int]) -> str:
    if size_bytes is None:
        return "Unknown"
    mb = size_bytes / (1024 * 1024)
    if mb >= 1:
        return f"{mb:.1f}MB"
    kb = size_bytes / 1024
    return f"{kb:.0f}KB"


def format_duration(seconds: Optional[int]) -> str:
    if seconds is None:
        return "Unknown"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"
