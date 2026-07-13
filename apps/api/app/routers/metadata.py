"""POST /api/v1/metadata — resolve a URL to a video or playlist preview + formats."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..models import MetadataRequest
from ..services import media

router = APIRouter()


@router.post("/metadata")
async def metadata(request: Request, body: MetadataRequest):
    # yt-dlp extraction is blocking → run it off the event loop.
    result = await run_in_threadpool(media.get_metadata, body.url)
    return JSONResponse(content=result.model_dump(mode="json", by_alias=True))
