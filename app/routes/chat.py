from datetime import datetime, timezone
from flask import Blueprint, jsonify, request, session
from flask_socketio import emit, join_room
from app.db import get_connection
from app.utils import auth_redirect, get_current_user, render_spa

chat_bp = Blueprint("chat", __name__)

_socketio = None


def _format_timestamp(value) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(value, str) and value:
        if "T" not in value and "Z" not in value and "GMT" not in value:
            return value.replace(" ", "T") + "Z"
        return value
    return ""


def _ensure_messages_is_read(conn) -> None:
    """Ensure messages.is_read exists on both PostgreSQL and SQLite."""
    cursor = conn.cursor()
    if getattr(conn, "backend", "sqlite") == "postgres":
        cursor.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS is_read INTEGER DEFAULT 0")
    else:
        cursor.execute("PRAGMA table_info(messages)")
        cols = [row[1] for row in cursor.fetchall()]
        if "is_read" not in cols:
            cursor.execute("ALTER TABLE messages ADD COLUMN is_read INTEGER DEFAULT 0")


@chat_bp.route("/chat/<int:user_id>")
def chat(user_id: int):
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return auth_redirect()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT users.username, profiles.profile_pic
            FROM users
            LEFT JOIN profiles ON users.id = profiles.user_id
            WHERE users.id = %s
            """,
            (user_id,),
        )
        other_user = cursor.fetchone()

    if not other_user:
        return render_spa("not_found.html", message="User not found!", page_title="Not Found | Fortune"), 404

    other_username, other_profile_pic = other_user[0], other_user[1]

    return render_spa(
        "chat.html",
        current_user_id=current_user_id,
        other_user_id=user_id,
        other_username=other_username,
        other_profile_pic=other_profile_pic,
        current_page="chat",
        show_navbar=False,
        show_bottom_nav=False,
        page_title=f"Chat with {other_username} | Fortune",
    )


@chat_bp.route("/send-message", methods=["POST"])
def send_message():
    sender_id, _ = get_current_user()
    if not sender_id:
        return jsonify({"success": False, "error": "login required"}), 401

    data = request.get_json(silent=True) or {}
    receiver_id = data.get("receiver_id")
    text = (data.get("message") or "").strip()

    if not receiver_id or not text:
        return jsonify({"success": False, "error": "receiver_id and message required"}), 400

    with get_connection() as conn:
        _ensure_messages_is_read(conn)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO messages(sender_id, receiver_id, message, is_read)
            VALUES(%s, %s, %s, 0)
            RETURNING id
            """,
            (sender_id, receiver_id, text),
        )
        message_id = cursor.fetchone()[0]

    return jsonify(
        {
            "success": True,
            "message_id": message_id,
            "message": text,
            "sender_id": sender_id,
            "receiver_id": receiver_id,
            "is_read": 0,
        }
    )


@chat_bp.route("/get-messages/<int:user_id>")
def get_messages(user_id: int):
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify([]), 401

    with get_connection() as conn:
        _ensure_messages_is_read(conn)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE messages
            SET is_read = 1
            WHERE sender_id = %s AND receiver_id = %s AND COALESCE(is_read, 0) = 0
            """,
            (user_id, current_user_id),
        )
        cursor.execute(
            """
            SELECT sender_id, message, id, COALESCE(is_read, 0), created_at
            FROM messages
            WHERE (sender_id = %s AND receiver_id = %s)
               OR (sender_id = %s AND receiver_id = %s)
            ORDER BY id ASC
            """,
            (current_user_id, user_id, user_id, current_user_id),
        )
        messages = cursor.fetchall()

    formatted = []
    for row in messages:
        item = list(row)
        item[3] = int(item[3] or 0)
        item[4] = _format_timestamp(item[4])
        formatted.append(item)

    return jsonify(formatted)


@chat_bp.route("/chat/<int:user_id>/send", methods=["POST"])
def send_chat_message(user_id: int):
    sender_id, _ = get_current_user()
    if not sender_id:
        return jsonify({"success": False, "error": "login required"}), 401

    data = request.get_json(silent=True) or {}
    text = (data.get("message") or "").strip()
    if not text:
        return jsonify({"success": False, "error": "message required"}), 400

    with get_connection() as conn:
        _ensure_messages_is_read(conn)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO messages(sender_id, receiver_id, message, is_read)
            VALUES(%s, %s, %s, 0)
            RETURNING id
            """,
            (sender_id, user_id, text),
        )
        message_id = cursor.fetchone()[0]

    return jsonify(
        {
            "success": True,
            "message_id": message_id,
            "message": text,
            "sender_id": sender_id,
            "receiver_id": user_id,
            "is_read": 0,
        }
    )


