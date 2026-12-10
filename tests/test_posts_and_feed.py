from tests.conftest import make_image_file, signup_user


def test_feed_auth_and_spa_partial(client):
    # Full request redirects when unauthenticated
    res = client.get("/feed")
    assert res.status_code == 302

    # Partial SPA request returns 401 JSON redirect
    res = client.get("/feed", headers={"X-Partial": "true"})
    assert res.status_code == 401
    assert res.get_json()["redirect"] == "/login-page"

    signup_user(client, username="alice")

    # Full page has DOCTYPE + base shell
    full_res = client.get("/feed")
    assert full_res.status_code == 200
    assert b"<!DOCTYPE html>" in full_res.data
    assert b'id="app-content"' in full_res.data

    # Partial SPA request returns fragment only with #spa-meta
    partial_res = client.get("/feed", headers={"X-Partial": "true"})
    assert partial_res.status_code == 200
    assert b"<!DOCTYPE html>" not in partial_res.data
    assert b'id="spa-meta"' in partial_res.data
    assert b'data-page="feed"' in partial_res.data


def test_create_like_view_and_delete_post(app, client):
    signup_user(client, username="alice")

    # Empty post (neither text nor image) fails with 400
    res = client.post("/create-post", data={"caption": "   "})
    assert res.status_code == 400
    assert res.get_json()["success"] is False

    # Text-only post succeeds
    text_res = client.post("/create-post", data={"caption": "Hello X-style #buildinpublic"})
    assert text_res.status_code == 200
    assert text_res.get_json()["post_type"] == "text"

    # Invalid file extension
    res = client.post(
        "/create-post",
        data={"caption": "bad", "image": make_image_file("evil.exe")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 400

    # Valid upload (local fallback)
    res = client.post(
        "/create-post",
        data={"caption": "First post!", "fit_type": "contain", "image": make_image_file("pic.png")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    post_id = data["post_id"]
    assert data["image_url"].startswith("/static/uploads/")

    # Feed renders the post
    feed_res = client.get("/feed")
    assert b"First post!" in feed_res.data

    # View post
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    view_res = client.get(f"/post/{post_id}/{uid}")
    assert view_res.status_code == 200
    assert b"First post!" in view_res.data

    # Like & unlike
    like_res = client.post(f"/like/{post_id}")
    assert like_res.status_code == 200
    assert like_res.get_json() == {"liked": True, "likes": 1}

    unlike_res = client.post(f"/like/{post_id}")
    assert unlike_res.status_code == 200
    assert unlike_res.get_json() == {"liked": False, "likes": 0}

    # Like non-existent post returns 404 JSON
    assert client.post("/like/9999").status_code == 404

    # Unauthorized delete by another user returns 403 JSON
    client2 = app.test_client()
    signup_user(client2, username="bob", email="bob@example.com")
    del_unauth = client2.post(f"/delete-post/{post_id}")
    assert del_unauth.status_code == 403
    assert del_unauth.get_json()["success"] is False

    # Owner delete succeeds
    del_ok = client.post(f"/delete-post/{post_id}")
    assert del_ok.status_code == 200
    assert del_ok.get_json()["success"] is True
    assert client.post(f"/delete-post/{post_id}").status_code == 404


def test_feed_pagination(client):
    signup_user(client, username="alice")

    # Create 12 posts
    for i in range(12):
        res = client.post(
            "/create-post",
            data={"caption": f"Post #{i}", "image": make_image_file(f"p{i}.png")},
            content_type="multipart/form-data",
        )
        assert res.status_code == 200

    # Initial /feed returns 10 posts and Load more button
    feed_res = client.get("/feed")
    assert feed_res.status_code == 200
    assert b"Post #11" in feed_res.data
    assert b"Post #2" in feed_res.data
    assert b"Post #1<" not in feed_res.data
    assert b"feedLoadMoreBtn" in feed_res.data

    # /feed/more?offset=10 returns remaining 2 posts and has_more=False
    more_res = client.get("/feed/more?offset=10")
    assert more_res.status_code == 200
    data = more_res.get_json()
    assert data["has_more"] is False
    assert data["next_offset"] == 12
    assert "Post #1" in data["html"]
    assert "Post #0" in data["html"]
