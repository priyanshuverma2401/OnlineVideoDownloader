# OnlineVideoDownloader.com — System Design

> Status: **Design / for approval** · 2026-07-13
> Backend: **Python 3.12 + FastAPI**, deployed to **Render** · Frontend: **Astro** on **Cloudflare Pages**
> Engine: **yt-dlp + ffmpeg** · This document defines *how the system works* before we write code.

---

## 1. System context (who talks to whom)

```
                                  ┌───────────────────────────────────────────┐
                                  │                 USER (browser)             │
                                  │   pastes a YouTube / Instagram / FB URL    │
                                  └───────────────┬───────────────────────────┘
                                                  │  HTTPS (HTML + JSON + file stream)
                                                  ▼
        ┌──────────────────────────────────────────────────────────────────────────┐
        │  FRONTEND — Astro on Cloudflare Pages   (OnlineVideoDownloader.com)        │
        │                                                                            │
        │  • Static SEO pages (SSG)          • Downloader island (tiny JS)           │
        │  • Astro server routes /api/* = thin BFF proxy → backend                   │
        │    (hides backend origin, adds CORS-free calls, light caching, rate hints) │
        └───────────────┬────────────────────────────────────────────────────────────┘
                        │  HTTPS (private) — backend base URL kept server-side
                        ▼
        ┌──────────────────────────────────────────────────────────────────────────┐
        │  BACKEND — FastAPI on Render   (api.onlinevideodownloader.com)             │
        │                                                                            │
        │   HTTP layer (routers)  →  Service layer  →  Provider layer  →  Engine     │
        │   /health /metadata /download /playlist        (yt-dlp module + subprocess)│
        │                                             ffmpeg (mux/convert)           │
        └───────────────┬────────────────────────────────────────────────────────────┘
                        │  outbound HTTPS (yt-dlp fetches from the real platform)
                        ▼
             YouTube  /  Instagram  /  Facebook   (public + auth-gated media)
```

**Why the BFF proxy on the Astro side:** the browser never sees or calls the backend
directly. The Astro server route forwards requests. This (a) hides the backend URL,
(b) avoids CORS entirely, (c) is the natural place for edge caching of metadata and basic
abuse throttling, and (d) lets us swap/scale the backend without touching the client.

---

## 2. Component responsibilities

| Component | Responsibility | Does NOT do |
|---|---|---|
| **Astro pages** | SEO HTML, layout, copy, structured data | No download logic |
| **Downloader island** | URL input, platform detect, format picker, progress UI, calls `/api/*` | Never calls backend directly |
| **Astro `/api/*` BFF** | Proxy to backend, cache metadata, hide origin, coarse rate-limit | No yt-dlp |
| **FastAPI routers** | HTTP contract, validation, streaming responses | No platform-specific logic |
| **Service layer** | Orchestrate: validate → pick provider → call engine → shape response | No HTTP details |
| **Provider layer** | Per-platform rules: URL match, capabilities, yt-dlp arg building, format normalization | No process spawning |
| **Engine** | Run yt-dlp (metadata + download), run ffmpeg, stream/temp-file mgmt | No knowledge of platforms |

Clean layering = testable, and adding a platform touches only the Provider layer.

---

## 3. API contract (backend)

Base: `/api/v1`. All responses JSON except `/download` (binary stream).

### `GET /health`
Liveness + engine version. Used by Render health checks.
```json
{ "status": "ok", "ytDlpVersion": "2026.07.01", "ffmpeg": true }
```

