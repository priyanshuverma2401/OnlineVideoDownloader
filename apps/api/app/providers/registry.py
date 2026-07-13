"""URL → Provider resolution. Register new platforms by appending to PROVIDERS."""
from ..errors import UnsupportedURLError
from .base import BaseProvider
from .facebook import FacebookProvider
from .instagram import InstagramProvider
from .youtube import YouTubeProvider

PROVIDERS: list[BaseProvider] = [
    YouTubeProvider(),
    InstagramProvider(),
    FacebookProvider(),
]


def resolve(url: str) -> BaseProvider:
    for provider in PROVIDERS:
        if provider.matches(url):
            return provider
    raise UnsupportedURLError(url)
