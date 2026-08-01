import os
import math
import asyncio
import json
import aiohttp
import aiofiles
import structlog
from typing import Optional, List
from config import config

log = structlog.get_logger()

MAX_PART_MB = 47


def get_temp_path(filename: str) -> str:
    os.makedirs(config.TEMP_DIR, exist_ok=True)
    return os.path.join(config.TEMP_DIR, filename)


async def delete_file(path: str):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception as e:
        log.warning("Failed to delete file", path=path, error=str(e))


async def delete_files(paths: List[str]):
    for p in paths:
        await delete_file(p)


async def _probe_duration(input_path: str) -> float:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", input_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await proc.communicate()
    try:
        info = json.loads(stdout)
        return float(info.get("format", {}).get("duration", 0))
    except Exception:
        return 0.0


async def compress_video(input_path: str, output_path: str, target_mb: int = 45) -> bool:
    """Two-pass compress video to target size."""
    target_bytes = target_mb * 1024 * 1024
    try:
        duration = await _probe_duration(input_path)
        if duration <= 0:
            duration = 120

        target_bits = target_bytes * 8
        target_bitrate = int(target_bits / duration)
        video_bitrate = int(target_bitrate * 0.85)
        audio_bitrate = min(128000, target_bitrate - video_bitrate)
        if audio_bitrate < 48000:
            audio_bitrate = 48000

        cmd = [
            "ffmpeg", "-i", input_path,
            "-b:v", str(video_bitrate),
            "-b:a", str(audio_bitrate),
            "-maxrate", str(int(video_bitrate * 1.5)),
            "-bufsize", str(video_bitrate * 2),
            "-c:v", "libx264", "-c:a", "aac",
            "-preset", "fast",
            "-y", output_path,
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        if proc.returncode == 0 and os.path.exists(output_path):
            if os.path.getsize(output_path) <= target_bytes:
                return True
        return False
    except Exception as e:
        log.error("Compression failed", error=str(e))
        return False


async def split_by_size(input_path: str, max_mb: int = MAX_PART_MB) -> List[str]:
    """
    Split video into N equal-duration parts where each part fits within max_mb.
    Returns list of output file paths (numbered 1ofN, 2ofN ...).
    """
    max_bytes = max_mb * 1024 * 1024
    file_size = os.path.getsize(input_path)
    if file_size <= max_bytes:
        return [input_path]

    duration = await _probe_duration(input_path)
    if duration <= 0:
        log.error("Cannot split: duration unknown")
        return []

    num_parts = math.ceil(file_size / max_bytes)
    seg_dur = duration / num_parts
    base = os.path.splitext(input_path)[0]
    parts = []

    for i in range(num_parts):
        start = i * seg_dur
        out = f"{base}_p{i+1}of{num_parts}.mp4"
        cmd = [
            "ffmpeg", "-ss", str(start),
            "-i", input_path,
            "-t", str(seg_dur),
            "-c", "copy",
            "-avoid_negative_ts", "1",
            "-y", out,
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        if os.path.exists(out):
            parts.append(out)

    return parts


async def merge_parts(part_files: List[str], output_path: str) -> bool:
    if not part_files:
        return False
    list_path = output_path + ".txt"
    try:
        with open(list_path, "w") as f:
            for p in part_files:
                f.write(f"file '{os.path.abspath(p)}'\n")
        cmd = ["ffmpeg", "-f", "concat", "-safe", "0",
               "-i", list_path, "-c", "copy", "-y", output_path]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        return proc.returncode == 0 and os.path.exists(output_path)
    except Exception as e:
        log.error("Merge failed", error=str(e))
        return False
    finally:
        try:
            os.remove(list_path)
        except Exception:
            pass


async def upload_to_transfer_sh(file_path: str) -> Optional[str]:
    try:
        filename = os.path.basename(file_path)
        url = f"{config.TRANSFER_SH_URL}/{filename}"
        async with aiohttp.ClientSession() as session:
            async with aiofiles.open(file_path, "rb") as f:
                data = await f.read()
            async with session.put(
                url, data=data, timeout=aiohttp.ClientTimeout(total=180)
            ) as resp:
                if resp.status == 200:
                    return (await resp.text()).strip()
    except Exception as e:
        log.error("Upload to transfer.sh failed", error=str(e))
    return None