### `POST /metadata`
Resolve a URL to a preview + available formats (NO download). Handles single videos and
playlists — the `type` field discriminates.
```jsonc
// Request
{ "url": "https://youtube.com/watch?v=..." }

// Response — single video
{
  "type": "video",
  "provider": "youtube",
  "id": "dQw4w9WgXcQ",
  "title": "…",
  "uploader": "…",
  "durationSec": 213,
  "thumbnail": "https://…",
  "formats": [
    { "formatId": "137+140", "kind": "video", "container": "mp4",
      "height": 1080, "fps": 30, "vcodec": "avc1", "acodec": "mp4a",
      "filesizeApprox": 47185920, "note": "1080p", "needsMux": true },
    { "formatId": "18", "kind": "video", "container": "mp4",
      "height": 360, "filesizeApprox": 12582912, "note": "360p", "needsMux": false },
    { "formatId": "140", "kind": "audio", "container": "m4a",
      "acodec": "mp4a", "abr": 128, "note": "audio only" }
  ],
  "recommended": { "video": "137+140", "audio": "140" }
}

// Response — playlist
{
  "type": "playlist",
  "provider": "youtube",
  "title": "My Playlist",
  "count": 42,
  "entries": [
    { "id": "…", "title": "…", "durationSec": 200, "thumbnail": "https://…", "url": "https://…" }
  ]
}
```

### `GET /download`
Streams the actual file to the client.
```
GET /api/v1/download?url=<enc>&formatId=137%2B140&mode=video&container=mp4&filename=<opt>
→ 200  Content-Type: video/mp4
       Content-Disposition: attachment; filename="Title-1080p.mp4"
       Transfer-Encoding: chunked          (streamed, never fully buffered)
```
- `mode=audio` returns an MP3/M4A (ffmpeg extracts/transcodes).
- Errors return JSON with a typed `code` (see §8) and proper HTTP status.

### (Phase 2) `POST /jobs` + `GET /jobs/{id}` + `GET /jobs/{id}/archive`
Async playlist / bulk zip via a queue. Out of scope for v1, but the API is reserved so the
client contract is forward-compatible.

---

## 4. Data models (Pydantic)

```python
class Format(BaseModel):
    format_id: str
    kind: Literal["video", "audio"]
    container: str                 # mp4, webm, m4a, mp3
    height: int | None = None
    fps: int | None = None
    vcodec: str | None = None
    acodec: str | None = None
    abr: float | None = None       # audio bitrate
    filesize_approx: int | None = None
    note: str                      # human label: "1080p", "audio only"
    needs_mux: bool = False        # video+audio merge required (ffmpeg)

class VideoMeta(BaseModel):
    type: Literal["video"] = "video"
    provider: str
    id: str
    title: str
    uploader: str | None = None
    duration_sec: int | None = None
    thumbnail: str | None = None
    formats: list[Format]
    recommended: dict[str, str]

class PlaylistEntry(BaseModel):
    id: str; title: str; url: str
    duration_sec: int | None = None
    thumbnail: str | None = None

class PlaylistMeta(BaseModel):
    type: Literal["playlist"] = "playlist"
    provider: str; title: str; count: int
    entries: list[PlaylistEntry]
```
Shared with the frontend as a generated TS type mirror (kept in `packages/shared` or a
hand-synced `types.ts`) so the contract can't silently drift.

---

## 5. Provider layer (the extensibility core, in Python)

```python
class Provider(Protocol):
    name: str
    def matches(self, url: str) -> bool: ...
    @property
    def capabilities(self) -> Capabilities: ...        # playlist?, audio?, max_quality
    def normalize_formats(self, info: dict) -> list[Format]: ...
    def ydl_opts(self, opts: DownloadOpts) -> dict: ...  # per-platform yt-dlp options

# registry.py
PROVIDERS = [YouTubeProvider(), InstagramProvider(), FacebookProvider()]
def resolve(url: str) -> Provider:
    for p in PROVIDERS:
        if p.matches(url): return p
    raise UnsupportedURLError(url)
```

- The **engine** and **service** are platform-agnostic; only providers know platform quirks
  (e.g. Instagram/Facebook often need cookies; YouTube has the richest format ladder).
- Adding TikTok/Twitter/Vimeo later = append one `Provider` to `PROVIDERS`.

---

## 6. The engine — how downloading actually works

We use yt-dlp **two ways**, deliberately:

**(a) Metadata — via the yt-dlp Python module (in-process).**
```python
with YoutubeDL({"quiet": True, "skip_download": True,
                "extract_flat": "in_playlist"}) as ydl:
    info = ydl.extract_info(url, download=False)
```
Fast, no subprocess, returns the full format list. For playlists we use
`extract_flat` so we get the entry list cheaply without probing every video.

**(b) Download — streamed to the client.** Two paths depending on the chosen format:

