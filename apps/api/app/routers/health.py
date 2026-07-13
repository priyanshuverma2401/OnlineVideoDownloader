"""Liveness endpoint — also used by Render's health check."""
import shutil

from fastapi import APIRouter
from yt_dlp.version import __version__ as ytdlp_version

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "ytDlpVersion": ytdlp_version,
        "ffmpeg": shutil.which("ffmpeg") is not None,
    }
