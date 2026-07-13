"""Download orchestration: run yt-dlp (+ ffmpeg) into a per-request temp dir, then the
router streams the finished file to the client and deletes the dir afterwards.

v1 uses temp-file-then-stream for correctness (seekable MP4, MP3 transcode). A zero-disk
stdout-streaming fast path for progressive formats is a documented future optimization."""
import glob
import os
import shutil
import tempfile

from starlette.concurrency import run_in_threadpool
from yt_dlp import YoutubeDL

from ..errors import AppError, map_ytdlp_error
from .ytdlp import base_ydl_opts

CONTENT_TYPES = {
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mkv": "video/x-matroska",
    "mov": "video/quicktime",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "opus": "audio/ogg",
    "wav": "audio/wav",
}


def _run_download(opts: dict, url: str) -> None:
    with YoutubeDL(opts) as ydl:
        ydl.download([url])


async def prepare_file(
    url: str,
    format_id: str,
    mode: str,
    container: str,
    semaphore,
) -> tuple[str, str]:
    """Download into a temp dir. Returns (file_path, temp_dir). The caller MUST delete
    temp_dir after streaming (done via a Starlette BackgroundTask)."""
    tmpdir = tempfile.mkdtemp(prefix="ovd_")
    opts = base_ydl_opts()
    opts.update({
        "outtmpl": os.path.join(tmpdir, "%(title).80s.%(ext)s"),
        "noplaylist": True,
        "format": format_id or "best",
        "restrictfilenames": False,
    })
    if mode == "audio":
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }]
    else:
        opts["merge_output_format"] = container or "mp4"

    # Bound concurrent heavy work to protect the instance.
    async with semaphore:
        try:
            await run_in_threadpool(_run_download, opts, url)
        except AppError:
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise
        except Exception as exc:  # yt-dlp DownloadError etc.
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise map_ytdlp_error(str(exc))

    files = [
        p for p in glob.glob(os.path.join(tmpdir, "*"))
        if os.path.isfile(p) and not p.endswith(".part")
    ]
    if not files:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise AppError("EXTRACTOR_ERROR", "The download produced no file.", 502)

    path = max(files, key=os.path.getsize)
    return path, tmpdir
