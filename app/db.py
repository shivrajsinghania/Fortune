import logging
import os
import re
import sqlite3
import psycopg2
from psycopg2.pool import ThreadedConnectionPool
from flask import current_app

logger = logging.getLogger(__name__)

_RETURNING_RE = re.compile(r"\s+RETURNING\s+id\s*;?\s*$", re.IGNORECASE)


class DBCursor:
    """Unified cursor wrapper supporting both PostgreSQL (%s) and SQLite (?) queries."""

    def __init__(self, raw_cursor, backend: str):
        self._cursor = raw_cursor
        self._backend = backend
        self._returning_id = None

    def execute(self, query: str, params=None):
        self._returning_id = None
        sql = query
        is_returning_id = False

        if self._backend == "sqlite":
            sql = sql.replace("%s", "?")
            if _RETURNING_RE.search(sql):
                sql = _RETURNING_RE.sub("", sql)
                is_returning_id = True

        if params is None:
            self._cursor.execute(sql)
        else:
            self._cursor.execute(sql, params)

        if is_returning_id:
            self._returning_id = self._cursor.lastrowid

        return self

    def fetchone(self):
        if self._returning_id is not None:
            row = (self._returning_id,)
            self._returning_id = None
            return row
        return self._cursor.fetchone()

    def fetchall(self):
        if self._returning_id is not None:
            rows = [(self._returning_id,)]
            self._returning_id = None
            return rows
        return self._cursor.fetchall()

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def close(self):
        self._cursor.close()


class DBConnection:
    """Context-managed database connection backed by a Postgres pool or SQLite."""

    def __init__(self, raw_conn, backend: str, pool=None):
        self._conn = raw_conn
        self.backend = backend
        self._pool = pool

    def cursor(self) -> DBCursor:
        return DBCursor(self._conn.cursor(), self.backend)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if self._pool is not None:
            self._pool.putconn(self._conn, close=bool(self._conn.closed))
        else:
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        broken = False
        try:
            if exc_type is not None:
                self._conn.rollback()
            else:
                self._conn.commit()
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            broken = True
        finally:
            if self._pool is not None:
                self._pool.putconn(self._conn, close=broken or bool(self._conn.closed))
            else:
                self._conn.close()
        return False


def _create_pg_pool(database_url: str, is_vercel: bool = False) -> ThreadedConnectionPool:
    return ThreadedConnectionPool(
        minconn=1,
        maxconn=2 if is_vercel else 10,
        dsn=database_url,
        connect_timeout=5,
        keepalives=1,
        keepalives_idle=30,
        keepalives_interval=10,
        keepalives_count=5,
    )


def _detect_backend(app) -> str:
    """Choose PostgreSQL pool when configured & reachable, otherwise fall back to SQLite."""
    if app.config.get("FORCE_SQLITE") or not app.config.get("DATABASE_URL"):
        return "sqlite"

    is_vercel = bool(os.environ.get("VERCEL") or app.config.get("IS_VERCEL"))
    try:
        pool = _create_pg_pool(app.config["DATABASE_URL"], is_vercel=is_vercel)
        conn = pool.getconn()
        pool.putconn(conn)
        app.extensions["pg_pool"] = pool
        return "postgres"
    except Exception as exc:
        logger.warning("PostgreSQL unreachable (%s); falling back to SQLite.", exc)
        return "sqlite"


def get_connection(app=None) -> DBConnection:
    """Open a DBConnection using the initialized backend (pooled for PostgreSQL)."""
    target_app = app or current_app
    backend = target_app.extensions.get("db_backend", "sqlite")

    if backend == "postgres":
        pool = target_app.extensions.get("pg_pool")
        if pool is None:
            is_vercel = bool(os.environ.get("VERCEL") or target_app.config.get("IS_VERCEL"))
            pool = _create_pg_pool(target_app.config["DATABASE_URL"], is_vercel=is_vercel)
            target_app.extensions["pg_pool"] = pool

        raw_conn = pool.getconn()
        # Reconnect transparently if the remote server closed an idle pooled socket
        if raw_conn.closed:
            pool.putconn(raw_conn, close=True)
            raw_conn = pool.getconn()

        return DBConnection(raw_conn, "postgres", pool=pool)

    sqlite_path = target_app.config["SQLITE_PATH"]
    parent = os.path.dirname(os.path.abspath(sqlite_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    raw_conn = sqlite3.connect(sqlite_path, check_same_thread=False)
    raw_conn.execute("PRAGMA foreign_keys = OFF")
    return DBConnection(raw_conn, "sqlite")


def _sqlite_has_column(cursor: DBCursor, table: str, column: str) -> bool:
    cursor.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cursor.fetchall())


def _ensure_column(
    cursor: DBCursor,
    backend: str,
    table: str,
    column: str,
    pg_def: str,
    sqlite_def: str | None = None,
    backfill_timestamp: bool = False,
) -> None:
    if backend == "postgres":
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {pg_def}")
    elif not _sqlite_has_column(cursor, table, column):
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sqlite_def or pg_def}")
        if backfill_timestamp:
            cursor.execute(f"UPDATE {table} SET {column} = CURRENT_TIMESTAMP WHERE {column} IS NULL")


