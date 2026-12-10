# Fortune

Fortune is a fast, lightweight **social platform** built with **Python (Flask)**, **PostgreSQL** (with automatic **SQLite** fallback), **Flask-SocketIO**, and a **Vanilla JS Single Page App (SPA)** frontend.

---

## Features

- **0ms SPA Navigation & SWR Caching**: Instant client-side route transitions via `FortuneRouter` (`static/js/router.js`) using `X-Partial: true` HTML fragments, hover/idle prefetching, and Stale-While-Revalidate (SWR) caching.
- **Optimistic Interactions**: Instant UI updates for likes, bookmarks, reposts, follows, comments, and post deletion with automatic rollback on network failure.
- **Multi-Image & Text Posts**: Upload up to 5 images per post with client-side canvas compression & filters (`Original`, `B&W`, `Warm`, `Cool`, `Vivid`, `Fade`), `Cover` / `Full Image` fit modes, and interactive carousels.
- **Social Graph & Discovery**: `For You` and `Following` feeds, `#hashtag` filtering, `@mention` notifications, live global search, suggested builders, and trending hashtags.
- **Real-Time Messaging & Notifications**: Live 1-to-1 DMs with typing indicators and read receipts (`✓` / `✓✓`), plus instant notification badges powered by Socket.IO.
- **Growth Analytics**: Profile views, likes, and comments time-series charts (Chart.js lazy-loaded on `/growth`).
- **Dark / Light / System Themes**: Persistent theme switcher in Settings.
- **Low-Bandwidth & Mobile Friendly**: Gzip compression, deferred scripts, lazy-loaded images, and cacheable static assets.

---

## Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment (Optional)
Copy `.env.example` to `.env` if you want to configure PostgreSQL, Cloudinary, or a custom `SECRET_KEY`:
```bash
cp .env.example .env
```
By default, Fortune runs **zero-config** locally:
- **Database**: Falls back to local SQLite (`fortune.db`) if `DATABASE_URL` is not set or unreachable.
- **Media Storage**: Falls back to `static/uploads/` if Cloudinary credentials are not set or fail.
- Force offline mode explicitly with `FORCE_SQLITE=1` or `FORCE_LOCAL_UPLOADS=1`.

### 3. Run the Server
```bash
python app.py
```
Open `http://127.0.0.1:5000` in your browser.

### 4. Run Automated Tests
```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

---

## Deploying to Vercel

Fortune is configured for Vercel's native Python (Flask) runtime:
- **Entrypoint**: Root [app.py](app.py) exposes `app = create_app()`.
- **Bundle Exclusions**: [vercel.json](vercel.json) excludes `tests/**`, `*.db`, and `static/uploads/**`. `pytest` lives in `requirements-dev.txt` so production bundles stay lean.
- **Serverless Mode (`VERCEL` env var)**:
  - Uses Flask's signed cookie sessions (`SESSION_COOKIE_SECURE=True`, `HttpOnly`, `SameSite=Lax`) instead of `FileSystemCache`.
  - Switches `window.FORTUNE_REALTIME_MODE` to `"polling"` (`POST /chat/<user_id>/send` + `GET /chat/<user_id>/messages?after_id=<id>`).
  - Tunes PostgreSQL pooling (`minconn=1, maxconn=2`) for Neon serverless and skips redundant DDL checks on cold starts.
- **Required Production Env Vars**: `DATABASE_URL`, `SECRET_KEY`, `CLOUD_NAME`, `API_KEY`, `API_SECRET`.

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System design, request/SPA lifecycle, database schema, real-time events, and performance optimizations.
- [AGENTS.md](AGENTS.md) — Guide for AI coding agents working in this repository (conventions, commands, and pitfalls).
