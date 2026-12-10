from flask import Blueprint, jsonify, render_template, request
from app.db import get_connection
from app.utils import POST_SELECT_COLS, auth_redirect, get_current_user, render_spa

feed_bp = Blueprint("feed", __name__)

FEED_PAGE_SIZE = 10
FINITE_DROP_SIZE = 15


def _resolve_tab(user_id: int, raw_tab: str | None) -> tuple[str, bool]:
    """Resolve feed tab ('signal', 'chill', 'social') and following-only flag."""
    cleaned = (raw_tab or "").strip().lower()
    if cleaned == "signal":
        return "signal", False
    if cleaned == "chill":
        return "chill", False
    if cleaned in ("social", "for_you"):
        return "social", False
    if cleaned == "following":
        return "social", True

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT 1 FROM posts WHERE user_id = %s AND feed_mode = 'signal' LIMIT 1",
            (user_id,),
        )
        if cursor.fetchone():
            return "signal", False

        cursor.execute(
            "SELECT 1 FROM posts WHERE (feed_mode = 'social' OR feed_mode IS NULL) LIMIT 1",
        )
        if cursor.fetchone():
            return "social", False

    return "signal", False


def _normalize_tag(raw_tag: str | None) -> str:
    return (raw_tag or "").strip().lstrip("#").lower()


def _get_drop_meta(user_id: int) -> dict:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT items_blocked_safety, created_at FROM drop_runs WHERE user_id = %s ORDER BY id DESC LIMIT 1",
            (user_id,),
        )
        drop_row = cursor.fetchone()
        cursor.execute("SELECT 1 FROM curators WHERE user_id = %s LIMIT 1", (user_id,))
        has_curators = bool(cursor.fetchone())

    return {
        "blocked_count": int(drop_row[0]) if drop_row and drop_row[0] is not None else 0,
        "last_drop_at": drop_row[1] if drop_row else None,
        "has_curators": has_curators,
    }


def _fetch_feed_posts(
    user_id: int,
    limit: int = FEED_PAGE_SIZE,
    offset: int = 0,
    tab: str = "signal",
    following_only: bool = False,
    tag: str = "",
):
    where_clauses = []
    filter_params: list = []

    if tab in ("signal", "chill"):
        where_clauses.append("posts.user_id = %s")
        filter_params.append(user_id)
        where_clauses.append("posts.feed_mode = %s")
        filter_params.append(tab)
    else:
        where_clauses.append("COALESCE(posts.feed_mode, 'social') = 'social'")
        if following_only:
            where_clauses.append(
                "EXISTS(SELECT 1 FROM follows f WHERE f.follower_id = %s AND f.following_id = posts.user_id)"
            )
            filter_params.append(user_id)

    if tag:
        where_clauses.append(
            "EXISTS(SELECT 1 FROM post_hashtags ph WHERE ph.post_id = posts.id AND ph.tag = %s)"
        )
        filter_params.append(tag)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    is_finite = tab in ("signal", "chill")
    query_limit = FINITE_DROP_SIZE if is_finite else limit + 1
    query_offset = 0 if is_finite else offset
    params = [user_id, user_id, user_id, user_id, user_id, *filter_params, query_limit, query_offset]

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT {POST_SELECT_COLS}
            FROM posts
            JOIN users ON posts.user_id = users.id
            LEFT JOIN profiles ON profiles.user_id = users.id
            LEFT JOIN curators ON posts.curator_id = curators.id
            {where_sql}
            ORDER BY posts.id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(params),
        )
        rows = cursor.fetchall()

    if is_finite:
        return rows[:FINITE_DROP_SIZE], False

    has_more = len(rows) > limit
    return rows[:limit], has_more


@feed_bp.route("/feed")
def feed():
    user_id, username = get_current_user()
    if not user_id:
        return auth_redirect()

    tab, following_only = _resolve_tab(user_id, request.args.get("tab"))
    tag = _normalize_tag(request.args.get("tag"))
    limit = FINITE_DROP_SIZE if tab in ("signal", "chill") else FEED_PAGE_SIZE
    posts, has_more = _fetch_feed_posts(
        user_id,
        limit=limit,
        offset=0,
        tab=tab,
        following_only=following_only,
        tag=tag,
    )
    meta = _get_drop_meta(user_id)

    return render_spa(
        "feed.html",
        posts=posts,
        has_more=has_more,
        next_offset=len(posts),
        user_id=user_id,
        current_page="feed",
        username=username,
        active_tab=tab,
        following_only=following_only,
        active_tag=tag,
        drop_count=len(posts),
        blocked_count=meta["blocked_count"],
        last_drop_at=meta["last_drop_at"],
        has_curators=meta["has_curators"],
        page_title="Feed | Fortune",
    )


