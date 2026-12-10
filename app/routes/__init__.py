from app.routes.auth import auth_bp
from app.routes.feed import feed_bp
from app.routes.posts import posts_bp
from app.routes.comments import comments_bp
from app.routes.profile import profile_bp
from app.routes.network import network_bp
from app.routes.chat import chat_bp
from app.routes.notifications import notifications_bp
from app.routes.growth import growth_bp
from app.routes.curators import curators_bp


def register_blueprints(app):
    """Register all domain Blueprints on the Flask app."""
    for bp in (
        auth_bp,
        feed_bp,
        posts_bp,
        comments_bp,
        profile_bp,
        network_bp,
        chat_bp,
        notifications_bp,
        growth_bp,
        curators_bp,
    ):
        app.register_blueprint(bp)
