import json
from flask import Blueprint, jsonify, request
from app.db import get_connection
from app.services.media import delete_images, upload_images
from app.utils import (
    POST_SELECT_COLS,
    auth_redirect,
    extract_hashtags,
    extract_mentions,
    get_current_user,
    render_spa,
)

posts_bp = Blueprint("posts", __name__)

MAX_CAROUSEL_IMAGES = 5


def _parse_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@posts_bp.route("/create-post", methods=["GET", "POST"])
def create_post():
    user_id, _ = get_current_user()
    if not user_id:
        if request.method == "GET":
            return auth_redirect()
        return jsonify({"success": False, "redirect": "/login-page"}), 401

    if request.method == "GET":
        return render_spa(
            "create_post.html",
            current_page="create_post",
            show_navbar=False,
            show_bottom_nav=False,
            page_title="Create Post | Fortune",
        )

    caption = (request.form.get("caption") or "").strip()
    fit_type = request.form.get("fit_type", "cover")
    if fit_type not in ("cover", "contain"):
        fit_type = "cover"

    repost_of = _parse_int(request.form.get("repost_of"))

    raw_files = request.files.getlist("images") + request.files.getlist("image")
    files = [f for f in raw_files if f and getattr(f, "filename", None)]

    if len(files) > MAX_CAROUSEL_IMAGES:
        return jsonify({"success": False, "message": f"Maximum {MAX_CAROUSEL_IMAGES} images allowed."}), 400

    if not files and not caption and not repost_of:
        return jsonify({"success": False, "message": "Please add a caption or at least one image."}), 400

    try:
        uploaded = upload_images(files)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    media_urls = [url for url, _ in uploaded]
    media_public_ids = [pid for _, pid in uploaded]
    image_url = media_urls[0] if media_urls else None
    public_id = media_public_ids[0] if media_public_ids else None

    if len(media_urls) > 1:
        post_type = "carousel"
    elif len(media_urls) == 1:
        post_type = "image"
    elif repost_of:
        post_type = "repost"
    else:
        post_type = "text"

    media_urls_json = json.dumps(media_urls)
    media_public_ids_json = json.dumps(media_public_ids)

    hashtags = extract_hashtags(caption)
    mentions = extract_mentions(caption)

    with get_connection() as conn:
        cursor = conn.cursor()
        if repost_of is not None:
            cursor.execute("SELECT id FROM posts WHERE id=%s", (repost_of,))
            if not cursor.fetchone():
                repost_of = None
                if post_type == "repost" and not caption:
                    delete_images(media_public_ids)
                    return jsonify({"success": False, "message": "Original post not found."}), 404

        cursor.execute(
            """
            INSERT INTO posts(
                user_id, image_url, public_id, caption, fit_type,
                media_urls, media_public_ids, post_type, repost_of
            )
            VALUES(%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                user_id,
                image_url,
                public_id,
                caption,
                fit_type,
                media_urls_json,
                media_public_ids_json,
                post_type,
                repost_of,
            ),
        )
        post_id = cursor.fetchone()[0]

        for tag in hashtags:
            cursor.execute(
                "SELECT id FROM post_hashtags WHERE post_id=%s AND tag=%s",
                (post_id, tag),
            )
            if not cursor.fetchone():
                cursor.execute(
                    "INSERT INTO post_hashtags(post_id, tag) VALUES(%s, %s)",
                    (post_id, tag),
                )

        for mentioned_username in mentions:
            cursor.execute(
                "SELECT id FROM users WHERE LOWER(username)=%s",
                (mentioned_username.lower(),),
            )
            row = cursor.fetchone()
            if row and row[0] != user_id:
                cursor.execute(
                    """
                    INSERT INTO notifications(receiver_id, sender_id, type, post_id, comment_text)
                    VALUES(%s, %s, %s, %s, %s)
                    """,
                    (row[0], user_id, "mention", post_id, caption[:200]),
                )

    return jsonify(
        {
            "success": True,
            "post_id": post_id,
            "post_type": post_type,
            "image_url": image_url,
            "media_urls": media_urls,
        }
    )


@posts_bp.route("/post/<int:post_id>")
def view_single_post(post_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return auth_redirect()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT {POST_SELECT_COLS}
            FROM posts
            JOIN users ON posts.user_id = users.id
            LEFT JOIN profiles ON profiles.user_id = users.id
            LEFT JOIN curators ON posts.curator_id = curators.id
            WHERE posts.id = %s
            """,
            (user_id, user_id, user_id, user_id, user_id, post_id),
        )
        posts = cursor.fetchall()

    if not posts:
        return render_spa("not_found.html", message="Post not found!", page_title="Not Found | Fortune"), 404

    return render_spa(
        "view_post.html",
        posts=posts,
        current_id=post_id,
        user_id=user_id,
        current_page="view_post",
        show_navbar=False,
        page_title="Post | Fortune",
    )


