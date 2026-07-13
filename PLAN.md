# OnlineVideoDownloader.com — Architecture & Build Plan

> Status: **Plan / for approval** · Last updated: 2026-07-13
> Domain: OnlineVideoDownloader.com · Stack: Astro + Tailwind v4 + yt-dlp backend

---

## 0. The one constraint that shapes everything

The whole video-downloader category is powered by **yt-dlp**, a Python program that
spawns a real OS process, uses lots of CPU/RAM, streams large files, and needs
`ffmpeg` to merge audio+video. **This cannot run on Cloudflare Pages/Workers, Vercel
functions, or any edge/serverless runtime** (no persistent binary, execution-time
limits, no ffmpeg, blocked outbound patterns).

**Therefore the product is two deployable pieces, not one:**

```
┌─────────────────────────────┐        ┌──────────────────────────────────┐
│  FRONTEND (Astro)           │        │  BACKEND (download microservice) │
│  Static + SSR marketing +   │  HTTPS │  Node (Fastify) or Python        │
│  app UI. Superb SEO.        │ ─────► │  (FastAPI) wrapping yt-dlp+ffmpeg │
│                             │  JSON  │                                  │
│  Deploy: Cloudflare Pages   │ ◄───── │  Deploy: Render / Railway / Fly  │
│  (free)                     │ stream │  / Koyeb / a small VPS (free tier)│
└─────────────────────────────┘        └──────────────────────────────────┘
```

- The **frontend** is what gives us "BEST SEO" — Astro ships zero-JS HTML, perfect
  Core Web Vitals, and easy per-page metadata. It deploys free to Cloudflare Pages.
- The **backend** is the only part that touches yt-dlp. Cloudflare can't host it, so we
  put it on a free tier that allows long-running processes + binaries. It's a small,
  stateless service we can scale horizontally later.

This separation is also what makes the project **scalable**: the frontend and the
download engine evolve independently, and we can add more backend workers under a load
balancer without touching the site.

---

## 1. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Site framework | **Astro 5** (islands, SSR adapter) | Best-in-class SEO, ships no JS by default, content-collections for the blog/SEO pages |
| Styling | **Tailwind CSS v4** (`@tailwindcss/vite`) + CSS variables from DESIGN.md | v4 is config-in-CSS; we map the Vercel design tokens to `@theme` |
| Interactive bits | A tiny **Preact/Vanilla island** for the downloader widget only | Keep JS surface minimal for CWV |
| Fonts | Geist + Geist Mono (self-hosted woff2) | DESIGN.md specifies them; self-host for speed + no layout shift |
| Backend | **Fastify (Node)** wrapping the `yt-dlp` binary + `ffmpeg` | Single-language with the frontend tooling; streams cleanly. (Python/FastAPI is an equally valid alt — a `.venv` already exists, so if you prefer Python, we pivot the backend only.) |
| Engine | **yt-dlp** + **ffmpeg** | Industry standard; supports YouTube, Instagram, Facebook, playlists, 1000+ sites |
| Queue (phase 2) | In-memory now → **Redis + BullMQ** later | Playlists / bulk jobs become async jobs |
| Cache (phase 2) | Redis / Cloudflare KV | Cache metadata lookups (title, thumbnail, formats) |
| Deploy FE | Cloudflare Pages | Free, fast, global CDN |
| Deploy BE | Render / Railway / Fly.io / Koyeb free tier, or cheap VPS | Only option that runs the binary |

---

## 2. Repository structure (monorepo, scalable)

