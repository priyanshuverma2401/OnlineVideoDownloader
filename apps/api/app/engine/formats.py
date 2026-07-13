"""Turn a raw yt-dlp `info` dict into a clean, curated format ladder for the UI.

We expose yt-dlp *format selectors* as `format_id` (opaque to the client). This keeps the
download robust: the client echoes the selector back and yt-dlp resolves the best matching
streams at download time."""
from ..models import Format


def _size(f: dict) -> int:
    return f.get("filesize") or f.get("filesize_approx") or 0


def build_video_formats(info: dict, max_height: int | None = None, container: str = "mp4") -> list[Format]:
    raw = info.get("formats") or []

    by_height: dict[int, list[dict]] = {}
    audio_only: list[dict] = []
    for f in raw:
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        has_v = bool(vcodec) and vcodec != "none"
        has_a = bool(acodec) and acodec != "none"
        h = f.get("height")
        if has_v and h:
            if max_height and h > max_height:
                continue
            by_height.setdefault(h, []).append(f)
        elif has_a and not has_v:
            audio_only.append(f)

    best_audio_size = max((_size(a) for a in audio_only), default=0)

    formats: list[Format] = []
    for h in sorted(by_height.keys(), reverse=True):
        cands = by_height[h]
        # A "progressive" format already contains audio+video → no ffmpeg merge needed.
        prog = next((f for f in cands if f.get("acodec") not in (None, "none")), None)
        best_v = max(cands, key=lambda f: (f.get("tbr") or 0))
        if prog:
            fid = prog.get("format_id")
            needs_mux = False
            size = _size(prog) or None
        else:
            fid = (
                f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={h}]+bestaudio/best[height<={h}]"
            )
            needs_mux = True
            size = (_size(best_v) + best_audio_size) or None
        formats.append(Format(
            format_id=fid,
            kind="video",
            container=container,
            height=h,
            fps=best_v.get("fps"),
            vcodec=best_v.get("vcodec") or None,
            note=f"{h}p",
            filesize_approx=size,
            needs_mux=needs_mux,
        ))

    # Fallback when a source exposes no height-tagged video formats (some IG/FB items).
    if not formats:
        formats.append(Format(
            format_id="best",
            kind="video",
            container=container,
            note="Best available",
            needs_mux=True,
        ))

    # Always offer an MP3 audio track (ffmpeg extracts it).
    formats.append(Format(
        format_id="bestaudio[ext=m4a]/bestaudio/best",
        kind="audio",
        container="mp3",
        note="MP3 audio",
        filesize_approx=best_audio_size or None,
        needs_mux=True,
    ))
    return formats


def recommended(formats: list[Format]) -> dict[str, str]:
    vids = [f for f in formats if f.kind == "video"]
    aud = next((f for f in formats if f.kind == "audio"), None)
    # Default to <=1080p for a sensible size/quality balance.
    pref = next((f for f in vids if f.height and f.height <= 1080), (vids[0] if vids else None))
    return {
        "video": pref.format_id if pref else "best",
        "audio": aud.format_id if aud else "bestaudio/best",
    }