@chat_bp.route("/chat/<int:user_id>/messages")
def poll_chat_messages(user_id: int):
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify({"messages": []}), 401

    after_id = max(0, request.args.get("after_id", 0, type=int) or 0)

    with get_connection() as conn:
        _ensure_messages_is_read(conn)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE messages
            SET is_read = 1
            WHERE sender_id = %s AND receiver_id = %s AND COALESCE(is_read, 0) = 0
            """,
            (user_id, current_user_id),
        )
        cursor.execute(
            """
            SELECT id, sender_id, receiver_id, message, COALESCE(is_read, 0), created_at
            FROM messages
            WHERE id > %s
              AND (
                (sender_id = %s AND receiver_id = %s)
                OR (sender_id = %s AND receiver_id = %s)
              )
            ORDER BY id ASC
            """,
            (after_id, current_user_id, user_id, user_id, current_user_id),
        )
        rows = cursor.fetchall()

    messages = [
        {
            "id": row[0],
            "sender_id": row[1],
            "receiver_id": row[2],
            "message": row[3],
            "is_read": int(row[4] or 0),
            "created_at": _format_timestamp(row[5]),
        }
        for row in rows
    ]
    return jsonify({"messages": messages})


@chat_bp.route("/chat/<int:user_id>/read", methods=["POST"])
def mark_chat_read(user_id: int):
    current_user_id, _ = get_current_user()
    if not current_user_id:
        return jsonify({"success": False, "error": "login required"}), 401

    with get_connection() as conn:
        _ensure_messages_is_read(conn)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE messages
            SET is_read = 1
            WHERE sender_id = %s AND receiver_id = %s AND COALESCE(is_read, 0) = 0
            """,
            (user_id, current_user_id),
        )

    if _socketio is not None:
        _socketio.emit(
            "messages_read",
            {"reader_id": current_user_id, "sender_id": user_id},
            room=f"user_{user_id}",
        )

    return jsonify({"success": True})


def register_socket_handlers(socketio):
    """Register Socket.IO event handlers for real-time chat and user rooms."""
    global _socketio
    _socketio = socketio

    @socketio.on("connect")
    def handle_connect():
        user_id = session.get("user_id")
        if user_id:
            join_room(f"user_{user_id}")

    @socketio.on("send_message")
    def handle_send_message(data):
        if not isinstance(data, dict):
            return
        sender_id = session.get("user_id") or data.get("sender_id")
        receiver_id = data.get("receiver_id")
        message = (data.get("message") or "").strip()
        if not sender_id or not receiver_id or not message:
            return

        with get_connection() as conn:
            _ensure_messages_is_read(conn)
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO messages(sender_id, receiver_id, message, is_read)
                VALUES(%s, %s, %s, 0)
                RETURNING id
                """,
                (sender_id, receiver_id, message),
            )
            message_id = cursor.fetchone()[0]

        payload = {
            "message_id": message_id,
            "sender_id": sender_id,
            "receiver_id": receiver_id,
            "message": message,
            "is_read": 0,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        emit("receive_message", payload, room=f"user_{receiver_id}")
        if str(receiver_id) != str(sender_id):
            emit("receive_message", payload, room=f"user_{sender_id}")
            emit(
                "unread_dm_update",
                {
                    "sender_id": sender_id,
                    "receiver_id": receiver_id,
                    "message_id": message_id,
                    "message": message,
                },
                room=f"user_{receiver_id}",
            )

    @socketio.on("typing")
    def handle_typing(data):
        if not isinstance(data, dict):
            return
        sender_id = session.get("user_id") or data.get("sender_id")
        receiver_id = data.get("receiver_id")
        if not sender_id or not receiver_id:
            return
        emit(
            "user_typing",
            {"sender_id": sender_id, "receiver_id": receiver_id},
            room=f"user_{receiver_id}",
        )

    @socketio.on("stop_typing")
    def handle_stop_typing(data):
        if not isinstance(data, dict):
            return
        sender_id = session.get("user_id") or data.get("sender_id")
        receiver_id = data.get("receiver_id")
        if not sender_id or not receiver_id:
            return
        emit(
            "user_stop_typing",
            {"sender_id": sender_id, "receiver_id": receiver_id},
            room=f"user_{receiver_id}",
        )

    @socketio.on("mark_read")
    def handle_mark_read(data):
        if not isinstance(data, dict):
            return
        current_user_id = session.get("user_id") or data.get("reader_id")
        other_user_id = data.get("sender_id") or data.get("user_id")
        if not current_user_id or not other_user_id:
            return

        with get_connection() as conn:
            _ensure_messages_is_read(conn)
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE messages
                SET is_read = 1
                WHERE sender_id = %s AND receiver_id = %s AND COALESCE(is_read, 0) = 0
                """,
                (other_user_id, current_user_id),
            )

        emit(
            "messages_read",
            {"reader_id": current_user_id, "sender_id": other_user_id},
            room=f"user_{other_user_id}",
        )
