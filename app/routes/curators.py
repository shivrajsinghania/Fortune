import hmac
import os
import re
import threading
import time
from flask import Blueprint, current_app, jsonify, request
from app.db import get_connection
from app.services.curator_engine import POPULAR_CREATORS, STARTER_CURATORS, run_drop_for_user
from app.services.sources import resolve_youtube_channel_id
from app.utils import auth_redirect, get_current_user, render_spa

curators_bp = Blueprint("curators", __name__)

_HANDLE_RE = re.compile(r"^[a-z0-9_]{1,30}$")
_VALID_MODES = ("signal", "chill")
_VALID_SOURCE_TYPES = (
    "youtube",
    "youtube_shorts",
    "youtube_long",
    "rss",
    "reddit",
    "hackernews",
    "devto",
)
_YOUTUBE_TYPES = ("youtube", "youtube_shorts", "youtube_long")
_REFRESH_COOLDOWN_SECONDS = 15.0

_refresh_lock = threading.Lock()
_last_refresh_by_user: dict[int, float] = {}
_active_refresh_users: set[int] = set()


def _request_data() -> dict:
    payload = request.get_json(silent=True)
    if isinstance(payload, dict):
        return payload
    return request.form.to_dict()


def _is_truthy(val) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val == 1
    return str(val or "").strip().lower() in ("1", "true", "yes", "on")


def _normalize_handle(raw: str | None) -> str:
    return (raw or "").strip().lstrip("@").lower()


def _load_curators_with_sources(cursor, user_id: int) -> list[dict]:
    cursor.execute(
        """
        SELECT id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active, created_at
        FROM curators
        WHERE user_id = %s
        ORDER BY id ASC
        """,
        (user_id,),
    )
    curator_rows = cursor.fetchall()

    cursor.execute(
        """
        SELECT cs.id, cs.curator_id, cs.source_type, cs.source_url, cs.resolved_url, cs.label
        FROM curator_sources cs
        JOIN curators c ON cs.curator_id = c.id
        WHERE c.user_id = %s
        ORDER BY cs.id ASC
        """,
        (user_id,),
    )
    source_rows = cursor.fetchall()

    sources_by_curator: dict[int, list[dict]] = {}
    for row in source_rows:
        sources_by_curator.setdefault(row[1], []).append(
            {
                "id": row[0],
                "curator_id": row[1],
                "source_type": row[2],
                "source_url": row[3],
                "resolved_url": row[4],
                "label": row[5],
            }
        )

    curators = []
    for row in curator_rows:
        cid = row[0]
        curators.append(
            {
                "id": cid,
                "handle": row[1],
                "display_name": row[2],
                "avatar_emoji": row[3],
                "vibe_prompt": row[4],
                "mode": row[5],
                "is_active": bool(row[6]),
                "created_at": str(row[7]) if row[7] is not None else None,
                "sources": sources_by_curator.get(cid, []),
            }
        )
    return curators