```
OnlineVideoDownloader/
├── apps/
│   ├── web/                      # Astro frontend (current project moves here)
│   │   ├── src/
│   │   │   ├── components/       # UI primitives from DESIGN.md (Button, Card, Input…)
│   │   │   │   ├── ui/           # design-system atoms
│   │   │   │   └── downloader/   # the download widget island
│   │   │   ├── layouts/
│   │   │   ├── pages/
│   │   │   │   ├── index.astro
│   │   │   │   ├── youtube-downloader.astro
│   │   │   │   ├── youtube-playlist-downloader.astro
│   │   │   │   ├── youtube-to-mp3.astro
│   │   │   │   ├── instagram-downloader.astro
│   │   │   │   ├── facebook-downloader.astro
│   │   │   │   ├── how-to/[slug].astro      # SEO how-to guides (content collection)
│   │   │   │   ├── legal/{terms,privacy,dmca}.astro
│   │   │   │   └── api/            # thin SSR proxy routes → backend (hides backend URL)
│   │   │   ├── content/           # MDX SEO articles + FAQ data
│   │   │   ├── lib/               # api client, url-detect, format helpers
│   │   │   └── styles/theme.css   # DESIGN.md tokens → Tailwind @theme
│   │   └── astro.config.mjs
│   └── api/                       # Backend download microservice
│       ├── src/
│       │   ├── server.ts
│       │   ├── routes/            # /metadata /download /playlist /health
│       │   ├── providers/         # ← the extensibility core (see §4)
│       │   │   ├── provider.ts    # Provider interface
│       │   │   ├── youtube.ts
│       │   │   ├── instagram.ts
│       │   │   ├── facebook.ts
│       │   │   └── registry.ts    # url → provider resolution
│       │   ├── engine/            # yt-dlp wrapper, ffmpeg, streaming
│       │   └── lib/               # validation, rate-limit, logging
│       └── Dockerfile             # yt-dlp + ffmpeg baked in
├── packages/
│   └── shared/                    # shared TS types (Format, VideoMeta, Provider DTOs)
├── DESIGN.md
├── PLAN.md  (this file)
└── package.json (workspaces)
```

Why a monorepo: shared types between FE/BE, one place to reason about the product, and
each app deploys to its own target. Adding a mobile app or a browser extension later =
another folder under `apps/`.

---

## 3. Core data flow

**Single video (paste link):**
1. User pastes URL → island debounces → calls FE proxy `/api/metadata?url=…`.
2. FE proxy forwards to backend `/metadata`. Backend picks a **Provider** by URL, runs
   `yt-dlp -J` (JSON dump, no download) → returns `{title, thumbnail, duration, uploader,
   formats[]}`.
3. UI renders a **format picker** (video qualities 4K→360p, MP3/audio, "best" default).
4. User clicks a format → `/api/download?url=…&format=…`. Backend runs yt-dlp, merges with
   ffmpeg if needed, and **streams the file straight to the browser** (no disk storage →
   cheap, private, no cleanup). `Content-Disposition` sets the real filename.

**Playlist (YouTube):**
1. `/metadata` on a playlist URL returns a **list of entries** (flat, fast: `--flat-playlist`).
2. UI shows a selectable list (checkboxes, select-all, quality per-batch).
3. Download options: (a) one-by-one client-triggered, or (b) **server-zips** selected items
   and streams a `.zip` (phase 2, behind the job queue for large playlists).

**Key principle:** stream-through, don't store. It keeps the backend stateless, private,
horizontally scalable, and legally cleaner (we never retain user content).

---

## 4. Extensibility core — the Provider pattern

This is how "add more features easily later" is guaranteed. Every platform implements one
interface; the registry maps a URL to the right one. Adding TikTok/Twitter/Vimeo later =
one new file, zero changes elsewhere.

```ts
// packages/shared/provider.ts
export interface Provider {
  name: string;                     // "youtube"
  matches(url: URL): boolean;       // hostname/path test
  capabilities: {
    playlist: boolean;
    audioOnly: boolean;
    maxQuality: '8k'|'4k'|'1080p';
  };
  getMetadata(url: string): Promise<VideoMeta | PlaylistMeta>;
  buildDownload(url: string, opts: DownloadOpts): DownloadPlan; // yt-dlp args
}
```

