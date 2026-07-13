"""Facebook provider — videos, reels, watch. Some items require login (cookies)."""
from ..models import Capabilities
from .base import BaseProvider


class FacebookProvider(BaseProvider):
    name = "facebook"
    hostnames = ("facebook.com", "fb.watch", "fb.com", "m.facebook.com")
    caps = Capabilities(playlist=False, audio=True, max_height=None)
    needs_cookies = True
