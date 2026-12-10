from tests.conftest import make_image_file, signup_user


def test_comments_lifecycle(app, client):
    signup_user(client, username="alice")
    post_id = client.post(
        "/create-post",
        data={"caption": "Commentable", "image": make_image_file("a.png")},
        content_type="multipart/form-data",
    ).get_json()["post_id"]

    # Add comment
    res = client.post(f"/add-comment/{post_id}", json={"text": "Nice shot!"})
    assert res.status_code == 200
    c_data = res.get_json()
    assert c_data["success"] is True
    comment_id = c_data["comment_id"]

    # List comments
    comments = client.get(f"/comments/{post_id}").get_json()
    assert len(comments) == 1
    assert comments[0][1] == "Nice shot!"

    # Like / unlike comment
    like_res = client.post(f"/like-comment/{comment_id}").get_json()
    assert like_res == {"liked": True, "comment_likes": 1}

    # Other user cannot delete
    client2 = app.test_client()
    signup_user(client2, username="bob", email="bob@example.com")
    assert client2.post(f"/delete-comment/{comment_id}").status_code == 403

    # Owner deletes comment
    assert client.post(f"/delete-comment/{comment_id}").get_json()["success"] is True
    assert client.get(f"/comments/{post_id}").get_json() == []


def test_profile_update_and_follows(app, client):
    signup_user(client, username="alice")
    with client.session_transaction() as sess:
        alice_id = sess["user_id"]

    # Update profile with avatar & bio
    res = client.post(
        "/profile/update",
        data={
            "name": "Alice Dev",
            "bio": "Building Fortune",
            "links": "alice.dev",
            "shape": "square",
            "fit_type": "cover",
            "profile_pic": make_image_file("avatar.png"),
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    prof = res.get_json()
    assert prof["success"] is True
    assert prof["name"] == "Alice Dev"
    assert prof["profile_pic"].startswith("/static/uploads/")

    # Profile page displays local image & name
    page = client.get("/profile")
    assert page.status_code == 200
    assert b"Alice Dev" in page.data
    assert prof["profile_pic"].encode() in page.data

    # Clearing bio/links works (empty string doesn't keep stale value)
    res_clear = client.post("/profile/update", data={"name": "Alice Dev", "bio": "", "links": ""})
    assert res_clear.get_json()["bio"] == ""
    assert res_clear.get_json()["links"] == ""

    # Second user follows Alice
    client2 = app.test_client()
    signup_user(client2, username="bob", email="bob@example.com")

    # Cannot follow self
    with client2.session_transaction() as sess:
        bob_id = sess["user_id"]
    assert client2.post(f"/follow/{bob_id}").status_code == 400

    # Follow Alice
    f_res = client2.post(f"/follow/{alice_id}").get_json()
    assert f_res == {"following": True, "followers": 1}

    # Connections endpoint
    followers = client.get(f"/connections/{alice_id}/followers").get_json()
    assert len(followers) == 1
    assert followers[0][1] == "bob"

    # Viewing other user profile works & unknown user returns 404
    assert client2.get("/user/alice").status_code == 200
    assert client2.get("/user/nonexistent_user").status_code == 404
