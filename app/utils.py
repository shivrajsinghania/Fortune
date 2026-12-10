import re
from flask import g, jsonify, make_response, redirect, render_template, request, session
from app.db import get_connection

_HASHTAG_RE = re.compile(r"(?:^|[\s(>])#([A-Za-z0-9_]{1,50})")
_MENTION_RE = re.compile(r"(?:^|[\s(>])@([A-Za-z0-9_]{1,30})")

POST_SELECT_COLS = """
    posts.id,
    posts.user_id,
    posts.image_url,
    posts.public_id,
    posts.caption,
    posts.fit_type,
    users.username,
    profiles.profile_pic,
    EXISTS(
        SELECT 1 FROM likes
        WHERE likes.post_id = posts.id AND likes.user_id = %s
    ) AS liked_by_user,
    (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id) AS like_count,
    (SELECT COUNT(*) FROM comments WHERE comments.post_id = posts.id) AS comment_count,
    EXISTS(
        SELECT 1 FROM follows
        WHERE follows.follower_id = %s AND follows.following_id = users.id
    ) AS is_following,
    EXISTS(
        SELECT 1 FROM follows
        WHERE follows.follower_id = users.id AND follows.following_id = %s
    ) AS follows_me,
    posts.media_urls,
    posts.post_type,
    posts.repost_of,
    EXISTS(
        SELECT 1 FROM bookmarks
        WHERE bookmarks.post_id = posts.id AND bookmarks.user_id = %s
    ) AS bookmarked_by_user,
    EXISTS(
        SELECT 1 FROM reposts
        WHERE reposts.post_id = posts.id AND reposts.user_id = %s
    ) AS reposted_by_user,
    (SELECT COUNT(*) FROM reposts WHERE reposts.post_id = posts.id) AS repost_count,
    posts.created_at,
    posts.feed_mode,
    posts.curator_id,
    posts.source_url,
    posts.embed_url,
    posts.key_takeaway,
    posts.source_label,
    posts.source_hash,
    curators.handle,
    curators.display_name,
    curators.avatar_emoji
"""


def extract_hashtags(text: str | None) -> list[str]:
    """Return unique lowercase hashtags found in text."""
    if not text:
        return []
    seen = set()
    tags = []
    for match in _HASHTAG_RE.findall(text):
        tag = match.lower()
        if tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags


def extract_mentions(text: str | None) -> list[str]:
    """Return unique @mentioned usernames found in text."""
    if not text:
        return []
    seen = set()
    mentions = []
    for match in _MENTION_RE.findall(text):
        lower = match.lower()
        if lower not in seen:
            seen.add(lower)
            mentions.append(match)
    return mentions


def is_partial_request() -> bool:
    return request.headers.get("X-Partial") == "true"


def auth_redirect():
    """Return 401 JSON redirect for SPA partial/API requests, or 302 redirect for full loads."""
    if is_partial_request():
        return jsonify({"success": False, "redirect": "/login-page"}), 401
    return redirect("/login-page")


def get_current_user():
    """Return (user_id, username) for the logged-in user, cached per-request on flask.g."""
    if hasattr(g, "_current_user"):
        return g._current_user

    username = session.get("user")
    if not username:
        g._current_user = (None, None)
        return g._current_user

    cached_id = session.get("user_id")
    if cached_id:
        try:
            g._current_user = (int(cached_id), username)
            return g._current_user
        except (TypeError, ValueError):
            pass

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username FROM users WHERE username=%s", (username,))
        user = cursor.fetchone()

    if not user:
        session.clear()
        g._current_user = (None, None)
        return g._current_user

    session["user_id"] = user[0]
    g._current_user = (user[0], user[1])
    return g._current_user


def render_spa(template_name: str, **context):
    """Render full page on normal requests or HTML fragment when X-Partial: true is sent."""
    is_partial = is_partial_request()
    context.setdefault("show_navbar", True)
    context.setdefault("show_bottom_nav", True)
    context.setdefault("page_title", "Fortune")
    context.setdefault("current_page", "")
    context["is_partial"] = is_partial

    html = render_template(template_name, **context)
    resp = make_response(html)
    resp.headers["Vary"] = "X-Partial"
    return resp
