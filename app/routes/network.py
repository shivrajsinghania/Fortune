from flask import Blueprint, jsonify
from app.db import get_connection
from app.utils import auth_redirect, get_current_user, render_spa

network_bp = Blueprint("network", __name__)


@network_bp.route("/network")
def network():
    current_user_id, username = get_current_user()
    if not current_user_id:
        return auth_redirect()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT users.id,
                   users.username,
                   profiles.profile_pic,
                   EXISTS(
                       SELECT 1 FROM follows
                       WHERE follower_id = %s AND following_id = users.id
                   ) AS is_following,
                   (
                       SELECT COUNT(*) FROM messages
                       WHERE messages.sender_id = users.id
                         AND messages.receiver_id = %s
                         AND messages.is_read = 0
                   ) AS unread_count
            FROM users
            LEFT JOIN profiles ON users.id = profiles.user_id
            WHERE users.id != %s
            ORDER BY users.id DESC
            """,
            (current_user_id, current_user_id, current_user_id),
        )
        users = cursor.fetchall()

    return render_spa(
        "network.html",
        current_page="network",
        username=username,
        user_id=current_user_id,
        users=users,
        page_title="Network | Fortune",
    )


@network_bp.route("/follow/<int:user_id>", methods=["POST"])
def follow_user(user_id: int):
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify({"error": "login required"}), 401

    if current_user_id == user_id:
        return jsonify({"error": "cannot follow yourself"}), 400

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE id=%s", (user_id,))
        if not cursor.fetchone():
            return jsonify({"error": "user not found"}), 404

        cursor.execute(
            "SELECT id FROM follows WHERE follower_id=%s AND following_id=%s",
            (current_user_id, user_id),
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute(
                "DELETE FROM follows WHERE follower_id=%s AND following_id=%s",
                (current_user_id, user_id),
            )
            following = False
        else:
            cursor.execute(
                "INSERT INTO follows(follower_id, following_id) VALUES(%s, %s)",
                (current_user_id, user_id),
            )
            cursor.execute(
                """
                SELECT id FROM notifications
                WHERE receiver_id=%s AND sender_id=%s AND type='follow'
                """,
                (user_id, current_user_id),
            )
            if not cursor.fetchone():
                cursor.execute(
                    """
                    INSERT INTO notifications(receiver_id, sender_id, type)
                    VALUES (%s, %s, %s)
                    """,
                    (user_id, current_user_id, "follow"),
                )
            following = True

        cursor.execute("SELECT COUNT(*) FROM follows WHERE following_id=%s", (user_id,))
        followers_count = cursor.fetchone()[0]

    return jsonify({"following": following, "followers": followers_count})


@network_bp.route("/connections/<int:user_id>/<string:mode>")
def get_connections(user_id: int, mode: str):
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify([]), 401

    join_col = "follows.follower_id" if mode == "followers" else "follows.following_id"
    where_col = "follows.following_id" if mode == "followers" else "follows.follower_id"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT users.id,
                   users.username,
                   profiles.profile_pic,
                   EXISTS(
                       SELECT 1 FROM follows f2
                       WHERE f2.follower_id = %s AND f2.following_id = users.id
                   ) AS is_following,
                   EXISTS(
                       SELECT 1 FROM follows f3
                       WHERE f3.follower_id = users.id AND f3.following_id = %s
                   ) AS follows_me
            FROM follows
            JOIN users ON {join_col} = users.id
            LEFT JOIN profiles ON users.id = profiles.user_id
            WHERE {where_col} = %s
            """,
            (current_user_id, current_user_id, user_id),
        )
        users = cursor.fetchall()

    return jsonify([list(u) for u in users])
