from flask import Blueprint, jsonify, redirect, request
from app.db import get_connection
from app.services.media import delete_image, upload_image
from app.utils import POST_SELECT_COLS, auth_redirect, get_current_user, render_spa

profile_bp = Blueprint("profile", __name__)

_PROFILE_COLS = "id, user_id, name, bio, links, profile_pic, shape, public_id, fit_type"
_POST_COLS = "id, user_id, image_url, public_id, caption, fit_type, media_urls, post_type"


@profile_bp.route("/profile")
def profile():
    user_id, username = get_current_user()
    if not user_id:
        return auth_redirect()

    raw_tab = (request.args.get("tab") or "posts").strip().lower()
    active_tab = "saved" if raw_tab == "saved" else "posts"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT {_PROFILE_COLS} FROM profiles WHERE user_id=%s", (user_id,))
        user_profile_row = cursor.fetchone()

        cursor.execute(
            f"SELECT {_POST_COLS} FROM posts WHERE user_id=%s AND COALESCE(feed_mode, 'social') = 'social' ORDER BY id DESC",
            (user_id,),
        )
        posts = cursor.fetchall()
        post_count = len(posts)

        cursor.execute(
            f"""
            SELECT {POST_SELECT_COLS}
            FROM bookmarks
            JOIN posts ON bookmarks.post_id = posts.id
            JOIN users ON posts.user_id = users.id
            LEFT JOIN profiles ON profiles.user_id = users.id
            LEFT JOIN curators ON posts.curator_id = curators.id
            WHERE bookmarks.user_id = %s
            ORDER BY bookmarks.id DESC
            """,
            (user_id, user_id, user_id, user_id, user_id, user_id),
        )
        saved_posts = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM follows WHERE following_id=%s),
                (SELECT COUNT(*) FROM follows WHERE follower_id=%s)
            """,
            (user_id, user_id),
        )
        counts = cursor.fetchone()
        followers_count = counts[0] if counts else 0
        following_count = counts[1] if counts else 0

    return render_spa(
        "profile.html",
        profile=user_profile_row,
        posts=posts,
        saved_posts=saved_posts,
        active_tab=active_tab,
        post_count=post_count,
        followers_count=followers_count,
        following_count=following_count,
        current_page="profile",
        show_navbar=True,
        username=username,
        user_id=user_id,
        page_title=f"@{username} | Fortune",
    )


@profile_bp.route("/profile/update", methods=["POST"])
def update_profile():
    user_id, _ = get_current_user()
    if not user_id:
        return jsonify({"success": False, "redirect": "/login-page"}), 401

    file = request.files.get("profile_pic")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT {_PROFILE_COLS} FROM profiles WHERE user_id=%s", (user_id,))
        existing = cursor.fetchone()

    image_url = None
    public_id = None
    if file and file.filename:
        try:
            image_url, public_id = upload_image(file)
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400
        if existing and existing[7]:
            delete_image(existing[7])

    if existing:
        name = request.form["name"].strip() if "name" in request.form else (existing[2] or "")
        bio = request.form["bio"].strip() if "bio" in request.form else (existing[3] or "")
        links = request.form["links"].strip() if "links" in request.form else (existing[4] or "")
        shape = request.form.get("shape") or existing[6] or "circle"
        fit_type = request.form.get("fit_type") or existing[8] or "cover"
        profile_pic = image_url if image_url else (existing[5] or "/static/default.png")
        final_public_id = public_id if image_url else existing[7]
    else:
        name = (request.form.get("name") or "").strip()
        bio = (request.form.get("bio") or "").strip()
        links = (request.form.get("links") or "").strip()
        shape = request.form.get("shape") or "circle"
        fit_type = request.form.get("fit_type") or "cover"
        profile_pic = image_url if image_url else "/static/default.png"
        final_public_id = public_id

    if shape not in ("circle", "square"):
        shape = "circle"
    if fit_type not in ("cover", "contain"):
        fit_type = "cover"

    with get_connection() as conn:
        cursor = conn.cursor()
        if existing:
            cursor.execute(
                """
                UPDATE profiles
                SET name=%s, bio=%s, links=%s, profile_pic=%s, shape=%s, public_id=%s, fit_type=%s
                WHERE user_id=%s
                """,
                (name, bio, links, profile_pic, shape, final_public_id, fit_type, user_id),
            )
        else:
            cursor.execute(
                """
                INSERT INTO profiles(user_id, name, bio, links, profile_pic, shape, public_id, fit_type)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (user_id, name, bio, links, profile_pic, shape, final_public_id, fit_type),
            )

    return jsonify(
        {
            "success": True,
            "name": name,
            "bio": bio,
            "links": links,
            "profile_pic": profile_pic,
            "shape": shape,
            "fit_type": fit_type,
        }
    )


@profile_bp.route("/user/<username>")
def user_profile(username: str):
    current_user_id, current_username = get_current_user()
    if not current_user_id:
        return auth_redirect()

    if username == current_username:
        return redirect("/profile")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username FROM users WHERE username=%s", (username,))
        user = cursor.fetchone()
        if not user:
            return render_spa("not_found.html", message="User not found!", page_title="Not Found | Fortune"), 404

        target_user_id = user[0]

        if current_user_id != target_user_id:
            cursor.execute(
                "INSERT INTO profile_views(profile_user_id, viewer_id) VALUES(%s, %s)",
                (target_user_id, current_user_id),
            )

        cursor.execute(f"SELECT {_PROFILE_COLS} FROM profiles WHERE user_id=%s", (target_user_id,))
        target_profile = cursor.fetchone()

        cursor.execute(
            f"SELECT {_POST_COLS} FROM posts WHERE user_id=%s AND COALESCE(feed_mode, 'social') = 'social' ORDER BY id DESC",
            (target_user_id,),
        )
        posts = cursor.fetchall()
        post_count = len(posts)

        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM follows WHERE following_id=%s),
                (SELECT COUNT(*) FROM follows WHERE follower_id=%s),
                EXISTS(SELECT 1 FROM follows WHERE follower_id=%s AND following_id=%s),
                EXISTS(SELECT 1 FROM follows WHERE follower_id=%s AND following_id=%s)
            """,
            (target_user_id, target_user_id, current_user_id, target_user_id, target_user_id, current_user_id),
        )
        stats = cursor.fetchone()
        followers_count = stats[0]
        following_count = stats[1]
        is_following = bool(stats[2])
        follows_me = bool(stats[3])

    return render_spa(
        "user_profile.html",
        profile=target_profile,
        posts=posts,
        profile_username=username,
        username=current_username,
        user_id=target_user_id,
        session_user_id=current_user_id,
        post_count=post_count,
        is_owner=False,
        followers_count=followers_count,
        following_count=following_count,
        is_following=is_following,
        follows_me=follows_me,
        current_page="user_profile",
        page_title=f"@{username} | Fortune",
    )
