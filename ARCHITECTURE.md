# Fortune — System Architecture

This document describes the architecture, request flows, frontend SPA engine, database layer, and performance design of **Fortune**.

---

## 1. High-Level Architecture

Fortune uses a **Hybrid Server-Rendered SPA** architecture:
- **Initial page load** returns the full HTML shell (`templates/base.html`) with the active page inside `#app-content`.
- **Subsequent navigations** intercept link clicks in `static/js/router.js`, send `X-Partial: true`, and receive only the inner HTML fragment (`templates/partial_base.html` + `#spa-meta`).
- **Interactive mutations** (likes, bookmarks, reposts, comments, follows, post creation, profile edits) use `fetch()` via `window.apiFetch()` against JSON endpoints with **0ms optimistic UI updates**.
- **Real-time events** (DMs, typing indicators, read receipts, live notifications) flow over **Flask-SocketIO**.

```text
Browser (Vanilla JS SPA)
  ├── FortuneRouter (SWR Cache + Prefetch + History API)
  ├── Optimistic UI (apiFetch + showToast + showConfirm)
  └── Socket.IO Client (realtime.js / chat.js)
         │
         ▼  HTTP (X-Partial / JSON / Gzip) + WebSocket
Flask Application (app/__init__.py)
  ├── Domain Blueprints (app/routes/*.py)
  ├── Media Service (app/services/media.py -> Cloudinary / static/uploads)
  └── DB Wrapper (app/db.py -> PostgreSQL / SQLite fallback)
```

---

## 2. Backend Layer (`app/`)

| Module | Responsibility |
| :--- | :--- |
| `app/__init__.py` | `create_app()` factory, `FileSystemCache` sessions, `SocketIO` init, Jinja filters (`linkify_caption`, `media_list`), context processor (`inject_user_profile`), gzip compression & static caching (`optimize_response`), and 404/500 handlers. |
| `app/config.py` | Loads `.env` via `python-dotenv` with safe development defaults. |
| `app/db.py` | Connection manager (`get_connection`) supporting PostgreSQL (`psycopg2`) with automatic SQLite (`fortune.db`) fallback, `%s` → `?` translation, `RETURNING id` emulation, and schema initialization (`init_db`). |
| `app/utils.py` | `POST_SELECT_COLS` shared SQL projection, `get_current_user()` (cached per-request on `flask.g`), `auth_redirect()`, `render_spa()`, and hashtag/mention extractors. |
| `app/services/media.py` | Uploads images to Cloudinary when configured; automatically falls back to local `static/uploads/` if keys are absent or upload fails. |
| `app/services/safety.py` | 3-layer zero-tolerance content safety gatekeeper (`is_content_safe`, `validate_ai_item`). |
| `app/services/sources.py` | Keyless free source fetchers for YouTube (standard/Shorts/Long Atom feeds & `@handle` resolution), Hacker News, Dev.to, Reddit, and RSS/Atom. |
| `app/services/curator_engine.py` | 1-call batched AI curator engine (`run_drop_for_user`) with automatic 0-AI deterministic fallback. |

### Domain Blueprints (`app/routes/`)
- `auth.py`: Welcome, signup, login, logout, session check.
- `feed.py`: `/feed`, `/feed/more` (cursor/offset pagination), `/api/discovery`, `/api/search`.
- `posts.py`: `/create-post` (text, single image, or up to 5-image carousel), `/post/<id>`, `/post/<id>/<owner_id>`, `/delete-post/<id>`, `/like/<id>`, `/repost/<id>`, `/bookmark/<id>`.
- `comments.py`: `/comments/<post_id>`, `/add-comment/<post_id>`, `/like-comment/<id>`, `/delete-comment/<id>`.
- `profile.py`: `/profile` (Posts & Saved tabs), `/user/<username>`, `/edit-profile`, `/follow/<user_id>`, `/connections/<user_id>/<tab>`.
- `network.py`: `/network` builder directory.
- `chat.py`: `/chat/<user_id>`, `/chat/<user_id>/read`, and Socket.IO handlers (`send_message`, `typing`, `mark_read`).
- `notifications.py`: `/notifications`, `/notifications-data`, `/notifications/unread-count`, `/notifications/mark-read`.
- `growth.py`: `/growth`, `/api/growth-metrics`.
- `curators.py`: `/curators`, `/api/curators` CRUD, `/api/curators/<id>/sources`, `/api/curators/import-starter`, `/api/sources/block`, `/api/drops/refresh`, `/api/cron/daily-drop`.

---

## 3. Frontend SPA Layer (`static/js/` & `templates/`)

