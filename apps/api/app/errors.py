"""Typed error taxonomy. yt-dlp exceptions are mapped to stable codes the UI can render
as honest, specific messages — one of our key differentiators over the competition."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


class UnsupportedURLError(AppError):
    def __init__(self, url: str = ""):
        super().__init__("UNSUPPORTED_URL", "This link isn't supported yet.", 400)


def map_ytdlp_error(msg: str) -> AppError:
    """Translate a raw yt-dlp error string into a typed AppError."""
    m = (msg or "").lower()

    if "private" in m:
        return AppError("NOT_FOUND", "This video is private or unavailable.", 404)
    if "not available in your country" in m or "geo restrict" in m or "geo-restrict" in m:
        return AppError("GEO_BLOCKED", "This content is blocked in the server's region.", 451)
    if "confirm your age" in m or ("age" in m and "restrict" in m):
        return AppError("AGE_RESTRICTED", "Age-restricted content can't be fetched.", 403)
    if "not a bot" in m or "confirm you" in m:
        return AppError("LOGIN_REQUIRED", "The platform requires verification for this content.", 403)
    if "login required" in m or "requires authentication" in m or "log in" in m or "cookies" in m:
        return AppError("LOGIN_REQUIRED", "This content requires login and isn't public.", 403)
    if "video unavailable" in m or "not found" in m or "does not exist" in m or "removed" in m or "deleted" in m:
        return AppError("NOT_FOUND", "This video was removed or doesn't exist.", 404)
    if "requested format" in m or "no video formats" in m or "no formats" in m:
        return AppError("EXTRACTOR_ERROR", "No downloadable format was found.", 502)
    if "unsupported url" in m:
        return AppError("UNSUPPORTED_URL", "This link isn't supported yet.", 400)
    if "timed out" in m or "timeout" in m:
        return AppError("TIMEOUT", "The source took too long to respond.", 504)
    if "429" in m or "too many requests" in m:
        return AppError("RATE_LIMITED", "The platform is rate-limiting requests. Try again shortly.", 429)

    return AppError("EXTRACTOR_ERROR", "We couldn't process this link. The source may have changed.", 502)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": exc.message}},
        )