@posts_bp.route("/post/<int:post_id>/<int:owner_id>")
def view_post(post_id: int, owner_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return auth_redirect()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT {POST_SELECT_COLS}
            FROM posts
            JOIN users ON posts.user_id = users.id
            LEFT JOIN profiles ON profiles.user_id = users.id
            LEFT JOIN curators ON posts.curator_id = curators.id
            WHERE posts.user_id = %s
            ORDER BY (posts.id = %s) DESC, posts.id DESC
            LIMIT 20
            """,
            (user_id, user_id, user_id, user_id, user_id, owner_id, post_id),
        )
        posts = cursor.fetchall()

    return render_spa(
        "view_post.html",
        posts=posts,
        current_id=post_id,
        user_id=user_id,
        current_page="view_post",
        show_navbar=False,
        page_title="Post | Fortune",
    )


@posts_bp.route("/delete-post/<int:post_id>", methods=["POST"])
def delete_post(post_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"success": False, "redirect": "/login-page"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, user_id, public_id, media_public_ids FROM posts WHERE id=%s",
            (post_id,),
        )
        post = cursor.fetchone()

        if not post:
            return jsonify({"success": False, "error": "Post not found!"}), 404

        if post[1] != user_id:
            return jsonify({"success": False, "error": "Unauthorized!"}), 403

        public_ids_to_delete = []
        if post[2]:
            public_ids_to_delete.append(post[2])
        if post[3]:
            try:
                parsed = json.loads(post[3])
                if isinstance(parsed, list):
                    for pid in parsed:
                        if pid and pid not in public_ids_to_delete:
                            public_ids_to_delete.append(pid)
            except (ValueError, TypeError):
                pass

        cursor.execute(
            "DELETE FROM comment_likes WHERE comment_id IN (SELECT id FROM comments WHERE post_id=%s)",
            (post_id,),
        )
        cursor.execute("DELETE FROM comments WHERE post_id=%s", (post_id,))
        cursor.execute("DELETE FROM likes WHERE post_id=%s", (post_id,))
        cursor.execute("DELETE FROM bookmarks WHERE post_id=%s", (post_id,))
        cursor.execute("DELETE FROM reposts WHERE post_id=%s", (post_id,))
        cursor.execute("DELETE FROM post_hashtags WHERE post_id=%s", (post_id,))
        cursor.execute("DELETE FROM notifications WHERE post_id=%s", (post_id,))
        cursor.execute("DELETE FROM posts WHERE id=%s", (post_id,))

    delete_images(public_ids_to_delete)
    return jsonify({"success": True})


@posts_bp.route("/like/<int:post_id>", methods=["POST"])
def like_post(post_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM posts WHERE id=%s", (post_id,))
        post = cursor.fetchone()
        if not post:
            return jsonify({"error": "Post not found"}), 404

        post_owner = post[0]
        cursor.execute(
            "SELECT id FROM likes WHERE user_id=%s AND post_id=%s",
            (user_id, post_id),
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute(
                "DELETE FROM likes WHERE user_id=%s AND post_id=%s",
                (user_id, post_id),
            )
            liked = False
        else:
            cursor.execute(
                "INSERT INTO likes(user_id, post_id) VALUES(%s, %s)",
                (user_id, post_id),
            )
            if post_owner != user_id:
                cursor.execute(
                    """
                    SELECT id FROM notifications
                    WHERE receiver_id=%s AND sender_id=%s AND type='like' AND post_id=%s
                    """,
                    (post_owner, user_id, post_id),
                )
                if not cursor.fetchone():
                    cursor.execute(
                        """
                        INSERT INTO notifications(receiver_id, sender_id, type, post_id)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (post_owner, user_id, "like", post_id),
                    )
            liked = True

        cursor.execute("SELECT COUNT(*) FROM likes WHERE post_id=%s", (post_id,))
        count = cursor.fetchone()[0]

    return jsonify({"liked": liked, "likes": count})


@posts_bp.route("/bookmark/<int:post_id>", methods=["POST"])
def bookmark_post(post_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM posts WHERE id=%s", (post_id,))
        if not cursor.fetchone():
            return jsonify({"error": "Post not found"}), 404

        cursor.execute(
            "SELECT id FROM bookmarks WHERE user_id=%s AND post_id=%s",
            (user_id, post_id),
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute(
                "DELETE FROM bookmarks WHERE user_id=%s AND post_id=%s",
                (user_id, post_id),
            )
            bookmarked = False
        else:
            cursor.execute(
                "INSERT INTO bookmarks(user_id, post_id) VALUES(%s, %s)",
                (user_id, post_id),
            )
            bookmarked = True

        cursor.execute("SELECT COUNT(*) FROM bookmarks WHERE post_id=%s", (post_id,))
        count = cursor.fetchone()[0]

    return jsonify({"bookmarked": bookmarked, "bookmarks": count})


@posts_bp.route("/repost/<int:post_id>", methods=["POST"])
def repost_post(post_id: int):
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"error": "login required"}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM posts WHERE id=%s", (post_id,))
        post = cursor.fetchone()
        if not post:
            return jsonify({"error": "Post not found"}), 404

        post_owner = post[0]
        cursor.execute(
            "SELECT id FROM reposts WHERE user_id=%s AND post_id=%s",
            (user_id, post_id),
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute(
                "DELETE FROM reposts WHERE user_id=%s AND post_id=%s",
                (user_id, post_id),
            )
            reposted = False
        else:
            cursor.execute(
                "INSERT INTO reposts(user_id, post_id) VALUES(%s, %s)",
                (user_id, post_id),
            )
            if post_owner != user_id:
                cursor.execute(
                    """
                    SELECT id FROM notifications
                    WHERE receiver_id=%s AND sender_id=%s AND type='repost' AND post_id=%s
                    """,
                    (post_owner, user_id, post_id),
                )
                if not cursor.fetchone():
                    cursor.execute(
                        """
                        INSERT INTO notifications(receiver_id, sender_id, type, post_id)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (post_owner, user_id, "repost", post_id),
                    )
            reposted = True

        cursor.execute("SELECT COUNT(*) FROM reposts WHERE post_id=%s", (post_id,))
        count = cursor.fetchone()[0]

    return jsonify({"reposted": reposted, "reposts": count})
