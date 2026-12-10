from datetime import date, timedelta
from flask import Blueprint, jsonify, request
from app.db import get_connection
from app.utils import auth_redirect, get_current_user, render_spa

growth_bp = Blueprint("growth", __name__)


def _aggregate_daily_counts(cursor, query: str, params: tuple) -> dict[str, int]:
    cursor.execute(query, params)
    counts: dict[str, int] = {}
    for row in cursor.fetchall():
        if row[0] is not None:
            key = row[0].isoformat() if hasattr(row[0], "isoformat") else str(row[0])[:10]
            counts[key] = int(row[1])
    return counts


@growth_bp.route("/growth")
def growth():
    user_id, username = get_current_user()
    if not user_id:
        return auth_redirect()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM posts WHERE user_id=%s),
                (SELECT COUNT(*) FROM follows WHERE following_id=%s),
                (SELECT COUNT(*) FROM follows WHERE follower_id=%s),
                (
                    SELECT COUNT(*) FROM follows f1
                    JOIN follows f2
                      ON f1.follower_id = f2.following_id
                     AND f1.following_id = f2.follower_id
                    WHERE f1.follower_id = %s
                ),
                (SELECT COUNT(*) FROM profile_views WHERE profile_user_id=%s),
                (
                    SELECT COUNT(*) FROM likes
                    JOIN posts ON likes.post_id = posts.id
                    WHERE posts.user_id = %s
                ),
                (
                    SELECT COUNT(*) FROM comments
                    JOIN posts ON comments.post_id = posts.id
                    WHERE posts.user_id = %s
                )
            """,
            (user_id, user_id, user_id, user_id, user_id, user_id, user_id),
        )
        row = cursor.fetchone()

    post_count = int(row[0]) if row else 0
    followers_count = int(row[1]) if row else 0
    following_count = int(row[2]) if row else 0
    mutual_connections = int(row[3]) if row else 0
    profile_views_count = int(row[4]) if row else 0
    total_likes_received = int(row[5]) if row else 0
    total_comments_received = int(row[6]) if row else 0

    return render_spa(
        "growth.html",
        current_page="growth",
        username=username,
        user_id=user_id,
        post_count=post_count,
        followers_count=followers_count,
        following_count=following_count,
        mutual_connections=mutual_connections,
        profile_views_count=profile_views_count,
        total_likes_received=total_likes_received,
        total_comments_received=total_comments_received,
        page_title="Growth | Fortune",
    )


@growth_bp.route("/api/growth-metrics")
def api_growth_metrics():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    days_arg = request.args.get("days", 7, type=int) or 7
    days = 30 if days_arg >= 30 else 7

    today = date.today()
    start_day = today - timedelta(days=days - 1)
    labels = [(start_day + timedelta(days=i)).isoformat() for i in range(days)]
    start_str = labels[0]

    with get_connection() as conn:
        cursor = conn.cursor()
        views_map = _aggregate_daily_counts(
            cursor,
            """
            SELECT DATE(viewed_at) AS d, COUNT(*)
            FROM profile_views
            WHERE profile_user_id = %s AND DATE(viewed_at) >= %s
            GROUP BY DATE(viewed_at)
            """,
            (user_id, start_str),
        )
        likes_map = _aggregate_daily_counts(
            cursor,
            """
            SELECT DATE(likes.created_at) AS d, COUNT(*)
            FROM likes
            JOIN posts ON likes.post_id = posts.id
            WHERE posts.user_id = %s AND DATE(likes.created_at) >= %s
            GROUP BY DATE(likes.created_at)
            """,
            (user_id, start_str),
        )
        comments_map = _aggregate_daily_counts(
            cursor,
            """
            SELECT DATE(comments.created_at) AS d, COUNT(*)
            FROM comments
            JOIN posts ON comments.post_id = posts.id
            WHERE posts.user_id = %s AND DATE(comments.created_at) >= %s
            GROUP BY DATE(comments.created_at)
            """,
            (user_id, start_str),
        )
        followers_map = _aggregate_daily_counts(
            cursor,
            """
            SELECT DATE(created_at) AS d, COUNT(*)
            FROM follows
            WHERE following_id = %s AND DATE(created_at) >= %s
            GROUP BY DATE(created_at)
            """,
            (user_id, start_str),
        )

    return jsonify(
        {
            "labels": labels,
            "views": [views_map.get(d, 0) for d in labels],
            "likes": [likes_map.get(d, 0) for d in labels],
            "comments": [comments_map.get(d, 0) for d in labels],
            "followers": [followers_map.get(d, 0) for d in labels],
        }
    )
