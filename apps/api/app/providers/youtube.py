"""YouTube provider — the richest platform: full quality ladder + playlists."""
from urllib.parse import parse_qs, urlparse

from ..models import Capabilities
from .base import BaseProvider


class YouTubeProvider(BaseProvider):
    name = "youtube"
    hostnames = ("youtube.com", "youtu.be", "youtube-nocookie.com")
    caps = Capabilities(playlist=True, audio=True, max_height=None)

    def is_playlist(self, url: str) -> bool:
        p = urlparse(url)
        q = parse_qs(p.query)
        if p.path.rstrip("/").endswith("/playlist"):
            return True
        # watch?v=...&list=... is treated as a single video; a bare list= is a playlist.
        if "list" in q and "v" not in q and "youtu.be" not in (p.hostname or ""):
            return True
        return False

    def canonical_entry_url(self, entry: dict) -> str:
        vid = entry.get("id")
        if vid:
            return f"https://www.youtube.com/watch?v={vid}"
        return super().canonical_entry_url(entry)

    def entry_thumbnail(self, entry: dict) -> str | None:
        vid = entry.get("id")
        if vid:
            return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        return super().entry_thumbnail(entry)
