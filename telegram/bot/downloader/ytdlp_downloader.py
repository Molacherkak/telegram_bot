import asyncio
import os
import time
import structlog
from typing import Optional, Callable, Tuple, Dict, List
from config import config
from utils.size_checker import _build_format_selector

log = structlog.get_logger()

MAX_BYTES = config.MAX_FILE_SIZE


class ProgressTracker:
    """Thread-safe progress reporter: yt-dlp thread → asyncio event loop."""

    def __init__(self, callback: Optional[Callable], loop: asyncio.AbstractEventLoop):
        self.callback = callback
        self.loop = loop
        self.last_update = 0

    def hook(self, d: dict):
        if d["status"] != "downloading" or not self.callback:
            return
        now = time.time()
        if now - self.last_update < 3:
            return
        self.last_update = now
        downloaded = d.get("downloaded_bytes", 0)
        total = d.get("total_bytes") or d.get("total_bytes_estimate", 0)
        if total <= 0:
            return
        pct = downloaded / total * 100
        try:
            asyncio.run_coroutine_threadsafe(
                self.callback(pct, downloaded, total), self.loop
            )
        except Exception:
            pass


def _base_opts(output_path: str, format_sel: str, progress_hook) -> dict:
    opts = {
        "format": format_sel,
        "outtmpl": output_path,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [progress_hook] if progress_hook else [],
        "merge_output_format": "mp4",
        "postprocessors": [],
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 3,
    }
    if config.COOKIES_FILE and os.path.exists(config.COOKIES_FILE):
        opts["cookiefile"] = config.COOKIES_FILE
    return opts


def _find_file(ydl, info: dict) -> Optional[str]:
    filename = ydl.prepare_filename(info)
    mp4 = filename.rsplit(".", 1)[0] + ".mp4"
    if os.path.exists(mp4):
        return mp4
    if os.path.exists(filename):
        return filename
    base = filename.rsplit(".", 1)[0]
    for ext in ["mp4", "mkv", "webm", "m4a", "mp3", "ogg", "flac"]:
        c = f"{base}.{ext}"
        if os.path.exists(c):
            return c
    return None


# ─── Size estimation ─────────────────────────────────────────────────────────

def _estimate_size_sync(url: str, quality: str) -> Optional[float]:
    """Return estimated size in MB, or None."""
    import yt_dlp
    opts = {
        "format": _build_format_selector(quality),
        "quiet": True, "no_warnings": True,
        "skip_download": True, "simulate": True,
    }
    if config.COOKIES_FILE and os.path.exists(config.COOKIES_FILE):
        opts["cookiefile"] = config.COOKIES_FILE
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            size = info.get("filesize") or info.get("filesize_approx")
            if not size:
                for fmt in info.get("requested_formats", []):
                    s = fmt.get("filesize") or fmt.get("filesize_approx") or 0
                    size = (size or 0) + s
            return round(size / 1024 / 1024, 1) if size else None
    except Exception:
        return None


async def estimate_quality_sizes(url: str) -> Dict[str, Optional[float]]:
    """Estimate MB for each quality concurrently (best-effort, 12s timeout)."""
    loop = asyncio.get_event_loop()
    qualities = ["auto", "1080p", "720p", "480p", "360p"]

    async def _one(q):
        try:
            size = await asyncio.wait_for(
                loop.run_in_executor(None, _estimate_size_sync, url, q),
                timeout=12,
            )
            return q, size
        except Exception:
            return q, None

    results = await asyncio.gather(*[_one(q) for q in qualities])
    return dict(results)


# ─── YouTube search ───────────────────────────────────────────────────────────

def _search_sync(query: str, limit: int = 6) -> List[dict]:
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True,
            "skip_download": True, "extract_flat": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            res = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
            return [
                {
                    "title":    e.get("title", "?")[:80],
                    "url":      e.get("url") or e.get("webpage_url", ""),
                    "duration": e.get("duration"),
                    "views":    e.get("view_count"),
                    "uploader": e.get("uploader") or e.get("channel", ""),
                }
                for e in (res.get("entries") or []) if e
            ]
    except Exception as exc:
        log.error("YouTube search failed", error=str(exc))
        return []