- **Progressive format (single file, `needs_mux=false`):** spawn `yt-dlp -o -` writing to
  **stdout**, and pipe stdout straight into FastAPI's `StreamingResponse`. Zero disk, low
  memory, starts instantly.
  ```
  browser ⇐ StreamingResponse ⇐ stdout ⇐ [yt-dlp subprocess] ⇐ platform
  ```
- **Muxed format (video+audio, `needs_mux=true`) or audio transcode (MP3):** true streaming
  to stdout is unreliable for seekable MP4 (moov atom / faststart). So we download to an
  **ephemeral temp file** in a per-request tmp dir, let yt-dlp+ffmpeg mux/convert, then
  `StreamingResponse` the finished file and delete the dir via a `BackgroundTask`.
  ```
  [yt-dlp+ffmpeg → /tmp/<uuid>/out.mp4] → StreamingResponse(file) → cleanup on finish
  ```
  Render's ephemeral filesystem is fine for this (files live only for the request).

**Design rule:** default the UI's "1-click best" to a **progressive** format when one exists
at a good resolution, so the common path is pure-stream and fast; reserve the temp-file path
for high-res muxed and MP3.

**yt-dlp freshness:** platforms change constantly; yt-dlp is pinned in `requirements.txt`
but rebuilt/upgraded on a schedule (a nightly `pip install -U yt-dlp` in CI → redeploy), and
the Docker image bakes a known-good version. `/health` reports the running version.

**Auth-gated content (Instagram/Facebook):** many items need a logged-in session. The
provider supports an optional `cookies.txt` (mounted as a Render secret file / env). v1
handles public content; the cookie path is designed-in for later without refactor.

---

## 7. Request sequences

**Single video download (happy path):**
```
User        Island        Astro /api        FastAPI          Engine        Platform
 │ paste URL   │              │                 │               │             │
 │────────────►│ validate+detect (client)       │               │             │
 │             │ POST /api/metadata ───────────►│ POST /metadata │             │
 │             │              │────────────────►│ resolve provider             │
 │             │              │                 │ extract_info ─►│ ──────────► │
 │             │              │                 │◄─ formats ─────│ ◄────────── │
 │             │◄── VideoMeta (cached 10m) ◄────│◄──────────────│             │
 │ pick 1080p  │              │                 │               │             │
 │────────────►│ GET /api/download?… ──────────►│ GET /download  │             │
 │             │              │                 │ spawn yt-dlp ─►│ ──────────► │
 │             │◄════════════ file stream ══════◄═══ stdout ════│ ◄══════════ │
 │◄── save ────│              │                 │               │             │
```

**Playlist:**
```
metadata(playlist URL) ──► extract_flat ──► {count, entries[]}
UI renders selectable list ──► user picks N + quality
v1: client triggers N sequential /download calls (simple, robust)
v2: POST /jobs ──► queue ──► server zips ──► GET /jobs/{id}/archive (stream .zip)
```

---

## 8. Error taxonomy (honest errors = our competitive edge)

Every failure maps to a typed code the UI renders as a clear message:

| Code | HTTP | Meaning | UI message |
|---|---|---|---|
| `UNSUPPORTED_URL` | 400 | No provider matches | "We don't support this link yet." |
| `INVALID_URL` | 400 | Malformed / not a URL | "That doesn't look like a valid link." |
| `NOT_FOUND` | 404 | Video removed/private | "This video is private or was removed." |
| `GEO_BLOCKED` | 451 | Region locked | "This content is blocked in the server's region." |
| `LOGIN_REQUIRED` | 403 | Needs auth/cookies | "This content requires login and isn't public." |
| `AGE_RESTRICTED` | 403 | Age gate | "Age-restricted content can't be fetched." |
| `RATE_LIMITED` | 429 | Our throttle or platform throttle | "Too many requests — try again shortly." |
| `EXTRACTOR_ERROR` | 502 | yt-dlp failed (platform changed) | "The source changed — we're on it." |
| `TIMEOUT` | 504 | Upstream too slow | "The source took too long to respond." |

A middleware maps yt-dlp exceptions → these codes so the UI logic stays simple.

