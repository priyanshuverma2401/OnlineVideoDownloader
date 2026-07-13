"""Instagram provider — reels, posts, IGTV. Many items require login (cookies)."""
from ..models import Capabilities
from .base import BaseProvider


class InstagramProvider(BaseProvider):
    name = "instagram"
    hostnames = ("instagram.com", "instagr.am", "ig.me")
    caps = Capabilities(playlist=False, audio=True, max_height=None)
    needs_cookies = True
