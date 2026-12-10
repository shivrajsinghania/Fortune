import gzip
import json
import os
import re
from cachelib.file import FileSystemCache
from flask import Flask, jsonify, render_template, request, send_from_directory, session
from flask_session import Session
from flask_socketio import SocketIO
from markupsafe import Markup, escape

from app.config import BASE_DIR, Config
from app.db import get_connection, init_db
from app.routes import register_blueprints
from app.routes.chat import register_socket_handlers
from app.utils import get_current_user, is_partial_request

socketio = SocketIO()

_MENTION_LINK_RE = re.compile(r"(^|[\s(>])@([A-Za-z0-9_]{1,30})")
_HASHTAG_LINK_RE = re.compile(r"(^|[\s(>])#([A-Za-z0-9_]{1,50})")


def linkify_caption_filter(text):
    """Escape HTML and convert @mentions and #hashtags into clickable links."""
    if not text:
        return Markup("")
    escaped = str(escape(text))
    escaped = _MENTION_LINK_RE.sub(
        r'\1<a href="/user/\2" class="mention-link">@\2</a>',
        escaped,
    )
    escaped = _HASHTAG_LINK_RE.sub(
        lambda m: f'{m.group(1)}<a href="/feed?tag={m.group(2).lower()}" class="hashtag-link">#{m.group(2)}</a>',
        escaped,
    )
    return Markup(escaped)


def media_list_filter(media_urls, image_url=None):
    """Parse JSON media_urls list or fall back to [image_url] if non-empty."""
    if isinstance(media_urls, list):
        urls = [u for u in media_urls if u]
        if urls:
            return urls
    elif isinstance(media_urls, str) and media_urls.strip():
        try:
            parsed = json.loads(media_urls)
            if isinstance(parsed, list):
                urls = [u for u in parsed if u]
                if urls:
                    return urls
        except (ValueError, TypeError):
            pass
    if image_url:
        return [image_url]
    return []


def create_app(test_config=None):
    """Application factory for Fortune."""
    app = Flask(
        __name__,
        template_folder=os.path.join(BASE_DIR, "templates"),
        static_folder=os.path.join(BASE_DIR, "static"),
    )
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    is_vercel = bool(os.environ.get("VERCEL") or app.config.get("IS_VERCEL"))
    app.config["IS_VERCEL"] = is_vercel
    if is_vercel:
        app.config["SESSION_TYPE"] = None
        app.config["SESSION_COOKIE_HTTPONLY"] = True
        app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
        app.config["SESSION_COOKIE_SECURE"] = True
        if app.config.get("UPLOAD_FOLDER", "").startswith(BASE_DIR):
            app.config["UPLOAD_FOLDER"] = "/tmp/uploads"

    if not is_vercel and app.config.get("SESSION_TYPE") == "filesystem":
        os.makedirs(app.config["SESSION_FILE_DIR"], exist_ok=True)
        app.config["SESSION_TYPE"] = "cachelib"
        app.config["SESSION_CACHELIB"] = FileSystemCache(app.config["SESSION_FILE_DIR"])
        Session(app)

    try:
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    except OSError:
        pass

    socketio.init_app(
        app,
        cors_allowed_origins="*",
        async_mode=app.config.get("SOCKETIO_ASYNC_MODE", "threading"),
    )

    init_db(app)
    register_blueprints(app)
    register_socket_handlers(socketio)

    app.jinja_env.filters["linkify_caption"] = linkify_caption_filter
    app.jinja_env.filters["media_list"] = media_list_filter

    @app.route("/static/uploads/<path:filename>")
    def serve_upload(filename):
        return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

    @app.context_processor
    def inject_user_profile():
        user_id, _ = get_current_user()
        realtime_mode = "polling" if app.config.get("IS_VERCEL") else "socketio"
        if not user_id:
            return {
                "navbar_profile_pic": "/static/default.png",
                "current_user_id": None,
                "unread_notifications": 0,
                "unread_messages": 0,
                "realtime_mode": realtime_mode,
            }

        # Partial SPA fragment requests already have the shell & badges mounted
        if is_partial_request():
            return {
                "navbar_profile_pic": session.get("profile_pic") or "/static/default.png",
                "current_user_id": user_id,
                "unread_notifications": 0,
                "unread_messages": 0,
                "realtime_mode": realtime_mode,
            }

        with get_connection(app) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT
                    (SELECT profile_pic FROM profiles WHERE user_id=%s),
                    (SELECT COUNT(*) FROM notifications WHERE receiver_id=%s AND COALESCE(is_read, 0)=0),
                    (SELECT COUNT(*) FROM messages WHERE receiver_id=%s AND COALESCE(is_read, 0)=0)
                """,
                (user_id, user_id, user_id),
            )
            row = cursor.fetchone()

        pic = row[0] if (row and row[0]) else "/static/default.png"
        session["profile_pic"] = pic
        unread_notifications = int(row[1]) if (row and row[1] is not None) else 0
        unread_messages = int(row[2]) if (row and row[2] is not None) else 0
        return {
            "navbar_profile_pic": pic,
            "current_user_id": user_id,
            "unread_notifications": unread_notifications,
            "unread_messages": unread_messages,
            "realtime_mode": realtime_mode,
        }

    @app.after_request
    def optimize_response(response):
        # Keep static assets cacheable while preventing stale HTML/JSON responses
        if request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "public, max-age=86400")
        else:
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"

        # Lightweight gzip compression for slow/mobile connections
        if (
            response.status_code < 300
            and not response.direct_passthrough
            and "Content-Encoding" not in response.headers
            and "gzip" in request.headers.get("Accept-Encoding", "").lower()
        ):
            mimetype = response.mimetype or ""
            if mimetype.startswith("text/") or mimetype in ("application/json", "application/javascript"):
                body = response.get_data()
                if len(body) > 512:
                    compressed = gzip.compress(body, compresslevel=5)
                    if len(compressed) < len(body):
                        response.set_data(compressed)
                        response.headers["Content-Encoding"] = "gzip"
                        response.headers["Content-Length"] = str(len(compressed))
                        vary = response.headers.get("Vary")
                        if vary:
                            if "Accept-Encoding" not in vary:
                                response.headers["Vary"] = f"{vary}, Accept-Encoding"
                        else:
                            response.headers["Vary"] = "Accept-Encoding"
        return response

    @app.errorhandler(404)
    def handle_404(err):
        if request.accept_mimetypes.best == "application/json" and not is_partial_request():
            return jsonify({"error": "Not found"}), 404
        return (
            render_template(
                "not_found.html",
                message="Page not found.",
                page_title="Not Found | Fortune",
                is_partial=is_partial_request(),
                show_navbar=bool(get_current_user()[0]),
                show_bottom_nav=bool(get_current_user()[0]),
                current_page="",
            ),
            404,
        )

    @app.errorhandler(500)
    def handle_500(err):
        app.logger.exception("Unhandled 500 error: %s", err)
        if request.accept_mimetypes.best == "application/json" and not is_partial_request():
            return jsonify({"error": "Internal server error"}), 500
        return (
            render_template(
                "not_found.html",
                message="Something went wrong on our side.",
                page_title="Error | Fortune",
                is_partial=is_partial_request(),
                show_navbar=bool(get_current_user()[0]),
                show_bottom_nav=bool(get_current_user()[0]),
                current_page="",
            ),
            500,
        )

    return app


_default_app = None


def __getattr__(name):
    global _default_app
    if name == "app":
        if _default_app is None:
            _default_app = create_app()
        return _default_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