---

## 9. Security, safety & abuse control

- **SSRF protection:** only allow URLs whose host matches a supported provider's allowlist;
  reject internal IPs / non-http(s) schemes before yt-dlp ever runs.
- **Input validation:** strict Pydantic models; length caps on URL; reject shell metacharacters
  (we never build shell strings — subprocess uses arg lists, no `shell=True`).
- **Rate limiting:** per-IP token bucket (SlowAPI / in-memory now, Redis later) at both the
  BFF and backend. Separate, tighter limit on `/download`.
- **Resource caps:** global concurrency semaphore on active downloads (protect Render CPU/RAM);
  per-request time + size ceilings; kill runaway subprocesses.
- **CORS:** backend only accepts the BFF origin; browser can't call it cross-site.
- **No persistence:** URLs and files are ephemeral; no user content stored; minimal logs.
- **Secrets:** backend base URL, optional cookies, rate-limit config via env / Render secrets.

---

## 10. Scaling & performance

- **Stateless backend** → scale horizontally by running more Render instances behind its load
  balancer. No sticky sessions (streams are single-request).
- **Metadata caching:** cache `/metadata` by URL (BFF edge cache + backend in-mem/Redis, TTL
  ~10 min). Most repeat traffic is metadata, not bytes.
- **Concurrency control:** an async semaphore bounds simultaneous yt-dlp/ffmpeg processes per
  instance; excess requests queue briefly or get `429` with retry hint.
- **Render specifics:** free tier **sleeps after ~15 min idle** (cold start ~30–60s). Mitigate
  with a cron ping (or accept it for MVP; upgrade to a paid always-on instance for launch).
  ffmpeg + yt-dlp are baked into the Docker image so cold start doesn't reinstall.
- **CWV on the frontend:** SSG HTML + one small island → downloads UI is instant; backend
  latency only appears after the user acts.

---

## 11. Deployment topology

```
Cloudflare DNS (onlinevideodownloader.com)
 ├── @ / www        → Cloudflare Pages  (Astro build: apps/web)   [FREE]
 └── api.           → Render Web Service (Docker: apps/api)       [free→paid]

apps/api/Dockerfile:  python:3.12-slim + ffmpeg + pip install -r requirements.txt
Render:  Web Service, Docker env, health check = /health, PORT from env,
         autodeploy on push to main, secret files for optional cookies.
apps/web: Cloudflare Pages, build = `astro build`, output = dist,
          env PUBLIC_* + private BACKEND_URL (used only in server /api routes).
```

Environment variables (initial):
```
# backend (Render)
ALLOWED_ORIGINS=https://onlinevideodownloader.com
MAX_CONCURRENT_DOWNLOADS=4
RATE_LIMIT_PER_MIN=30
YTDLP_COOKIES_FILE=   # optional, for IG/FB later
# frontend (Cloudflare Pages)
BACKEND_URL=https://api.onlinevideodownloader.com   # server-side only
PUBLIC_SITE_URL=https://onlinevideodownloader.com
```

---

## 12. Observability

- Structured JSON logs (request id, provider, format, duration, outcome code) — **no full
  URLs / no PII** beyond what's needed to debug; short retention.
- `/health` for Render + an optional `/metrics` (counts by provider + error code) later.
- Frontend: privacy-friendly analytics (Plausible) — page + conversion (download success)
  events only.

---

## 13. What v1 (backend) will actually ship

1. FastAPI app: `/health`, `/metadata`, `/download` (progressive-stream + temp-file-mux).
2. Provider layer with a working **YouTube** provider (single video + playlist metadata).
3. Engine wrapper (yt-dlp module for metadata, subprocess for streamed download, ffmpeg mux).
4. Error taxonomy middleware, Pydantic models, rate limit, concurrency semaphore, CORS.
5. `Dockerfile` (python + ffmpeg + yt-dlp) + `render.yaml` + `.env.example`.
6. A `/docs` OpenAPI (FastAPI auto) + a quick `curl`/httpie test script to verify locally.

Instagram + Facebook providers and playlist-zip jobs follow in the next slice, but the
interfaces above already accommodate them with no redesign.
```