def init_db(app):
    """Detect active DB backend and initialize all required tables safely."""
    backend = _detect_backend(app)
    app.extensions["db_backend"] = backend
    is_vercel = bool(os.environ.get("VERCEL") or app.config.get("IS_VERCEL"))

    pk_col = "SERIAL PRIMARY KEY" if backend == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"

    with get_connection(app) as conn:
        cursor = conn.cursor()

        # Skip redundant DDL statements on serverless cold starts once tables exist
        if backend == "postgres" and is_vercel:
            cursor.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'drop_runs'"
            )
            if cursor.fetchone():
                return

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS users(
            id {pk_col},
            email TEXT,
            username TEXT UNIQUE,
            password TEXT
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS profiles(
            id {pk_col},
            user_id INTEGER UNIQUE,
            name TEXT,
            bio TEXT,
            links TEXT,
            profile_pic TEXT,
            shape TEXT,
            public_id TEXT
        )
        """)
        _ensure_column(cursor, backend, "profiles", "fit_type", "TEXT DEFAULT 'cover'")

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS posts(
            id {pk_col},
            user_id INTEGER,
            image_url TEXT,
            public_id TEXT,
            caption TEXT,
            fit_type TEXT DEFAULT 'cover',
            media_urls TEXT,
            media_public_ids TEXT,
            post_type TEXT DEFAULT 'image',
            repost_of INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        _ensure_column(cursor, backend, "posts", "fit_type", "TEXT DEFAULT 'cover'")
        _ensure_column(cursor, backend, "posts", "media_urls", "TEXT")
        _ensure_column(cursor, backend, "posts", "media_public_ids", "TEXT")
        _ensure_column(cursor, backend, "posts", "post_type", "TEXT DEFAULT 'image'")
        _ensure_column(cursor, backend, "posts", "repost_of", "INTEGER")
        _ensure_column(cursor, backend, "posts", "feed_mode", "TEXT DEFAULT 'social'")
        _ensure_column(cursor, backend, "posts", "curator_id", "INTEGER")
        _ensure_column(cursor, backend, "posts", "source_url", "TEXT")
        _ensure_column(cursor, backend, "posts", "embed_url", "TEXT")
        _ensure_column(cursor, backend, "posts", "key_takeaway", "TEXT")
        _ensure_column(cursor, backend, "posts", "source_label", "TEXT")
        _ensure_column(cursor, backend, "posts", "source_hash", "TEXT")
        _ensure_column(
            cursor,
            backend,
            "posts",
            "created_at",
            "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            sqlite_def="TIMESTAMP",
            backfill_timestamp=True,
        )

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS likes(
            id {pk_col},
            user_id INTEGER,
            post_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, post_id)
        )
        """)
        _ensure_column(
            cursor,
            backend,
            "likes",
            "created_at",
            "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            sqlite_def="TIMESTAMP",
            backfill_timestamp=True,
        )

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS comments(
            id {pk_col},
            user_id INTEGER,
            post_id INTEGER,
            text TEXT,
            parent_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        _ensure_column(cursor, backend, "comments", "parent_id", "INTEGER")
        _ensure_column(
            cursor,
            backend,
            "comments",
            "created_at",
            "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            sqlite_def="TIMESTAMP",
            backfill_timestamp=True,
        )

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS messages(
            id {pk_col},
            sender_id INTEGER,
            receiver_id INTEGER,
            message TEXT,
            is_read INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        _ensure_column(cursor, backend, "messages", "is_read", "INTEGER DEFAULT 0")

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS comment_likes(
            id {pk_col},
            user_id INTEGER,
            comment_id INTEGER,
            UNIQUE(user_id, comment_id)
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS follows(
            id {pk_col},
            follower_id INTEGER,
            following_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(follower_id, following_id)
        )
        """)
        _ensure_column(
            cursor,
            backend,
            "follows",
            "created_at",
            "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            sqlite_def="TIMESTAMP",
            backfill_timestamp=True,
        )

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS notifications(
            id {pk_col},
            receiver_id INTEGER NOT NULL,
            sender_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            post_id INTEGER,
            is_read INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            comment_text TEXT
        )
        """)
        _ensure_column(cursor, backend, "notifications", "is_read", "INTEGER DEFAULT 0")
        _ensure_column(cursor, backend, "notifications", "comment_text", "TEXT")
        _ensure_column(
            cursor,
            backend,
            "notifications",
            "created_at",
            "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            sqlite_def="TIMESTAMP",
            backfill_timestamp=True,
        )

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS bookmarks(
            id {pk_col},
            user_id INTEGER NOT NULL,
            post_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, post_id)
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS reposts(
            id {pk_col},
            user_id INTEGER NOT NULL,
            post_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, post_id)
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS post_hashtags(
            id {pk_col},
            post_id INTEGER NOT NULL,
            tag TEXT NOT NULL,
            UNIQUE(post_id, tag)
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS profile_views(
            id {pk_col},
            profile_user_id INTEGER NOT NULL,
            viewer_id INTEGER NOT NULL,
            viewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS curators(
            id {pk_col},
            user_id INTEGER NOT NULL,
            handle TEXT NOT NULL,
            display_name TEXT NOT NULL,
            avatar_emoji TEXT DEFAULT '⚡',
            vibe_prompt TEXT,
            mode TEXT DEFAULT 'signal',
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, handle)
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS curator_sources(
            id {pk_col},
            curator_id INTEGER NOT NULL,
            source_type TEXT NOT NULL,
            source_url TEXT NOT NULL,
            resolved_url TEXT,
            label TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS blocked_sources(
            id {pk_col},
            user_id INTEGER NOT NULL,
            pattern TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, pattern)
        )
        """)

        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS drop_runs(
            id {pk_col},
            user_id INTEGER NOT NULL,
            triggered_by TEXT DEFAULT 'manual',
            items_fetched INTEGER DEFAULT 0,
            items_blocked_safety INTEGER DEFAULT 0,
            items_published INTEGER DEFAULT 0,
            ai_calls_used INTEGER DEFAULT 0,
            status TEXT DEFAULT 'ok',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # Performance indexes for fast feed, notifications, chat, and profile queries
        for idx_sql in (
            "CREATE INDEX IF NOT EXISTS idx_posts_user_id_id ON posts(user_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_posts_feed_mode ON posts(feed_mode, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_posts_source_hash ON posts(user_id, source_hash)",
            "CREATE INDEX IF NOT EXISTS idx_likes_post_user ON likes(post_id, user_id)",
            "CREATE INDEX IF NOT EXISTS idx_comments_post_id ON comments(post_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_follows_pair ON follows(follower_id, following_id)",
            "CREATE INDEX IF NOT EXISTS idx_notifications_rx ON notifications(receiver_id, is_read, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_messages_pair ON messages(sender_id, receiver_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_bookmarks_user_post ON bookmarks(user_id, post_id)",
            "CREATE INDEX IF NOT EXISTS idx_reposts_post_user ON reposts(post_id, user_id)",
            "CREATE INDEX IF NOT EXISTS idx_hashtags_tag_post ON post_hashtags(tag, post_id)",
            "CREATE INDEX IF NOT EXISTS idx_curators_user ON curators(user_id, is_active)",
            "CREATE INDEX IF NOT EXISTS idx_curator_sources_curator ON curator_sources(curator_id, is_active)",
            "CREATE INDEX IF NOT EXISTS idx_blocked_sources_user ON blocked_sources(user_id)",
            "CREATE INDEX IF NOT EXISTS idx_drop_runs_user ON drop_runs(user_id, id DESC)",
        ):
            cursor.execute(idx_sql)