The yt-dlp engine, streaming, rate-limiting, and error handling are shared; providers only
declare *what* is possible and *how* to shape the yt-dlp invocation. New capabilities
(subtitles, thumbnails, channel downloads, format transcoding) are added as optional
methods behind capability flags so the UI can light up features per platform.

---

## 5. SEO strategy — the "BEST SEO" requirement

SEO is a first-class feature here, not an afterthought. Astro is the right tool because it
outputs static HTML with perfect vitals. Plan:

**A. Programmatic landing pages (the biggest lever).** People don't search
"online video downloader" — they search **intent-specific** phrases. We ship a dedicated,
individually-optimized page per intent, each targeting its own keyword cluster:
- `/youtube-downloader`, `/youtube-playlist-downloader`, `/youtube-to-mp3`,
  `/youtube-shorts-downloader`, `/youtube-thumbnail-downloader`
- `/instagram-downloader`, `/instagram-reels-downloader`, `/instagram-story-downloader`
- `/facebook-downloader`, `/facebook-reels-downloader`
- Each page: unique H1, tailored copy, FAQ, and the same downloader widget pre-scoped to
  that platform.

**B. Technical SEO baseline (built into the Layout):**
- Per-page `<title>`, `meta description`, canonical, Open Graph + Twitter cards.
- **JSON-LD structured data**: `WebApplication`/`SoftwareApplication`, `FAQPage` (rich
  results!), `BreadcrumbList`, `HowTo` on guide pages.
- Auto-generated `sitemap.xml` (`@astrojs/sitemap`) + `robots.txt`.
- Semantic HTML, one H1/page, descriptive alt text, internal linking between platform pages.

