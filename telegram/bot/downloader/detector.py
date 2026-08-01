import re
from typing import Optional

PLATFORM_PATTERNS = {
    "youtube": [
        r"(?:https?://)?(?:www\.)?youtu(?:be\.com/(?:watch\?v=|shorts/|embed/)|\.be/)[\w-]+",
    ],
    "instagram": [
        r"(?:https?://)?(?:www\.)?instagram\.com/(?:p|reel|stories|tv)/[\w-]+",
    ],
    "tiktok": [
        r"(?:https?://)?(?:www\.|vm\.)?tiktok\.com/(?:@[\w.]+/video/\d+|[\w-]+)",
    ],
    "twitter": [
        r"(?:https?://)?(?:www\.)?(?:twitter|x)\.com/\w+/status/\d+",
    ],
    "facebook": [
        r"(?:https?://)?(?:www\.)?(?:facebook|fb)\.com/(?:watch/?\?v=\d+|[\w./]+/videos/\d+|reel/\d+)",
    ],
    "vimeo": [
        r"(?:https?://)?(?:www\.)?vimeo\.com/\d+",
    ],
    "dailymotion": [
        r"(?:https?://)?(?:www\.)?dailymotion\.com/video/[\w]+",
    ],
    "soundcloud": [
        r"(?:https?://)?(?:www\.)?soundcloud\.com/[\w-]+/[\w-]+",
    ],
    "reddit": [
        r"(?:https?://)?(?:www\.)?reddit\.com/r/\w+/comments/[\w]+",
        r"(?:https?://)?v\.redd\.it/[\w]+",
    ],
    "twitch": [
        r"(?:https?://)?(?:www\.)?twitch\.tv/\w+/clip/[\w-]+",
        r"(?:https?://)?clips\.twitch\.tv/[\w-]+",
    ],
    "pinterest": [
        r"(?:https?://)?(?:www\.)?pinterest\.com/pin/\d+",
        r"(?:https?://)?pin\.it/[\w]+",
    ],
}

PLATFORM_EMOJIS = {
    "youtube": "🎬",
    "instagram": "📷",
    "tiktok": "🎵",
    "twitter": "🐦",
    "facebook": "👥",
    "vimeo": "🎥",
    "dailymotion": "📹",
    "soundcloud": "🎧",
    "reddit": "🔴",
    "twitch": "🟣",
    "pinterest": "📌",
    "generic": "🌐",
}


def detect_platform(url: str) -> str:
    for platform, patterns in PLATFORM_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, url, re.IGNORECASE):
                return platform
    return "generic"


def get_platform_emoji(platform: str) -> str:
    return PLATFORM_EMOJIS.get(platform, "🌐")
