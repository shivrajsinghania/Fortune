import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    """Application configuration with safe local development defaults."""

    IS_VERCEL = bool(os.environ.get("VERCEL"))
    BASE_DIR = BASE_DIR
    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-fortune-secret-key-change-in-prod"
    DATABASE_URL = os.environ.get("DATABASE_URL")
    SQLITE_PATH = os.environ.get("SQLITE_PATH") or (
        "/tmp/fortune.db" if IS_VERCEL else os.path.join(BASE_DIR, "fortune.db")
    )
    FORCE_SQLITE = os.environ.get("FORCE_SQLITE", "").lower() in ("1", "true", "yes")

    SESSION_TYPE = None if IS_VERCEL else "filesystem"
    SESSION_FILE_DIR = os.path.join(BASE_DIR, ".flask_session")
    SESSION_PERMANENT = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_VERCEL

    UPLOAD_FOLDER = "/tmp/uploads" if IS_VERCEL else os.path.join(BASE_DIR, "static", "uploads")
    FORCE_LOCAL_UPLOADS = os.environ.get("FORCE_LOCAL_UPLOADS", "").lower() in ("1", "true", "yes")

    CLOUD_NAME = os.environ.get("CLOUD_NAME")
    API_KEY = os.environ.get("API_KEY")
    API_SECRET = os.environ.get("API_SECRET")

    GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
    CRON_SECRET = os.environ.get("CRON_SECRET")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    GROQ_MODEL = os.environ.get("GROQ_MODEL") or "openai/gpt-oss-20b"

    SOCKETIO_ASYNC_MODE = os.environ.get("SOCKETIO_ASYNC_MODE") or "threading"
    TESTING = False