@feed_bp.route("/feed/more")
def feed_more():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    offset = max(0, request.args.get("offset", 0, type=int) or 0)
    tab, following_only = _resolve_tab(user_id, request.args.get("tab"))
    if tab in ("signal", "chill"):
        return jsonify({"html": "", "has_more": False, "next_offset": offset})

    tag = _normalize_tag(request.args.get("tag"))
    posts, has_more = _fetch_feed_posts(
        user_id,
        limit=FEED_PAGE_SIZE,
        offset=offset,
        tab=tab,
        following_only=following_only,
        tag=tag,
    )
    html = render_template("components/feed_items.html", posts=posts, user_id=user_id)
    return jsonify(
        {
            "html": html,
            "has_more": has_more,
            "next_offset": offset + len(posts),
        }
    )


@feed_bp.route("/api/discovery")
def api_discovery():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT users.id,
                   users.username,
                   COALESCE(profiles.name, '') AS name,
                   COALESCE(profiles.profile_pic, '/static/default.png') AS profile_pic,
                   EXISTS(
                       SELECT 1 FROM follows
                       WHERE follows.follower_id = %s AND follows.following_id = users.id
                   ) AS is_following
            FROM users
            LEFT JOIN profiles ON profiles.user_id = users.id
            WHERE users.id != %s
            ORDER BY is_following ASC, users.id DESC
            LIMIT 5
            """,
            (user_id, user_id),
        )
        builder_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT tag, COUNT(*) AS cnt
            FROM post_hashtags
            GROUP BY tag
            ORDER BY cnt DESC, tag ASC
            LIMIT 10
            """
        )
        hashtag_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM notifications WHERE receiver_id=%s AND is_read=0),
                (SELECT COUNT(*) FROM messages WHERE receiver_id=%s AND is_read=0)
            """,
            (user_id, user_id),
        )
        counts = cursor.fetchone()

    suggested_builders = [
        {
            "id": r[0],
            "username": r[1],
            "name": r[2],
            "profile_pic": r[3] or "/static/default.png",
            "is_following": bool(r[4]),
        }
        for r in builder_rows
    ]
    trending_hashtags = [{"tag": r[0], "count": int(r[1])} for r in hashtag_rows]

    return jsonify(
        {
            "suggested_builders": suggested_builders,
            "trending_hashtags": trending_hashtags,
            "unread_notifications": int(counts[0]) if counts else 0,
            "unread_messages": int(counts[1]) if counts else 0,
        }
    )


@feed_bp.route("/api/search")
def api_search():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    raw_q = (request.args.get("q") or "").strip()
    if not raw_q:
        return jsonify({"users": [], "hashtags": []})

    user_q = raw_q.lstrip("@").lower()
    tag_q = raw_q.lstrip("#").lower()

    with get_connection() as conn:
        cursor = conn.cursor()
        users_rows = []
        if not raw_q.startswith("#") and user_q:
            like_user = f"%{user_q}%"
            cursor.execute(
                """
                SELECT users.id,
                       users.username,
                       COALESCE(profiles.name, '') AS name,
                       COALESCE(profiles.profile_pic, '/static/default.png') AS profile_pic
                FROM users
                LEFT JOIN profiles ON profiles.user_id = users.id
                WHERE LOWER(users.username) LIKE %s
                   OR LOWER(COALESCE(profiles.name, '')) LIKE %s
                ORDER BY users.username ASC
                LIMIT 10
                """,
                (like_user, like_user),
            )
            users_rows = cursor.fetchall()

        hashtag_rows = []
        if not raw_q.startswith("@") and tag_q:
            like_tag = f"%{tag_q}%"
            cursor.execute(
                """
                SELECT tag, COUNT(*) AS cnt
                FROM post_hashtags
                WHERE LOWER(tag) LIKE %s
                GROUP BY tag
                ORDER BY cnt DESC, tag ASC
                LIMIT 10
                """,
                (like_tag,),
            )
            hashtag_rows = cursor.fetchall()

    return jsonify(
        {
            "users": [
                {
                    "id": r[0],
                    "username": r[1],
                    "name": r[2],
                    "profile_pic": r[3] or "/static/default.png",
                }
                for r in users_rows
            ],
            "hashtags": [{"tag": r[0], "count": int(r[1])} for r in hashtag_rows],
        }
    )
