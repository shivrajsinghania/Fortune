from datetime import datetime, timezone
from flask import Blueprint, jsonify, request
from app.db import get_connection
from app.services.curator_engine import generate_curator_comment_reply
from app.utils import get_current_user

comments_bp = Blueprint("comments", __name__)


def _format_timestamp(value) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(value, str) and value:
        if "T" not in value and "Z" not in value and "GMT" not in value:
            return value.replace(" ", "T") + "Z"
        return value
    return ""


@comments_bp.route("/comments/<int:post_id>")
def get_comments(post_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT comments.id,
                   comments.text,
                   users.username,
                   comments.user_id,
                   COALESCE(profiles.profile_pic, '/static/default.png') AS profile_pic,
                   (
                       SELECT COUNT(*) FROM comment_likes
                       WHERE comment_likes.comment_id = comments.id
                   ) AS like_count,
                   EXISTS(
                       SELECT 1 FROM comment_likes
                       WHERE comment_likes.comment_id = comments.id
                         AND comment_likes.user_id = %s
                   ) AS liked_by_user,
                   comments.parent_id,
                   comments.created_at
            FROM comments
            JOIN users ON comments.user_id = users.id
            LEFT JOIN profiles ON profiles.user_id = users.id
            WHERE comments.post_id = %s
            ORDER BY comments.id DESC
            """,
            (user_id, post_id),
        )
        comments = cursor.fetchall()

    formatted = []
    for row in comments:
        item = list(row)
        item[8] = _format_timestamp(item[8])
        formatted.append(item)

    return jsonify(formatted)


@comments_bp.route("/add-comment/<int:post_id>", methods=["POST"])
def add_comment(post_id: int):
    user_id, username = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    payload = request.get_json(silent=True) or {}
    text = (payload.get("text") or "").strip()
    if not text:
        return jsonify({"error": "empty"}), 400

    raw_parent_id = payload.get("parent_id")
    parent_id = None
    if raw_parent_id not in (None, ""):
        try:
            parent_id = int(raw_parent_id)
        except (TypeError, ValueError):
            parent_id = None

    curator_row = None
    post_caption = ""
    post_takeaway = ""

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT user_id, curator_id, caption, key_takeaway FROM posts WHERE id=%s",
            (post_id,),
        )
        post = cursor.fetchone()
        if not post:
            return jsonify({"error": "Post not found"}), 404

        post_owner = post[0]
        curator_id = post[1]
        post_caption = post[2] or ""
        post_takeaway = post[3] or ""

        if curator_id is not None:
            cursor.execute(
                "SELECT display_name, handle, avatar_emoji, vibe_prompt FROM curators WHERE id=%s",
                (curator_id,),
            )
            curator_row = cursor.fetchone()

        parent_owner = None
        if parent_id is not None:
            cursor.execute(
                "SELECT id, user_id FROM comments WHERE id=%s AND post_id=%s",
                (parent_id, post_id),
            )
            parent_row = cursor.fetchone()
            if parent_row:
                parent_owner = parent_row[1]
            else:
                parent_id = None

        cursor.execute("SELECT profile_pic FROM profiles WHERE user_id=%s", (user_id,))
        profile = cursor.fetchone()
        profile_pic = profile[0] if (profile and profile[0]) else "/static/default.png"

        cursor.execute(
            """
            INSERT INTO comments(user_id, post_id, text, parent_id)
            VALUES(%s, %s, %s, %s)
            RETURNING id
            """,
            (user_id, post_id, text, parent_id),
        )
        comment_id = cursor.fetchone()[0]

        if parent_owner is not None and parent_owner != user_id:
            cursor.execute(
                """
                INSERT INTO notifications(receiver_id, sender_id, type, post_id, comment_text)
                VALUES(%s, %s, %s, %s, %s)
                """,
                (parent_owner, user_id, "reply", post_id, text),
            )
        elif post_owner != user_id:
            cursor.execute(
                """
                INSERT INTO notifications(receiver_id, sender_id, type, post_id, comment_text)
                VALUES(%s, %s, %s, %s, %s)
                """,
                (post_owner, user_id, "comment", post_id, text),
            )

    curator_reply_data = None
    if curator_row is not None:
        c_name, c_handle, c_emoji, c_vibe = curator_row
        reply_text = generate_curator_comment_reply(
            curator_name=c_name or c_handle,
            curator_handle=c_handle,
            vibe_prompt=c_vibe or "",
            post_caption=post_caption,
            key_takeaway=post_takeaway,
            user_comment=text,
            commenter_username=username,
        )
        if reply_text:
            formatted_reply = f"{c_emoji or '✦'} @{c_handle}: {reply_text}"
            with get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO comments(user_id, post_id, text, parent_id)
                    VALUES(%s, %s, %s, %s)
                    RETURNING id
                    """,
                    (post_owner, post_id, formatted_reply, comment_id),
                )
                reply_id = cursor.fetchone()[0]
            curator_reply_data = {
                "comment_id": reply_id,
                "parent_id": comment_id,
                "text": formatted_reply,
                "curator_handle": c_handle,
            }

    resp_payload = {
        "success": True,
        "username": username,
        "text": text,
        "comment_id": comment_id,
        "user_id": user_id,
        "profile_pic": profile_pic,
        "parent_id": parent_id,
    }
    if curator_reply_data:
        resp_payload["curator_reply"] = curator_reply_data

    return jsonify(resp_payload)


@comments_bp.route("/delete-comment/<int:comment_id>", methods=["POST"])
def delete_comment(comment_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM comments WHERE id=%s", (comment_id,))
        comment = cursor.fetchone()

        if not comment:
            return jsonify({"error": "not found"}), 404
        if comment[0] != user_id:
            return jsonify({"error": "unauthorized"}), 403

        cursor.execute("DELETE FROM comment_likes WHERE comment_id=%s", (comment_id,))
        cursor.execute("DELETE FROM comments WHERE id=%s", (comment_id,))

    return jsonify({"success": True})


@comments_bp.route("/like-comment/<int:comment_id>", methods=["POST"])
def like_comment(comment_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id, post_id FROM comments WHERE id=%s", (comment_id,))
        comment = cursor.fetchone()
        if not comment:
            return jsonify({"error": "not found"}), 404

        comment_owner, real_post_id = comment[0], comment[1]

        cursor.execute(
            "SELECT id FROM comment_likes WHERE user_id=%s AND comment_id=%s",
            (user_id, comment_id),
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute(
                "DELETE FROM comment_likes WHERE user_id=%s AND comment_id=%s",
                (user_id, comment_id),
            )
            liked = False
        else:
            cursor.execute(
                "INSERT INTO comment_likes(user_id, comment_id) VALUES(%s, %s)",
                (user_id, comment_id),
            )
            if comment_owner != user_id:
                cursor.execute(
                    """
                    SELECT id FROM notifications
                    WHERE receiver_id=%s AND sender_id=%s AND type='comment_like' AND post_id=%s
                    """,
                    (comment_owner, user_id, real_post_id),
                )
                if not cursor.fetchone():
                    cursor.execute(
                        """
                        INSERT INTO notifications(receiver_id, sender_id, type, post_id)
                        VALUES(%s, %s, %s, %s)
                        """,
                        (comment_owner, user_id, "comment_like", real_post_id),
                    )
            liked = True

        cursor.execute("SELECT COUNT(*) FROM comment_likes WHERE comment_id=%s", (comment_id,))
        count = cursor.fetchone()[0]

    return jsonify({"liked": liked, "comment_likes": count})
