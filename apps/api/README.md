# OnlineVideoDownloader — Backend API

FastAPI service that wraps **yt-dlp + ffmpeg** to download videos/audio from YouTube,
Instagram, and Facebook. Stateless, stream-through (nothing is stored on disk beyond the
lifetime of a single request). See `../SYSTEM_DESIGN.md` for the full architecture.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET  | `/health` | Liveness + yt-dlp/ffmpeg status (Render health check) |
| POST | `/api/v1/metadata` | `{ "url": "..." }` → video **or** playlist preview + formats |
| GET  | `/api/v1/download` | `?url=&formatId=&mode=video\|audio&container=mp4` → file stream |
| GET  | `/docs` | Auto-generated OpenAPI UI |

---

## Run locally (Windows)

### 1. Prerequisites
- **Python 3.11+** (`python --version`)
- **ffmpeg** on your PATH — required for merging HD video+audio and MP3 extraction.
  Install via winget: `winget install Gyan.FFmpeg` (then restart the terminal).
  *(Metadata works without ffmpeg; downloads that merge/convert do not.)*

### 2. Create a venv + install
```powershell
cd OnlineVideoDownloader\apps\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Configure (optional)
```powershell
Copy-Item .env.example .env   # tweak values if you like; defaults work for local dev
```

### 4. Run
```powershell
uvicorn app.main:app --reload --port 8000
```
Open http://127.0.0.1:8000/docs

### 5. Smoke test
```powershell
# in a second terminal (server running):
python scripts\smoke.py
# or test a specific link / playlist:
python scripts\smoke.py "https://www.youtube.com/playlist?list=..."
```
To actually save a file, open the printed **download URL** in your browser.

Quick manual checks:
```powershell
# health
curl http://127.0.0.1:8000/health
# metadata
curl -X POST http://127.0.0.1:8000/api/v1/metadata -H "Content-Type: application/json" -d "{\"url\":\"https://youtu.be/dQw4w9WgXcQ\"}"
```

---

## Deploy to Render

The backend is a Docker web service. Two ways:

### Option A — Dashboard (simplest)
1. Push this repo to GitHub.
2. Render Dashboard → **New → Web Service** → connect the repo.
3. Settings:
   - **Runtime:** Docker
   - **Root Directory:** `OnlineVideoDownloader/apps/api`
   - **Dockerfile Path:** `./Dockerfile`
   - **Health Check Path:** `/health`
   - **Instance Type:** Free (to start)
4. **Environment** → add:
   - `ALLOWED_ORIGINS = https://onlinevideodownloader.com,https://www.onlinevideodownloader.com`
   - `MAX_CONCURRENT_DOWNLOADS = 4`
   - `RATE_LIMIT_PER_MIN = 30`
5. **Create Web Service**. Render builds the image (ffmpeg + yt-dlp baked in) and deploys.
   You get a URL like `https://onlinevideodownloader-api.onrender.com`. Verify `/health`.

### Option B — Blueprint (`render.yaml`)
Move `render.yaml` to the **repo root** (Render auto-detects blueprints there), then
Dashboard → **New → Blueprint** → select the repo. The `rootDir` is already set to
`OnlineVideoDownloader/apps/api`.

### Custom domain
Render service → **Settings → Custom Domains** → add `api.onlinevideodownloader.com`.
In Cloudflare DNS, add the CNAME Render gives you. Then update `ALLOWED_ORIGINS` and the
frontend's `BACKEND_URL` to match.

### ⚠️ Free tier caveat
Render's free instance **sleeps after ~15 min idle** (cold start ~30–60s). Fine for testing;
for launch, upgrade to a paid always-on instance, or add an external uptime pinger.

### Keeping yt-dlp fresh
Platforms change often. Redeploy periodically (rebuild pulls the latest `yt-dlp`), or pin a
known-good version in `requirements.txt`. `/health` reports the running version.

---

## Project layout
```
app/
  main.py           # FastAPI app factory (CORS, rate limit, semaphore, routers)
  config.py         # env-driven settings
  models.py         # Pydantic DTOs (camelCase JSON)
  errors.py         # typed error taxonomy + yt-dlp error mapping
  routers/          # health, metadata, download
  services/media.py # orchestration (validate → provider → engine → DTO)
  providers/        # base + youtube + instagram + facebook + registry  ← add platforms here
  engine/           # yt-dlp wrapper, format ladder builder, download/stream
scripts/smoke.py    # dependency-free smoke test
Dockerfile          # python:3.12-slim + ffmpeg + deps
render.yaml         # Render Blueprint
```

## Adding a new platform (e.g. TikTok)
1. Create `app/providers/tiktok.py` subclassing `BaseProvider` (set `name`, `hostnames`, `caps`).
2. Append it to `PROVIDERS` in `app/providers/registry.py`.
That's it — metadata, formats, download, and error handling all work through the shared engine.
