"""Pydantic DTOs. Field names are snake_case in Python but serialized as camelCase
(via the alias generator) so the JSON contract is JS-friendly for the Astro frontend."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Capabilities(CamelModel):
    playlist: bool
    audio: bool
    max_height: Optional[int] = None


class Format(CamelModel):
    format_id: str                       # a yt-dlp format selector (opaque to the client)
    kind: Literal["video", "audio"]
    container: str                       # mp4, webm, m4a, mp3
    height: Optional[int] = None
    fps: Optional[int] = None
    vcodec: Optional[str] = None
    acodec: Optional[str] = None
    abr: Optional[float] = None          # audio bitrate (kbps)
    filesize_approx: Optional[int] = None
    note: str                            # human label: "1080p", "MP3 audio"
    needs_mux: bool = False              # video+audio merge (ffmpeg) required


class VideoMeta(CamelModel):
    type: Literal["video"] = "video"
    provider: str
    id: str
    title: str
    uploader: Optional[str] = None
    duration_sec: Optional[int] = None
    thumbnail: Optional[str] = None
    formats: list[Format]
    recommended: dict[str, str]


class PlaylistEntry(CamelModel):
    id: str
    title: str
    url: str
    duration_sec: Optional[int] = None
    thumbnail: Optional[str] = None


class PlaylistMeta(CamelModel):
    type: Literal["playlist"] = "playlist"
    provider: str
    title: str
    count: int
    entries: list[PlaylistEntry]


class MetadataRequest(BaseModel):
    url: str
