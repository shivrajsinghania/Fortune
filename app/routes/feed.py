from flask import Blueprint, jsonify, render_template, request
from app.db import get_connection
from app.utils import POST_SELECT_COLS, auth_redirect, get_current_user, render_spa

feed_bp = Blueprint("feed", __name__)

FEED_PAGE_SIZE = 10


def _normalize_tab(raw_tab: str | None) -> str:
    return "following" if (raw_tab or "").strip().lower() == "following" else "for_you"


def _normalize_tag(raw_tag: str | None) -> str:
    return (raw_tag or "").strip().lstrip("#").lower()


def _fetch_feed_posts(
    user_id: int,
    limit: int = FEED_PAGE_SIZE,
    offset: int = 0,
    tab: str = "for_you",
    tag: str = "",
):
    where_clauses = []
    filter_params: list = []

    if tab == "following":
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

    params = [user_id, user_id, user_id, user_id, user_id, *filter_params, limit + 1, offset]

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT {POST_SELECT_COLS}
            FROM posts
            JOIN users ON posts.user_id = users.id
            LEFT JOIN profiles ON profiles.user_id = users.id
            {where_sql}
            ORDER BY posts.id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(params),
        )
        rows = cursor.fetchall()

    has_more = len(rows) > limit
    return rows[:limit], has_more


@feed_bp.route("/feed")
def feed():
    user_id, username = get_current_user()
    if not user_id:
        return auth_redirect()

    tab = _normalize_tab(request.args.get("tab"))
    tag = _normalize_tag(request.args.get("tag"))
    posts, has_more = _fetch_feed_posts(user_id, limit=FEED_PAGE_SIZE, offset=0, tab=tab, tag=tag)

    return render_spa(
        "feed.html",
        posts=posts,
        has_more=has_more,
        next_offset=len(posts),
        user_id=user_id,
        current_page="feed",
        username=username,
        active_tab=tab,
        active_tag=tag,
        page_title="Feed | Fortune",
    )


@feed_bp.route("/feed/more")
def feed_more():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    offset = max(0, request.args.get("offset", 0, type=int) or 0)
    tab = _normalize_tab(request.args.get("tab"))
    tag = _normalize_tag(request.args.get("tag"))
    posts, has_more = _fetch_feed_posts(user_id, limit=FEED_PAGE_SIZE, offset=offset, tab=tab, tag=tag)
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
