import re
from tests.conftest import make_image_file, signup_user


def test_all_static_assets_and_spa_routes(app, client):
    signup_user(client, username="alice")
    with client.session_transaction() as sess:
        alice_id = sess["user_id"]

    post_id = client.post(
        "/create-post",
        data={"caption": "Asset test", "image": make_image_file("a.png")},
        content_type="multipart/form-data",
    ).get_json()["post_id"]

    client2 = app.test_client()
    signup_user(client2, username="bob", email="bob@example.com")
    with client2.session_transaction() as sess:
        bob_id = sess["user_id"]

    # Check every static asset referenced by the base SPA shell returns 200
    full_feed = client.get("/feed")
    assert full_feed.status_code == 200
    html = full_feed.data.decode("utf-8")
    assets = set(re.findall(r'(?:src|href)="(/static/[^"]+)"', html))
    assert "/static/js/router.js" in assets
    assert "/static/js/api.js" in assets
    assert "/static/css/base.css" in assets

    for asset in assets:
        res = client.get(asset)
        assert res.status_code == 200, f"Asset {asset} returned {res.status_code}"

    # Verify full vs X-Partial rendering and navbar/bottom-nav visibility flags
    route_expectations = [
        ("/feed", "feed", "1", "1"),
        ("/growth", "growth", "1", "1"),
        ("/network", "network", "1", "1"),
        ("/create-post", "create_post", "0", "0"),
        ("/profile", "profile", "1", "1"),
        ("/user/bob", "user_profile", "1", "1"),
        (f"/post/{post_id}/{alice_id}", "view_post", "0", "1"),
        (f"/chat/{bob_id}", "chat", "0", "0"),
        ("/notifications", "notifications", "1", "1"),
    ]

    for path, page_name, exp_nav, exp_bottom in route_expectations:
        full_r = client.get(path)
        assert full_r.status_code == 200, f"GET {path} returned {full_r.status_code}"
        assert b"<!DOCTYPE html>" in full_r.data

        part_r = client.get(path, headers={"X-Partial": "true"})
        assert part_r.status_code == 200, f"Partial GET {path} returned {part_r.status_code}"
        assert "X-Partial" in part_r.headers.get("Vary", "")
        assert b"<!DOCTYPE html>" not in part_r.data
        assert f'data-page="{page_name}"'.encode() in part_r.data
        assert f'data-navbar="{exp_nav}"'.encode() in part_r.data
        assert f'data-bottom-nav="{exp_bottom}"'.encode() in part_r.data


def test_media_rendering_gzip_and_deferred_scripts(client):
    signup_user(client, username="charlie")

    # Single-image post must not render a carousel or character-iterated dots
    res_single = client.post(
        "/create-post",
        data={"caption": "Single pic", "image": make_image_file("one.png")},
        content_type="multipart/form-data",
    )
    assert res_single.status_code == 200

    # Multi-image post must render exact carousel dot count (2, not len(json_string))
    res_multi = client.post(
        "/create-post",
        data={
            "caption": "Two pics",
            "images": [make_image_file("1.png"), make_image_file("2.png")],
        },
        content_type="multipart/form-data",
    )
    assert res_multi.status_code == 200

    feed_r = client.get("/feed", headers={"Accept-Encoding": "gzip"})
    assert feed_r.status_code == 200
    assert feed_r.headers.get("Content-Encoding") == "gzip"

    import gzip
    html = gzip.decompress(feed_r.data).decode("utf-8")
    assert "chart.umd.min.js" not in html
    assert 'defer src="/static/js/router.js"' in html
    assert '<span class="repost-count">0</span>' in html
    assert '<span class="repost-count">None</span>' not in html
    # Exactly 2 carousel dots for the 2-image post (single-image post has 0 dots)
    assert html.count('aria-label="Slide ') == 2
