from app import socketio
from tests.conftest import make_image_file, signup_user


def test_bookmarks_reposts_hashtags_mentions_and_discovery(app, client):
    signup_user(client, username="alice")
    with client.session_transaction() as sess:
        alice_id = sess["user_id"]

    client2 = app.test_client()
    signup_user(client2, username="bob", email="bob@example.com")
    with client2.session_transaction() as sess:
        bob_id = sess["user_id"]

    # Bob creates a multi-image carousel post mentioning @alice and #python
    res = client2.post(
        "/create-post",
        data={
            "caption": "Shipping with @alice #python #flask",
            "fit_type": "cover",
            "images": [make_image_file("1.png"), make_image_file("2.png")],
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    p_data = res.get_json()
    assert p_data["post_type"] == "carousel"
    assert len(p_data["media_urls"]) == 2
    post_id = p_data["post_id"]

    # Feed hashtag filter
    tag_feed = client.get("/feed?tag=python")
    assert tag_feed.status_code == 200
    assert b"Shipping with" in tag_feed.data

    # Following feed initially excludes Bob, then includes Bob after follow
    assert b"Shipping with" not in client.get("/feed?tab=following").data
    client.post(f"/follow/{bob_id}")
    assert b"Shipping with" in client.get("/feed?tab=following").data

    # Bookmark & Saved tab on /profile
    bm = client.post(f"/bookmark/{post_id}").get_json()
    assert bm["bookmarked"] is True
    saved_page = client.get("/profile?tab=saved")
    assert saved_page.status_code == 200
    assert b"Shipping with" in saved_page.data

    # Repost
    rp = client.post(f"/repost/{post_id}").get_json()
    assert rp["reposted"] is True
    assert rp["reposts"] == 1

    # Nested comment reply
    c1 = client.post(f"/add-comment/{post_id}", json={"text": "Parent comment"}).get_json()
    c2 = client2.post(
        f"/add-comment/{post_id}",
        json={"text": "Nested reply", "parent_id": c1["comment_id"]},
    ).get_json()
    assert c2["parent_id"] == c1["comment_id"]

    comments = client.get(f"/comments/{post_id}").get_json()
    assert len(comments) == 2

    # Discovery & Search APIs
    disc = client.get("/api/discovery").get_json()
    assert any(t["tag"] == "python" for t in disc["trending_hashtags"])

    search = client.get("/api/search?q=bob").get_json()
    assert any(u["username"] == "bob" for u in search["users"])

    # Notifications unread count & mark-read for Alice (mention + reply)
    unread = client.get("/notifications/unread-count").get_json()["count"]
    assert unread >= 2
    assert client.post("/notifications/mark-read").get_json()["success"] is True
    assert client.get("/notifications/unread-count").get_json()["count"] == 0

    # Profile view tracking & Growth metrics API
    assert client.get("/user/bob").status_code == 200
    metrics = client2.get("/api/growth-metrics?days=7").get_json()
    assert len(metrics["labels"]) == 7
    assert sum(metrics["views"]) >= 1
    assert sum(metrics["followers"]) >= 1

    # Chat read & typing socket events
    sio1 = socketio.test_client(app, flask_test_client=client)
    sio2 = socketio.test_client(app, flask_test_client=client2)
    sio1.emit("typing", {"receiver_id": bob_id})
    assert any(p["name"] == "user_typing" for p in sio2.get_received())
    sio1.emit("send_message", {"sender_id": alice_id, "receiver_id": bob_id, "message": "Realtime!"})
    assert any(p["name"] == "receive_message" for p in sio2.get_received())
    assert client2.post(f"/chat/{alice_id}/read").get_json()["success"] is True
    sio1.disconnect()
    sio2.disconnect()
