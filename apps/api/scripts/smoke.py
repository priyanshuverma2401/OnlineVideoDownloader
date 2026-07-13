"""Quick smoke test against a running server (no external deps).

Usage:
    python scripts/smoke.py                      # health + a YouTube metadata call
    python scripts/smoke.py "<video-or-playlist-url>"
"""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8000"
DEFAULT_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def _get(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.load(r)


def _post(path: str, body: dict) -> dict:
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def main() -> None:
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL

    print("→ GET /health")
    print(json.dumps(_get("/health"), indent=2))

    print(f"\n→ POST /api/v1/metadata  ({url})")
    meta = _post("/api/v1/metadata", {"url": url})
    # Trim formats/entries for readable output.
    preview = dict(meta)
    if "formats" in preview:
        preview["formats"] = f"[{len(meta['formats'])} formats]"
    if "entries" in preview:
        preview["entries"] = f"[{len(meta['entries'])} entries]"
    print(json.dumps(preview, indent=2))

    if meta.get("type") == "video":
        rec = meta.get("recommended", {})
        print("\nExample download URL (open in browser to save the file):")
        from urllib.parse import quote
        print(
            f"{BASE}/api/v1/download?url={quote(url, safe='')}"
            f"&formatId={quote(rec.get('video', 'best'), safe='')}&mode=video&container=mp4"
        )


if __name__ == "__main__":
    main()
