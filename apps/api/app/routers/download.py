"""GET /api/v1/download — streams the actual media file to the browser."""
import os
import re
import shutil
from urllib.parse import quote

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from ..engine.download import CONTENT_TYPES, prepare_file
from ..errors import AppError
from ..providers.registry import resolve

router = APIRouter()


def _iterfile(path: str):
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            yield chunk


@router.get("/download")
async def download(
    request: Request,
    url: str = Query(..., description="The video/playlist-entry URL"),
    formatId: str = Query("best", description="yt-dlp format selector from /metadata"),
    mode: str = Query("video", description="'video' or 'audio'"),
    container: str = Query("mp4", description="Preferred video container"),
    filename: str | None = Query(None, description="Optional override filename"),
):
    if mode not in ("video", "audio"):
        raise AppError("INVALID_URL", "mode must be 'video' or 'audio'.", 400)

    resolve(url)  # validates the host is supported (raises UNSUPPORTED_URL otherwise)

    semaphore = request.app.state.download_semaphore
    path, tmpdir = await prepare_file(url, formatId, mode, container, semaphore)

    base = filename or os.path.basename(path)
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else "bin"
    media_type = CONTENT_TYPES.get(ext, "application/octet-stream")
    ascii_name = re.sub(r"[^A-Za-z0-9._ -]", "_", base) or f"download.{ext}"

    headers = {
        "Content-Disposition": (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(base)}"
        ),
        "Content-Length": str(os.path.getsize(path)),
        "Cache-Control": "no-store",
    }
    return StreamingResponse(
        _iterfile(path),
        media_type=media_type,
        headers=headers,
        background=BackgroundTask(shutil.rmtree, tmpdir, True),
    )
