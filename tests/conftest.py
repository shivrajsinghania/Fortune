import io
import pytest
from app import create_app


@pytest.fixture()
def app(tmp_path):
    upload_dir = tmp_path / "uploads"
    session_dir = tmp_path / "sessions"
    db_path = tmp_path / "test_fortune.db"

    flask_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "FORCE_SQLITE": True,
            "FORCE_LOCAL_UPLOADS": True,
            "SQLITE_PATH": str(db_path),
            "SESSION_FILE_DIR": str(session_dir),
            "UPLOAD_FOLDER": str(upload_dir),
        }
    )
    yield flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def signup_user(client, username="alice", email="alice@example.com", password="password123"):
    return client.post(
        "/submit",
        data={
            "email": email,
            "username": username,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=False,
    )


def make_image_file(filename="photo.png"):
    # Minimal valid 1x1 PNG header/bytes
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
        b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return (io.BytesIO(png_bytes), filename)
