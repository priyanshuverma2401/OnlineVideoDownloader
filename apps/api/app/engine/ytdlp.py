"""Thin wrapper around the yt-dlp Python module. Platform-agnostic: knows how to run
yt-dlp with our base options, nothing about specific sites."""
import os

from yt_dlp import YoutubeDL

from ..config import get_settings

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def base_ydl_opts() -> dict:
    """Options shared by every yt-dlp invocation (metadata and download)."""
    s = get_settings()
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "socket_timeout": s.request_timeout_sec,
        "retries": 3,
        "cachedir": False,
        "http_headers": {"User-Agent": _USER_AGENT},
    }
    if s.ytdlp_cookies_file and os.path.exists(s.ytdlp_cookies_file):
        opts["cookiefile"] = s.ytdlp_cookies_file
    return opts


def extract(url: str, extra_opts: dict) -> dict | None:
    """Extract metadata only (no download). Raises the raw yt-dlp exception on failure;
    callers map it via errors.map_ytdlp_error."""
    opts = base_ydl_opts()
    opts.update(extra_opts)
    with YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)
