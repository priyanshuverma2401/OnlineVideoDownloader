"""Provider interface — the extensibility core. Adding a new platform means adding one
subclass and registering it. Nothing else in the codebase changes."""
from abc import ABC
from urllib.parse import urlparse

from ..models import Capabilities


class BaseProvider(ABC):
    name: str = "base"
    hostnames: tuple[str, ...] = ()
    caps: Capabilities = Capabilities(playlist=False, audio=True, max_height=None)
    needs_cookies: bool = False

    def matches(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        return any(host == d or host.endswith("." + d) for d in self.hostnames)

    def is_playlist(self, url: str) -> bool:
        return False

    def canonical_entry_url(self, entry: dict) -> str:
        return entry.get("url") or entry.get("webpage_url") or entry.get("id") or ""

    def entry_thumbnail(self, entry: dict) -> str | None:
        thumbs = entry.get("thumbnails")
        if thumbs:
            return thumbs[-1].get("url")
        return entry.get("thumbnail")