**C. Core Web Vitals (Astro's home turf):** zero-JS pages except the widget island,
self-hosted fonts with `font-display: swap`, preloaded critical CSS, responsive images.
Target: 100/100 Lighthouse SEO + green CWV.

**D. Content moat:** a `/how-to/` content collection (MDX) — "How to download a YouTube
playlist", "Download Instagram reels on iPhone", etc. Long-tail traffic + internal links +
`HowTo` schema. This is what beats thin competitor pages.

**E. i18n-ready** (phase 2): Astro i18n routing to add `/es/`, `/hi/`, `/pt/` — huge in
this niche. Structure supports it from day one.

---

## 6. UI / UX plan (Vercel design language, per DESIGN.md)

We inherit the full Vercel token system already in DESIGN.md: ink `#171717` on near-white
canvas, the 4-pair mesh gradient as the *only* decoration, Geist + Geist Mono, pill CTAs,
stacked subtle shadows, generous whitespace.

**Homepage (the hero does the work):**
- Sticky 64px nav: logo left, platform links center, "How it works" + a subtle CTA right.
- Hero band: mono eyebrow ("FREE · NO ADS · NO SIGN-UP"), display-xl sentence-case headline
  ending in a period, one lead paragraph, and **the download input front-and-center** —
  a `form-input-lg` with a pill primary button. Mesh gradient behind, upper half.
- Auto-detect platform from the pasted URL and morph the UI (YouTube/IG/FB icon lights up).
- Below: a 3-up feature row (Fast · Private · No ads), a "supported platforms" strip, a
  "how it works in 3 steps" band, an FAQ (doubles as `FAQPage` schema), footer.

**The downloader widget (the core UX we must nail better than everyone):**
1. Paste → instant client-side URL validation + platform detection (no round-trip yet).
2. Fetch metadata → show a **preview card**: thumbnail, title, channel, duration.
3. Format picker: clean segmented control — **Video / Audio(MP3)**, then a quality dropdown
   with human labels ("1080p MP4 · 45MB"). "Best available" is the default, one click.
4. Download → inline progress (mono %, thin gradient bar), then the file streams down.
5. Error states are honest and specific (private video, region-locked, login-required) —
   this is where competitors are garbage and we win trust.

**States to design deliberately:** empty, loading/skeleton, success, and every error class.
All using DESIGN.md tokens (Level 2–3 stacked shadows, hairline borders, `body`/`mute`
text hierarchy). Full dark-mode support via the polarity-flip band system.

---

## 7. How we beat the competition (differentiation ideas)

The category is a race to the bottom on ads/malware. We win on **trust + craft**:

1. **Zero ads, zero pop-ups, no fake "download" buttons.** State it in the hero. This alone
   is a differentiator (only cobalt.tools really does it).
2. **No sign-up, no install, no watermark.**
3. **Genuinely fast** — cached metadata, instant URL detection, streamed downloads.
4. **Real format transparency** — show exact resolution, codec, file size before download.
   Competitors hide this or lie about quality.
5. **Best-in-class playlist UX** — select/deselect, per-item quality, download-all-as-zip.
6. **Honest error messages** instead of silent failures.
7. **Privacy by design** — nothing stored server-side; say so and mean it.
8. **Accessibility (WCAG AA)** — keyboard-first, screen-reader labels. Nobody in this niche
   does this; it also helps SEO.
9. **Extras that create backlinks:** thumbnail downloader, a public API (rate-limited),
   subtitle/caption download, batch mode. Each is a new SEO landing page + a reason to link.
10. **PWA / installable** (phase 2) so it feels like an app without an install friction.

---

## 8. Legal / compliance (must-haves, built into the UI)

Downloading from these platforms can conflict with their ToS and copyright law. To keep the
site legitimate and reduce takedown/host risk:
- Prominent disclaimer: **"Only download content you own or have the right to. Respect
  copyright and each platform's Terms of Service."**
- A checkbox or clear statement of user responsibility before download.
- `/terms`, `/privacy`, and a `/dmca` page with a takedown contact.
- No storage of downloaded content; no logging of URLs beyond ephemeral request handling.
- Rate limiting + abuse protection on the backend.
(Not legal advice — worth a quick lawyer review before scaling / monetizing.)

---

## 9. Build roadmap (phased)

**Phase 0 — Foundation (this repo)**
- Restructure into monorepo (`apps/web`, `apps/api`, `packages/shared`).
- Install Tailwind v4, wire DESIGN.md tokens into `theme.css`, self-host Geist fonts.
- Build the DESIGN.md UI atoms (Button, Card, Input, Badge, Nav, Footer).

**Phase 1 — Working single-video downloader (YouTube first)**
- Backend: Fastify + yt-dlp, `/metadata` + `/download` (stream), YouTube provider, Docker.
- Frontend: hero + downloader island, format picker, all states. Runs locally end-to-end.

**Phase 2 — Platforms + playlists**
- Instagram + Facebook providers. YouTube playlist metadata + selectable UI.
- Zip-download for playlists (introduce Redis + BullMQ job queue).

**Phase 3 — SEO surface**
- All programmatic landing pages, JSON-LD, sitemap, robots, FAQ, how-to content collection.

**Phase 4 — Polish + deploy**
- Dark mode, PWA, analytics (privacy-friendly, e.g. Plausible), rate limiting.
- Deploy FE → Cloudflare Pages, BE → Render/Railway. Wire domain OnlineVideoDownloader.com.

**Phase 5 — Growth (optional)**
- i18n, public API, thumbnail/subtitle tools, browser extension.

---

## 10. Decisions (locked 2026-07-13)

1. **Backend language:** ✅ **Python / FastAPI** (a `.venv` already exists; yt-dlp is Python-native).
2. **Backend host:** ✅ **Render** (Docker web service; free tier to start, sleeps when idle).
3. **Build order:** ✅ **System design doc → backend → frontend.** See `SYSTEM_DESIGN.md`.
   Backend v1 = YouTube single-video + playlist metadata, end-to-end locally, then IG/FB.
```