@curators_bp.route("/curators")
def curators_page():
    user_id, username = get_current_user()
    if not user_id:
        return auth_redirect()

    with get_connection() as conn:
        cursor = conn.cursor()
        curators = _load_curators_with_sources(cursor, user_id)

        cursor.execute(
            """
            SELECT id, pattern, created_at
            FROM blocked_sources
            WHERE user_id = %s
            ORDER BY id DESC
            """,
            (user_id,),
        )
        blocked_sources = [
            {
                "id": r[0],
                "pattern": r[1],
                "created_at": str(r[2]) if r[2] is not None else None,
            }
            for r in cursor.fetchall()
        ]

        cursor.execute(
            """
            SELECT id, items_fetched, items_blocked_safety, items_published, ai_calls_used, status, created_at
            FROM drop_runs
            WHERE user_id = %s
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id,),
        )
        drop_row = cursor.fetchone()
        latest_drop = (
            {
                "id": drop_row[0],
                "items_fetched": drop_row[1],
                "items_blocked_safety": drop_row[2],
                "items_published": drop_row[3],
                "ai_calls_used": drop_row[4],
                "status": drop_row[5],
                "created_at": str(drop_row[6]) if drop_row[6] is not None else None,
            }
            if drop_row
            else None
        )

    return render_spa(
        "curators.html",
        curators=curators,
        blocked_sources=blocked_sources,
        latest_drop=latest_drop,
        starter_curators=STARTER_CURATORS,
        popular_creators=POPULAR_CREATORS,
        user_id=user_id,
        username=username,
        current_page="curators",
        page_title="Curators | Fortune",
    )


@curators_bp.route("/api/curators", methods=["GET"])
def list_curators():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        curators = _load_curators_with_sources(cursor, user_id)

    return jsonify({"success": True, "curators": curators})


@curators_bp.route("/api/curators", methods=["POST"])
def create_curator():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    data = _request_data()
    handle = _normalize_handle(data.get("handle"))
    display_name = (data.get("display_name") or "").strip()
    mode = (data.get("mode") or "signal").strip().lower()
    avatar_emoji = (data.get("avatar_emoji") or "").strip() or ("📡" if mode == "signal" else "🌊")
    vibe_prompt = (data.get("vibe_prompt") or "").strip()

    if not _HANDLE_RE.match(handle):
        return jsonify({"success": False, "error": "Handle must be 1-30 lowercase letters, digits, or underscores."}), 400
    if not display_name or len(display_name) > 60:
        return jsonify({"success": False, "error": "Display name is required (max 60 characters)."}), 400
    if mode not in _VALID_MODES:
        return jsonify({"success": False, "error": "Mode must be 'signal' or 'chill'."}), 400

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM curators WHERE user_id = %s AND handle = %s",
            (user_id, handle),
        )
        if cursor.fetchone():
            return jsonify({"success": False, "error": f"Curator @{handle} already exists."}), 409

        cursor.execute(
            """
            INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active)
            VALUES(%s, %s, %s, %s, %s, %s, 1)
            RETURNING id
            """,
            (user_id, handle, display_name, avatar_emoji, vibe_prompt, mode),
        )
        curator_id = cursor.fetchone()[0]

    return (
        jsonify(
            {
                "success": True,
                "curator": {
                    "id": curator_id,
                    "handle": handle,
                    "display_name": display_name,
                    "avatar_emoji": avatar_emoji,
                    "vibe_prompt": vibe_prompt,
                    "mode": mode,
                    "is_active": True,
                    "sources": [],
                },
            }
        ),
        201,
    )


@curators_bp.route("/api/curators/<int:curator_id>", methods=["PUT"])
def update_curator(curator_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    data = _request_data()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active
            FROM curators
            WHERE id = %s AND user_id = %s
            """,
            (curator_id, user_id),
        )
        existing = cursor.fetchone()
        if not existing:
            return jsonify({"success": False, "error": "Curator not found."}), 404

        handle = _normalize_handle(data["handle"]) if "handle" in data else existing[1]
        display_name = data["display_name"].strip() if "display_name" in data and data["display_name"] is not None else existing[2]
        avatar_emoji = data["avatar_emoji"].strip() if "avatar_emoji" in data and data["avatar_emoji"] is not None else existing[3]
        vibe_prompt = data["vibe_prompt"].strip() if "vibe_prompt" in data and data["vibe_prompt"] is not None else existing[4]
        mode = data["mode"].strip().lower() if "mode" in data and data["mode"] is not None else existing[5]
        is_active = (1 if _is_truthy(data["is_active"]) else 0) if "is_active" in data else int(existing[6])

        if not _HANDLE_RE.match(handle):
            return jsonify({"success": False, "error": "Handle must be 1-30 lowercase letters, digits, or underscores."}), 400
        if not display_name or len(display_name) > 60:
            return jsonify({"success": False, "error": "Display name is required (max 60 characters)."}), 400
        if mode not in _VALID_MODES:
            return jsonify({"success": False, "error": "Mode must be 'signal' or 'chill'."}), 400

        if handle != existing[1]:
            cursor.execute(
                "SELECT id FROM curators WHERE user_id = %s AND handle = %s AND id != %s",
                (user_id, handle, curator_id),
            )
            if cursor.fetchone():
                return jsonify({"success": False, "error": f"Curator @{handle} already exists."}), 409

        cursor.execute(
            """
            UPDATE curators
            SET handle = %s, display_name = %s, avatar_emoji = %s, vibe_prompt = %s, mode = %s, is_active = %s
            WHERE id = %s AND user_id = %s
            """,
            (handle, display_name, avatar_emoji, vibe_prompt, mode, is_active, curator_id, user_id),
        )

    return jsonify(
        {
            "success": True,
            "curator": {
                "id": curator_id,
                "handle": handle,
                "display_name": display_name,
                "avatar_emoji": avatar_emoji,
                "vibe_prompt": vibe_prompt,
                "mode": mode,
                "is_active": bool(is_active),
            },
        }
    )


@curators_bp.route("/api/curators/<int:curator_id>", methods=["DELETE"])
def delete_curator(curator_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM curators WHERE id = %s AND user_id = %s",
            (curator_id, user_id),
        )
        if not cursor.fetchone():
            return jsonify({"success": False, "error": "Curator not found."}), 404

        cursor.execute("DELETE FROM curator_sources WHERE curator_id = %s", (curator_id,))
        cursor.execute("DELETE FROM curators WHERE id = %s AND user_id = %s", (curator_id, user_id))

    return jsonify({"success": True})


