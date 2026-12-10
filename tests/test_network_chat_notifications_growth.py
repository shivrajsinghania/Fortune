from app import socketio
from tests.conftest import make_image_file, signup_user


def test_network_chat_notifications_and_growth(app, client):
    signup_user(client, username="alice")
    with client.session_transaction() as sess:
        alice_id = sess["user_id"]

    post_id = client.post(
        "/create-post",
        data={"caption": "Growth test", "image": make_image_file("g.png")},
        content_type="multipart/form-data",
    ).get_json()["post_id"]

    client2 = app.test_client()
    signup_user(client2, username="bob", email="bob@example.com")
    with client2.session_transaction() as sess:
        bob_id = sess["user_id"]

    # Bob follows Alice, likes & comments on Alice's post
    client2.post(f"/follow/{alice_id}")
    client2.post(f"/like/{post_id}")
    client2.post(f"/add-comment/{post_id}", json={"text": "Awesome!"})

    # Network lists Bob for Alice
    net_res = client.get("/network")
    assert net_res.status_code == 200
    assert b"bob" in net_res.data

    # Notifications page & data work without 500
    notif_page = client.get("/notifications")
    assert notif_page.status_code == 200

    notif_data = client.get("/notifications-data").get_json()
    types = {item[2] for item in notif_data}
    assert types == {"follow", "like", "comment"}

    # Growth page renders real counts
    growth_res = client.get("/growth")
    assert growth_res.status_code == 200
    assert b"Welcome back, alice" in growth_res.data

    # Chat page works and unknown user returns 404 cleanly (previously crashed)
    assert client.get(f"/chat/{bob_id}").status_code == 200
    assert client.get("/chat/99999").status_code == 404

    # HTTP send-message & get-messages
    msg_res = client.post("/send-message", json={"receiver_id": bob_id, "message": "Hi Bob!"})
    assert msg_res.status_code == 200
    assert msg_res.get_json()["success"] is True

    msgs = client2.get(f"/get-messages/{alice_id}").get_json()
    assert len(msgs) == 1
    assert msgs[0][1] == "Hi Bob!"

    # Socket.IO send_message event
    sio_client = socketio.test_client(app, flask_test_client=client)
    sio_client.emit("send_message", {"sender_id": alice_id, "receiver_id": bob_id, "message": "Via socket"})
    received = sio_client.get_received()
    assert any(pkt["name"] == "receive_message" and pkt["args"][0]["message"] == "Via socket" for pkt in received)
    sio_client.disconnect()

    # Serverless polling chat endpoints (/chat/<user_id>/send & /chat/<user_id>/messages?after_id=)
    poll_send = client.post(f"/chat/{bob_id}/send", json={"message": "Polling hello"})
    assert poll_send.status_code == 200
    poll_data = poll_send.get_json()
    assert poll_data["success"] is True
    sent_id = poll_data["message_id"]

    polled = client2.get(f"/chat/{alice_id}/messages?after_id={sent_id - 1}").get_json()
    assert len(polled["messages"]) == 1
    assert polled["messages"][0]["message"] == "Polling hello"
    assert polled["messages"][0]["id"] == sent_id

    polled_after = client2.get(f"/chat/{alice_id}/messages?after_id={sent_id}").get_json()
    assert polled_after["messages"] == []


def test_vercel_serverless_mode(tmp_path, monkeypatch):
    from app import create_app

    monkeypatch.setenv("VERCEL", "1")
    v_app = create_app(
        {
            "TESTING": True,
            "FORCE_SQLITE": True,
            "SQLITE_PATH": str(tmp_path / "vercel_test.db"),
            "FORCE_LOCAL_UPLOADS": True,
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )
    assert v_app.config["IS_VERCEL"] is True
    assert v_app.config["SESSION_TYPE"] is None
    assert v_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert v_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert v_app.config["SESSION_COOKIE_SECURE"] is True

    # Verify polling mode is injected into HTML and socket.io CDN script is omitted
    v_client = v_app.test_client()
    signup_res = v_client.post(
        "/submit",
        data={
            "email": "v@example.com",
            "username": "vuser",
            "password": "password123",
            "confirm_password": "password123",
        },
        base_url="https://example.vercel.app",
        follow_redirects=False,
    )
    assert signup_res.status_code == 302

    res = v_client.get("/feed", base_url="https://example.vercel.app")
    assert res.status_code == 200
    html = res.data.decode("utf-8")
    assert 'window.FORTUNE_REALTIME_MODE = "polling"' in html
    assert "socket.io.min.js" not in html
