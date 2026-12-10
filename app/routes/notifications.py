from datetime import datetime, timezone
from flask import Blueprint, jsonify
from app.db import get_connection
from app.utils import auth_redirect, get_current_user, render_spa

notifications_bp = Blueprint("notifications", __name__)

SUPPORTED_NOTIFICATION_TYPES = (
    "like",
    "comment",
    "reply",
    "comment_like",
    "follow",
    "repost",
    "mention",
)


def _format_timestamp(value) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(value, str) and value:
        # SQLite CURRENT_TIMESTAMP produces "YYYY-MM-DD HH:MM:SS" in UTC
        if "T" not in value and "Z" not in value and "GMT" not in value:
            return value.replace(" ", "T") + "Z"
        return value
    return ""


@notifications_bp.route("/notifications/unread-count")
def notifications_unread_count():
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify({"count": 0}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM notifications
            WHERE receiver_id = %s
              AND COALESCE(is_read, 0) = 0
            """,
            (current_user_id,),
        )
        count = cursor.fetchone()[0]

    return jsonify({"count": int(count or 0)})


@notifications_bp.route("/notifications/mark-read", methods=["POST"])
def notifications_mark_read():
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify({"success": False, "error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE notifications
            SET is_read = 1
            WHERE receiver_id = %s
              AND COALESCE(is_read, 0) = 0
            """,
            (current_user_id,),
        )

    return jsonify({"success": True})


@notifications_bp.route("/notifications-data")
def notifications_data():
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify([]), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT notifications.id,
                   users.username,
                   notifications.type,
                   notifications.created_at,
                   profiles.profile_pic,
                   notifications.sender_id,
                   notifications.post_id,
                   notifications.comment_text,
                   posts.image_url,
                   posts.user_id,
                   EXISTS(
                       SELECT 1 FROM follows
                       WHERE follower_id = %s
                         AND following_id = notifications.sender_id
                   ) AS is_following_sender,
                   COALESCE(notifications.is_read, 0) AS is_read
            FROM notifications
            JOIN users ON notifications.sender_id = users.id
            LEFT JOIN profiles ON users.id = profiles.user_id
            LEFT JOIN posts ON notifications.post_id = posts.id
            WHERE notifications.receiver_id = %s
            ORDER BY notifications.id DESC
            LIMIT 50
            """,
            (current_user_id, current_user_id),
        )
        rows = cursor.fetchall()

    formatted = []
    for row in rows:
        item = list(row)
        item[3] = _format_timestamp(item[3])
        item[10] = bool(item[10])
        item[11] = int(item[11] or 0)
        formatted.append(item)

    return jsonify(formatted)


@notifications_bp.route("/notifications")
def notifications():
    current_user_id, username = get_current_user()
    if not current_user_id:
        return auth_redirect()

    return render_spa(
        "notifications.html",
        current_page="notifications",
        username=username,
        user_id=current_user_id,
        page_title="Notifications | Fortune",
    )