async def search_youtube(query: str, limit: int = 6) -> List[dict]:
    loop = asyncio.get_event_loop()
    return await asyncio.wait_for(
        loop.run_in_executor(None, _search_sync, query, limit),
        timeout=20,
    )


# ─── Playlist extraction ──────────────────────────────────────────────────────

def _playlist_entries_sync(url: str, max_count: int = 5) -> List[dict]:
    import yt_dlp
    opts = {
        "quiet": True, "no_warnings": True,
        "skip_download": True, "extract_flat": True,
        "playlistend": max_count,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            entries = info.get("entries") or []
            return [
                {
                    "title": e.get("title", "?")[:80],
                    "url":   e.get("url") or e.get("webpage_url", ""),
                }
                for e in entries[:max_count] if e
            ]
    except Exception as exc:
        log.error("Playlist extraction failed", error=str(exc))
        return []


async def get_playlist_entries(url: str, max_count: int = 5) -> List[dict]:
    loop = asyncio.get_event_loop()
    return await asyncio.wait_for(
        loop.run_in_executor(None, _playlist_entries_sync, url, max_count),
        timeout=25,
    )


# ─── Download functions ───────────────────────────────────────────────────────

def _download_sync(url: str, output_path: str, quality: str,
                   progress_hook, with_subtitles: bool = False) -> Tuple[bool, Optional[str]]:
    import yt_dlp
    fmt = _build_format_selector(quality)
    opts = _base_opts(output_path, fmt, progress_hook)
    if with_subtitles:
        opts["writeautomaticsub"] = True
        opts["writesubtitles"] = True
        opts["subtitleslangs"] = ["en", "fa", "ar"]
        opts["subtitlesformat"] = "srt"
        opts["postprocessors"].append({
            "key": "FFmpegEmbedSubtitle",
            "already_have_subtitle": False,
        })
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = _find_file(ydl, info)
            return (True, path) if path else (False, "File not found on disk")
    except yt_dlp.utils.DownloadError as e:
        return False, str(e)
    except Exception as e:
        return False, str(e)


def _audio_sync(url: str, output_path: str, progress_hook) -> Tuple[bool, Optional[str]]:
    import yt_dlp
    opts = {
        "format": "bestaudio/best",
        "outtmpl": output_path,
        "quiet": True, "no_warnings": True,
        "progress_hooks": [progress_hook] if progress_hook else [],
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
        "noplaylist": True, "socket_timeout": 30, "retries": 3,
    }
    if config.COOKIES_FILE and os.path.exists(config.COOKIES_FILE):
        opts["cookiefile"] = config.COOKIES_FILE
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            mp3 = filename.rsplit(".", 1)[0] + ".mp3"
            if os.path.exists(mp3):
                return True, mp3
            if os.path.exists(filename):
                return True, filename
            return False, "Audio file not found"
    except Exception as e:
        return False, str(e)


async def download_media(
    url: str, output_template: str, quality: str = "auto",
    progress_callback: Optional[Callable] = None,
    with_subtitles: bool = False,
) -> Tuple[bool, Optional[str]]:
    loop = asyncio.get_event_loop()
    tracker = ProgressTracker(callback=progress_callback, loop=loop)
    return await asyncio.wait_for(
        loop.run_in_executor(
            None, _download_sync,
            url, output_template, quality, tracker.hook, with_subtitles,
        ),
        timeout=config.DOWNLOAD_TIMEOUT,
    )


async def download_audio_only(
    url: str, output_template: str,
    progress_callback: Optional[Callable] = None,
) -> Tuple[bool, Optional[str]]:
    loop = asyncio.get_event_loop()
    tracker = ProgressTracker(callback=progress_callback, loop=loop)
    return await loop.run_in_executor(
        None, _audio_sync, url, output_template, tracker.hook
    )
