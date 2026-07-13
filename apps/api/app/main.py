"""FastAPI application factory: CORS, rate limiting, concurrency guard, routers."""
import asyncio

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from .config import get_settings
from .errors import install_error_handlers
from .routers import download, health, metadata


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title=s.app_name,
        version="1.0.0",
        description="Download videos and audio from YouTube, Instagram, and Facebook.",
    )

    # --- Rate limiting (global per-IP default) ---
    limiter = Limiter(key_func=get_remote_address, default_limits=[f"{s.rate_limit_per_min}/minute"])
    app.state.limiter = limiter

    @app.exception_handler(RateLimitExceeded)
    async def _rate_limit_handler(request: Request, exc: RateLimitExceeded):
        return JSONResponse(
            status_code=429,
            content={"error": {"code": "RATE_LIMITED", "message": "Too many requests. Please slow down."}},
        )

    app.add_middleware(SlowAPIMiddleware)

    # --- CORS: only the Astro BFF origin may call us ---
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.origins_list(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    # --- Bound concurrent heavy downloads ---
    app.state.download_semaphore = asyncio.Semaphore(s.max_concurrent_downloads)

    install_error_handlers(app)

    app.include_router(health.router)
    app.include_router(metadata.router, prefix="/api/v1")
    app.include_router(download.router, prefix="/api/v1")
    return app


app = create_app()