### `FortuneRouter` (`static/js/router.js`)
1. **SWR Cache (`swrCache`)**: Stores up to 40 HTML fragments keyed by `pathname + search`. Cached routes render in **0ms**, then revalidate silently in the background.
2. **Prefetching**: Prefetches primary tabs on idle (`requestIdleCallback`) and any internal `<a>` link on `pointerenter` / `touchstart`.
3. **AbortController**: Cancels in-flight partial fetches if the user navigates again, preventing stale race conditions.
4. **Delayed Skeletons**: Uncached routes only show `SKELETON_HTML` if the network takes longer than `350ms`, avoiding loader flashes on fast responses.
5. **Lifecycle Hooks**: Pages register `{ init, cleanup }` via `FortuneRouter.registerPage(name, ...)` so event listeners never leak across route swaps.
6. **Centralized Modal History**: Modals register via `FortuneRouter.registerModal(id, closeFn)` so the browser Back button and `Escape` key close the top modal cleanly.

### Shared Utilities (`static/js/api.js`)
- `apiFetch(url, options)`: Standardized `fetch` wrapper handling JSON parsing, `401` session redirects, and error extraction.
- `escapeHtml(value)`: Sanitizes user-generated strings before DOM insertion.
- `showToast(message, type, groupKey)`: Renders `.fortune-toast` notifications, deduplicates rapid toggles via `groupKey`, and caps visible toasts at 2.
- `showConfirm(options)`: Promise-based custom confirmation modal (`#confirmModal`) replacing native `window.confirm()`.

---

## 4. Performance & Bandwidth Optimizations

- **Gzip Compression**: `app/__init__.py` compresses HTML, CSS, JS, and JSON responses > 512 bytes when `Accept-Encoding: gzip` is present.
- **Deferred & Lazy Scripts**: All app scripts in `templates/base.html` use `defer`. `Chart.js` is not loaded in the base shell; `static/js/growth.js` lazy-loads it only when visiting `/growth`.
- **Client-Side Image Compression**: `create_post.js` and `edit_profile_modal.js` resize and JPEG-compress images via `<canvas>` before upload.
- **Static Asset Caching**: `/static/` responses include `Cache-Control: public, max-age=86400`.
- **Sharp HD Rendering**: Modals and navbars avoid `backdrop-filter` and `will-change: transform` so text remains crisp without GPU compositing blur or frame drops on mobile devices.

---

## 5. Fortune V2: Curated Signal & Chill Drops

Fortune V2 introduces finite, high-signal curated feeds alongside the classic Social feed:

1. **Keyless Source Fetchers (`app/services/sources.py`)**:
   - **YouTube**: Resolves `UC...` IDs, `/channel/UC...` URLs, and `@handle` pages without an API key; builds Atom feeds for standard (`channel_id=UC...`), Shorts (`playlist_id=UUSH...`), and Long-form (`playlist_id=UULF...`) with automatic channel fallback, rendering privacy-enhanced `youtube-nocookie.com/embed/{video_id}` click-to-play facades.
   - **Hacker News, Dev.to, Reddit & RSS/Atom**: Fetches normalized items concurrently via `ThreadPoolExecutor` with SHA-256 `source_hash` deduplication.
2. **3-Layer Zero-Tolerance Safety Gatekeeper (`app/services/safety.py`)**:
   - **Layer 1 (Metadata)**: Rejects `over_18`, `nsfw`, and `spoiler` flags.
   - **Layer 2 (Domains, Subreddits & User Blocks)**: Blocks known NSFW/gore/gambling domains, NSFW subreddits, and user-defined `blocked_sources` patterns.
   - **Layer 3 (Keyword & Obfuscation)**: Word-boundary English/Hinglish regexes plus NFKC normalization, zero-width stripping, and leetspeak/obfuscation detection, while avoiding false positives on technical terms (e.g. `assembly`, `class`, `kill process`).
   - **Default-Deny AI Validation (`validate_ai_item`)**: Rejects any AI output where `safety_pass` is not `True` or where rewritten text trips `is_content_safe()`.
3. **1-Call Batched Curator Engine (`app/services/curator_engine.py`)**:
   - Scores and caps candidates (`MAX_CANDIDATES = 12`), then sends **at most 1 batched LLM request** (Gemini or Groq) to filter clickbait, rewrite captions to the curator's vibe, and extract `key_takeaway` + hashtags.
   - Falls back gracefully to deterministic 0-AI formatting when no API keys are configured or when an LLM returns malformed JSON.
4. **Finite Drops & Feed Isolation (`app/routes/feed.py`, `app/routes/profile.py`)**:
   - `Signal` (`/feed?tab=signal`) and `Chill` (`/feed?tab=chill`) are strictly finite (`FINITE_DROP_SIZE = 15`) and end with a Finish Card (`drop-finish-card`).
   - `Social` (`/feed?tab=social`) and the `/profile` Posts tab remain isolated (`feed_mode = 'social'`), while bookmarked Signal/Chill drops appear in `/profile?tab=saved`.
