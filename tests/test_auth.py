from tests.conftest import signup_user


def test_welcome_and_auth_pages(client):
    assert client.get("/").status_code == 200
    assert client.get("/signup").status_code == 200
    assert client.get("/login-page").status_code == 200


def test_signup_validation_and_duplicate(client):
    # Invalid email
    res = client.post(
        "/submit",
        data={"email": "bad", "username": "u1", "password": "password123", "confirm_password": "password123"},
    )
    assert res.status_code == 200
    assert b"valid email" in res.data

    # Password mismatch
    res = client.post(
        "/submit",
        data={"email": "u1@example.com", "username": "u1", "password": "password123", "confirm_password": "other"},
    )
    assert b"do not match" in res.data

    # Valid signup
    res = signup_user(client, username="alice", email="alice@example.com")
    assert res.status_code == 302
    assert res.headers["Location"].endswith("/feed")

    # Duplicate username
    client.post("/logout")
    res = signup_user(client, username="alice", email="alice2@example.com")
    assert res.status_code == 200
    assert b"Username already exists" in res.data


def test_login_logout_and_check_session(client):
    signup_user(client, username="bob", email="bob@example.com", password="secret123")

    res = client.get("/check-session")
    assert res.get_json()["logged_in"] is True

    client.post("/logout")
    res = client.get("/check-session")
    assert res.get_json()["logged_in"] is False

    # Bad password
    res = client.post("/login", data={"username": "bob", "password": "wrong"})
    assert res.status_code == 302
    assert res.headers["Location"].endswith("/login-page")

    # Valid login
    res = client.post("/login", data={"username": "bob", "password": "secret123"})
    assert res.status_code == 302
    assert res.headers["Location"].endswith("/feed")
    assert client.get("/check-session").get_json()["logged_in"] is True