@curators_bp.route("/api/curators/<int:curator_id>/sources", methods=["POST"])
def add_curator_source(curator_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    data = _request_data()
    source_type = (data.get("source_type") or "").strip().lower()
    source_url = (data.get("source_url") or "").strip()
    label = (data.get("label") or "").strip()

    if source_type not in _VALID_SOURCE_TYPES:
        return jsonify({"success": False, "error": "Invalid source_type."}), 400
    if not source_url:
        return jsonify({"success": False, "error": "source_url is required."}), 400
    if not label:
        label = source_url[:60]

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM curators WHERE id = %s AND user_id = %s",
            (curator_id, user_id),
        )
        if not cursor.fetchone():
            return jsonify({"success": False, "error": "Curator not found."}), 404

        resolved_url = None
        if source_type in _YOUTUBE_TYPES:
            resolved_url = resolve_youtube_channel_id(source_url)

        cursor.execute(
            """
            INSERT INTO curator_sources(curator_id, source_type, source_url, resolved_url, label)
            VALUES(%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (curator_id, source_type, source_url, resolved_url, label),
        )
        source_id = cursor.fetchone()[0]

    return (
        jsonify(
            {
                "success": True,
                "source": {
                    "id": source_id,
                    "curator_id": curator_id,
                    "source_type": source_type,
                    "source_url": source_url,
                    "resolved_url": resolved_url,
                    "label": label,
                },
            }
        ),
        201,
    )


@curators_bp.route("/api/curators/<int:curator_id>/sources/<int:source_id>", methods=["DELETE"])
def delete_curator_source(curator_id: int, source_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM curators WHERE id = %s AND user_id = %s",
            (curator_id, user_id),
        )
        if not cursor.fetchone():
            return jsonify({"success": False, "error": "Curator not found."}), 404

        cursor.execute(
            "DELETE FROM curator_sources WHERE id = %s AND curator_id = %s",
            (source_id, curator_id),
        )
        if cursor.rowcount == 0:
            return jsonify({"success": False, "error": "Source not found."}), 404

    return jsonify({"success": True})


@curators_bp.route("/api/curators/import-starter", methods=["POST"])
def import_starter_curators():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    data = _request_data()
    run_drop = _is_truthy(data.get("run_drop") if "run_drop" in data else request.args.get("run_drop"))
    imported_count = 0

    with get_connection() as conn:
        cursor = conn.cursor()
        for starter in STARTER_CURATORS:
            handle = _normalize_handle(starter.get("handle"))
            if not handle:
                continue

            cursor.execute(
                "SELECT id FROM curators WHERE user_id = %s AND handle = %s",
                (user_id, handle),
            )
            existing_curator = cursor.fetchone()
            if existing_curator:
                curator_id = existing_curator[0]
            else:
                mode = (starter.get("mode") or "signal").strip().lower()
                if mode not in _VALID_MODES:
                    mode = "signal"

                cursor.execute(
                    """
                    INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active)
                    VALUES(%s, %s, %s, %s, %s, %s, 1)
                    RETURNING id
                    """,
                    (
                        user_id,
                        handle,
                        (starter.get("display_name") or handle).strip(),
                        (starter.get("avatar_emoji") or "📡").strip(),
                        (starter.get("vibe_prompt") or "").strip(),
                        mode,
                    ),
                )
                curator_id = cursor.fetchone()[0]
                imported_count += 1

            for src in starter.get("sources") or []:
                src_type = (src.get("source_type") or "").strip().lower()
                src_url = (src.get("source_url") or "").strip()
                if src_type not in _VALID_SOURCE_TYPES or not src_url:
                    continue
                cursor.execute(
                    """
                    SELECT 1 FROM curator_sources
                    WHERE curator_id = %s AND source_type = %s AND source_url = %s
                    """,
                    (curator_id, src_type, src_url),
                )
                if cursor.fetchone():
                    continue
                cursor.execute(
                    """
                    INSERT INTO curator_sources(curator_id, source_type, source_url, resolved_url, label)
                    VALUES(%s, %s, %s, %s, %s)
                    """,
                    (
                        curator_id,
                        src_type,
                        src_url,
                        src.get("resolved_url"),
                        (src.get("label") or src_url[:60]).strip(),
                    ),
                )

    drop_result = None
    if run_drop:
        drop_result = run_drop_for_user(user_id, trigger="starter_import")

    return jsonify(
        {
            "success": True,
            "imported": imported_count,
            "drop_result": drop_result,
        }
    )


@curators_bp.route("/api/sources/block", methods=["POST"])
def block_source():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    data = _request_data()
    pattern = (data.get("pattern") or "").strip()
    source_url = (data.get("source_url") or "").strip()
    source_label = (data.get("source_label") or "").strip()
    raw_post_id = data.get("post_id")
    post_id = None
    if raw_post_id not in (None, ""):
        try:
            post_id = int(raw_post_id)
        except (TypeError, ValueError):
            post_id = None

    with get_connection() as conn:
        cursor = conn.cursor()
        if not pattern:
            pattern = source_url or source_label
        if not pattern and post_id is not None:
            cursor.execute(
                "SELECT source_url, source_label FROM posts WHERE id = %s AND user_id = %s",
                (post_id, user_id),
            )
            row = cursor.fetchone()
            if row:
                pattern = (row[0] or row[1] or "").strip()

        if not pattern:
            return jsonify({"success": False, "error": "Block pattern is required."}), 400

        cursor.execute(
            "SELECT id FROM blocked_sources WHERE user_id = %s AND LOWER(pattern) = %s",
            (user_id, pattern.lower()),
        )
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO blocked_sources(user_id, pattern) VALUES(%s, %s)",
                (user_id, pattern),
            )

        like_pattern = f"%{pattern.lower()}%"
        if post_id is not None:
            cursor.execute(
                """
                SELECT id FROM posts
                WHERE user_id = %s
                  AND curator_id IS NOT NULL
                  AND (
                    id = %s
                    OR LOWER(COALESCE(source_url, '')) LIKE %s
                    OR LOWER(COALESCE(source_label, '')) LIKE %s
                  )
                """,
                (user_id, post_id, like_pattern, like_pattern),
            )
        else:
            cursor.execute(
                """
                SELECT id FROM posts
                WHERE user_id = %s
                  AND curator_id IS NOT NULL
                  AND (
                    LOWER(COALESCE(source_url, '')) LIKE %s
                    OR LOWER(COALESCE(source_label, '')) LIKE %s
                  )
                """,
                (user_id, like_pattern, like_pattern),
            )

        post_ids = [r[0] for r in cursor.fetchall()]
        for pid in post_ids:
            cursor.execute(
                "DELETE FROM comment_likes WHERE comment_id IN (SELECT id FROM comments WHERE post_id = %s)",
                (pid,),
            )
            cursor.execute("DELETE FROM comments WHERE post_id = %s", (pid,))
            cursor.execute("DELETE FROM likes WHERE post_id = %s", (pid,))
            cursor.execute("DELETE FROM bookmarks WHERE post_id = %s", (pid,))
            cursor.execute("DELETE FROM reposts WHERE post_id = %s", (pid,))
            cursor.execute("DELETE FROM post_hashtags WHERE post_id = %s", (pid,))
            cursor.execute("DELETE FROM notifications WHERE post_id = %s", (pid,))
            cursor.execute("DELETE FROM posts WHERE id = %s", (pid,))

    return jsonify(
        {
            "success": True,
            "pattern": pattern,
            "removed_posts": len(post_ids),
        }
    )


@curators_bp.route("/api/drops/refresh", methods=["POST"])
def refresh_drops():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    data = _request_data()
    force = _is_truthy(data.get("force") if "force" in data else request.args.get("force"))
    is_testing = bool(current_app.config.get("TESTING"))

    with _refresh_lock:
        if user_id in _active_refresh_users:
            return jsonify({"success": False, "error": "Drop refresh already in progress."}), 429

        now = time.monotonic()
        last = _last_refresh_by_user.get(user_id)
        if not force and not is_testing and last is not None and (now - last) < _REFRESH_COOLDOWN_SECONDS:
            retry_after = round(_REFRESH_COOLDOWN_SECONDS - (now - last), 1)
            return (
                jsonify(
                    {
                        "success": False,
                        "error": "Please wait before refreshing again.",
                        "retry_after": retry_after,
                    }
                ),
                429,
            )
        _active_refresh_users.add(user_id)

    try:
        stats = run_drop_for_user(user_id, trigger="manual")
    finally:
        with _refresh_lock:
            _active_refresh_users.discard(user_id)
            _last_refresh_by_user[user_id] = time.monotonic()

    return jsonify({"success": True, **stats})


@curators_bp.route("/api/cron/daily-drop", methods=["GET", "POST"])
def cron_daily_drop():
    secret = current_app.config.get("CRON_SECRET") or os.environ.get("CRON_SECRET") or ""
    auth_header = request.headers.get("Authorization") or ""
    if not auth_header.startswith("Bearer "):
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    token = auth_header[7:].strip()
    if not secret or not hmac.compare_digest(token, secret):
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT user_id FROM curators WHERE is_active = 1")
        user_ids = [r[0] for r in cursor.fetchall()]

    results = []
    for uid in user_ids:
        try:
            stats = run_drop_for_user(uid, trigger="cron")
            results.append({"user_id": uid, **stats})
        except Exception as exc:
            results.append({"user_id": uid, "status": "error", "error": str(exc)})

    return jsonify(
        {
            "success": True,
            "users_processed": len(user_ids),
            "results": results,
        }
    )
