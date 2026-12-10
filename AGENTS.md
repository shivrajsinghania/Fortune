# AGENTS.md — Fortune Codebase Guide

> **What is `AGENTS.md`?**
> `AGENTS.md` is a standardized onboarding file for AI coding agents (similar to `README.md` for humans). It gives any AI agent immediate context on the project's architecture, conventions, test commands, and common pitfalls so it can make safe, consistent changes.

## Overview
Fortune is a lightweight **Python/Flask** + **PostgreSQL** (with automatic SQLite fallback) + **Vanilla JS Single Page App (SPA)** social platform.

## Project Structure
```text
Fortune/
├── app.py                   # Entry point (exposes `app` & `socketio` for `gunicorn app:app` / `python app.py`)
├── app/
│   ├── __init__.py          # App factory (`create_app`), Flask-Session, SocketIO, Jinja filters, gzip, error handlers
│   ├── config.py            # Environment config via python-dotenv (`.env`) with safe dev defaults
│   ├── db.py                # Unified PostgreSQL + SQLite wrapper (`get_connection`, `init_db`)
│   ├── utils.py             # `POST_SELECT_COLS`, auth/session helpers (`get_current_user`, `auth_redirect`, `render_spa`)
│   ├── services/
│   │   ├── media.py         # Cloudinary upload/destroy with automatic `static/uploads/` fallback
│   │   ├── safety.py        # 3-layer zero-tolerance safety gatekeeper (`is_content_safe`, `validate_ai_item`)
│   │   ├── sources.py       # Keyless fetchers (YouTube Atom/RSS, HN, Dev.to, Reddit, RSS)
│   │   └── curator_engine.py# 1-call batched LLM curator + 0-AI deterministic fallback (`run_drop_for_user`)
│   └── routes/              # Domain Blueprints: auth, feed, posts, comments, profile, network, chat, notifications, growth, curators
├── templates/
│   ├── base.html            # Authenticated SPA shell (sidebar, `#app-content`, bottom nav, global modals, deferred JS)
│   ├── partial_base.html    # Fragment wrapper returned when `X-Partial: true`
│   ├── components/          # Reusable navbar, navigation, post card, modals, notifications overlay
│   └── *.html               # Auth pages (welcome, signup, login) & SPA pages
├── static/
│   ├── css/base.css         # Design tokens (dark/light), layout shell, toasts, confirm/settings modals, skeletons
│   ├── css/*.css            # Scoped component & page stylesheets
│   └── js/
│       ├── api.js           # `apiFetch()`, `escapeHtml()`, `showToast()`, `showConfirm()`
│       ├── router.js        # `FortuneRouter`: 0ms SWR cache, prefetching, `AbortController`, modal/popstate history
│       └── *.js             # Page/modal controllers registering with `FortuneRouter`
├── tests/                   # `pytest` suite using isolated SQLite & local upload temp dirs
├── ARCHITECTURE.md          # Detailed system architecture & data-flow reference
├── README.md                # Human-facing project overview & setup
├── requirements.txt
└── Procfile                 # `web: gunicorn app:app`
```

## Running Locally
1. (Optional) Copy `.env.example` to `.env`.
2. Start the server:
   ```bash
   python app.py
   ```
   - Defaults to `http://127.0.0.1:5000` (or `$PORT`).
   - Set `FORCE_SQLITE=1` or `FORCE_LOCAL_UPLOADS=1` to force offline mode explicitly.

## Running Automated Tests
```bash
python -m pytest -v
```

## Key Conventions & Guardrails
- **SPA Navigation**: Authenticated page routes must render via `render_spa(template, ...)` and templates must extend `"partial_base.html" if is_partial else "base.html"`.
- **Page Lifecycle**: Page-specific JS controllers register `{ init, cleanup }` via `FortuneRouter.registerPage(name, ...)` to prevent duplicate listeners on route swaps.
- **Modal History & Crisp Rendering**: Modals register via `FortuneRouter.registerModal(id, closeFn)` and never bind independent `popstate` listeners. Avoid `backdrop-filter` and `will-change: transform` on overlays/modals so text stays sharp across all GPUs.
- **Toast & Confirm Helpers**: Always use `window.showToast(msg, type, groupKey)` (`.fortune-toast` / `.show`) and `await window.showConfirm(...)` instead of native `confirm()`.
- **Post Tuple & Media Filter**: `POST_SELECT_COLS` returns `posts.media_urls` as a JSON string at index `13`. Always parse it with `post[13]|media_list(post[2])` in Jinja templates—never iterate `post[13]` directly. `is_bookmarked` is index `16`, `is_reposted` is `17`, `repost_count` is `18`. V2 curated fields (`LEFT JOIN curators`) occupy indices `20..29`: `feed_mode` (`20`), `curator_id` (`21`), `source_url` (`22`), `embed_url` (`23`), `key_takeaway` (`24`), `source_label` (`25`), `source_hash` (`26`), `curators.handle` (`27`), `curators.display_name` (`28`), `curators.avatar_emoji` (`29`).
- **Feed Modes (`Signal` / `Chill` / `Social`)**: `/feed?tab=signal` and `/feed?tab=chill` render finite curated drops (up to `FINITE_DROP_SIZE = 15`, no infinite scroll) authored by user curators, while `/feed?tab=social` (and `/profile` Posts tab) isolate `feed_mode = 'social'` user posts. Bookmarking any post surfaces it in `/profile?tab=saved`.
- **Database Queries**: Write queries using `%s` placeholders and `RETURNING id` on inserts; `app/db.py` translates `%s` and `RETURNING id` automatically when running on SQLite. Always use `with get_connection() as conn:` so connections commit/rollback and close cleanly.
- **Vercel Serverless Mode**: When `VERCEL` is set, `app/config.py` and `app/__init__.py` bypass `Flask-Session` in favor of signed cookie sessions, `app/db.py` uses `maxconn=2` and skips redundant DDL, and `window.FORTUNE_REALTIME_MODE` switches to `"polling"`. Keep `pytest` in `requirements-dev.txt` (not `requirements.txt`).
- **Security**: Escape all user-provided strings with `window.escapeHtml()` before inserting into `innerHTML`.
