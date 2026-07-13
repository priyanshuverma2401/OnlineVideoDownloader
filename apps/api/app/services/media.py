"""Orchestration layer: validate → pick provider → call engine → shape response.
No HTTP details here; no platform quirks here (those live in providers)."""
from urllib.parse import urlparse

from ..engine.formats import build_video_formats, recommended
from ..engine.ytdlp import extract
from ..errors import AppError, map_ytdlp_error
from ..models import PlaylistEntry, PlaylistMeta, VideoMeta
from ..providers.base import BaseProvider
from ..providers.registry import resolve


def validate_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise AppError("INVALID_URL", "That doesn't look like a valid link.", 400)


def _best_thumb(info: dict) -> str | None:
    if info.get("thumbnail"):
        return info["thumbnail"]
    thumbs = info.get("thumbnails")
    if thumbs:
        return thumbs[-1].get("url")
    return None


def _duration(value) -> int | None:
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def get_metadata(url: str) -> VideoMeta | PlaylistMeta:
    validate_public_url(url)
    provider = resolve(url)          # raises UNSUPPORTED_URL for unknown hosts (SSRF guard)
    playlist = provider.is_playlist(url)

    extra = {"skip_download": True, "noplaylist": not playlist}
    if playlist:
        extra["extract_flat"] = "in_playlist"

    try:
        info = extract(url, extra)
    except AppError:
        raise
    except Exception as exc:
        raise map_ytdlp_error(str(exc))

    if info is None:
        raise AppError("NOT_FOUND", "Nothing was found at this link.", 404)

    if playlist or info.get("_type") == "playlist":
        return _build_playlist(info, provider)
    return _build_video(info, provider)


def _build_video(info: dict, provider: BaseProvider) -> VideoMeta:
    formats = build_video_formats(info, max_height=provider.caps.max_height)
    return VideoMeta(
        provider=provider.name,
        id=str(info.get("id") or ""),
        title=info.get("title") or "video",
        uploader=info.get("uploader") or info.get("channel"),
        duration_sec=_duration(info.get("duration")),
        thumbnail=_best_thumb(info),
        formats=formats,
        recommended=recommended(formats),
    )


def _build_playlist(info: dict, provider: BaseProvider) -> PlaylistMeta:
    entries: list[PlaylistEntry] = []
    for e in (info.get("entries") or []):
        if not e:
            continue
        entries.append(PlaylistEntry(
            id=str(e.get("id") or ""),
            title=e.get("title") or "video",
            url=provider.canonical_entry_url(e),
            duration_sec=_duration(e.get("duration")),
            thumbnail=provider.entry_thumbnail(e),
        ))
    return PlaylistMeta(
        provider=provider.name,
        title=info.get("title") or "Playlist",
        count=len(entries),
        entries=entries,
    )
