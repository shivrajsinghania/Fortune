import json
from unittest.mock import MagicMock, patch

from app.db import get_connection
from app.services.curator_engine import STARTER_CURATORS, run_drop_for_user
from app.services.safety import is_content_safe, validate_ai_item
from app.services.sources import (
    build_youtube_feed_urls,
    fetch_source_items,
    resolve_youtube_channel_id,
)
from tests.conftest import signup_user


def _get_user_id(app, username="alice") -> int:
    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
            assert row is not None
            return row[0]


# ---------------------------------------------------------------------------
# 1. Zero-Tolerance Safety Tests
# ---------------------------------------------------------------------------


def test_safety_rejects_nsfw_profanity_gore_gambling_and_patterns():
    # Adult / NSFW / suggestive
    for title, body, url in [
        ("Free porn videos", "Watch now", "https://example.com/1"),
        ("Exclusive OnlyFans leak", "Subscribe", "https://onlyfans.com/creator"),
        ("Summer bikini haul", "Thirst trap compilation", "https://example.com/2"),
        ("NSFW gallery", "Uncensored nude photos", "https://example.com/3"),
    ]:
        ok, reason = is_content_safe(title, body, url)
        assert not ok, f"Expected rejection for {title!r}"
        assert reason

    # Profanity & vulgar (English + Hinglish + obfuscated)
    for text in [
        "What the fuck is this bullshit",
        "You are an asshole",
        "Ye madarchod aur bhosdike log",
        "Stop being such a bsdk chut",
        "Check this f*u*c*k*i*n*g mess",
    ]:
        ok, _ = is_content_safe("Post", text, "https://example.com/post")
        assert not ok, f"Expected profanity rejection for {text!r}"

    # Gore / violence
    for title, url in [
        ("Shocking beheading video", "https://example.com/v"),
        ("Mirror clip", "https://bestgore.com/clip"),
        ("Just kill yourself", "https://example.com/k"),
    ]:
        ok, _ = is_content_safe(title, "", url)
        assert not ok, f"Expected gore/violence rejection for {title!r}"

    # Gambling / betting
    for title, url in [
        ("Best sports betting app bonus", "https://example.com/bet"),
        ("Play slots", "https://stake.com/casino"),
        ("Dream11 promo", "https://dream11.com/win"),
        ("Satta king matka results", "https://example.com/s"),
    ]:
        ok, _ = is_content_safe(title, "", url)
        assert not ok, f"Expected gambling rejection for {title!r}"

    # Reddit metadata flags
    ok, reason = is_content_safe("Clean title", "Clean body", "https://reddit.com/r/python/1", metadata={"over_18": True})
    assert not ok
    assert reason == "metadata:over_18"

    ok, reason = is_content_safe("Clean title", "Clean body", "https://reddit.com/r/python/2", metadata={"nsfw": True})
    assert not ok
    assert reason == "metadata:nsfw"

    # NSFW subreddits (by URL or metadata)
    for url, meta in [
        ("https://www.reddit.com/r/nsfw/comments/abc", {}),
        ("https://www.reddit.com/r/gonewild/comments/xyz", {}),
        ("https://www.reddit.com/r/random/comments/123", {"subreddit": "Rule34"}),
        ("https://www.reddit.com/r/porn_vids/comments/456", {}),
    ]:
        ok, reason = is_content_safe("Innocent title", "Innocent text", url, metadata=meta)
        assert not ok
        assert "blocked_subreddit" in reason

    # User blocked_patterns
    ok, reason = is_content_safe(
        "Breaking news",
        "Read more",
        "https://clickbait.example.com/article",
        blocked_patterns=["clickbait.example.com"],
    )
    assert not ok
    assert reason == "blocked_pattern:clickbait.example.com"


def test_safety_allows_legitimate_technical_terms():
    tech_samples = [
        ("Writing x86 assembly for OS kernels", "Registers, stack frames, and interrupts.", "https://osdev.org/asm"),
        ("Python class inheritance and pass", "Use class Base: pass for abstract stubs.", "https://docs.python.org/3/"),
        ("How to kill process on port 5000", "Run lsof -i :5000 and kill -9 PID.", "https://dev.to/linux/kill-process"),
        ("Asset pipeline optimization", "Compress static assets with gzip.", "https://web.dev/assets"),
    ]
    for title, body, url in tech_samples:
        ok, reason = is_content_safe(title, body, url)
        assert ok, f"False positive on technical content {title!r}: {reason}"


def test_validate_ai_item_default_deny():
    # Missing safety_pass -> reject
    ok, reason = validate_ai_item({"title": "Clean", "caption": "Clean", "key_takeaway": "Clean"})
    assert not ok
    assert reason == "ai_safety_rejected"

    # Explicit safety_pass=False -> reject
    ok, reason = validate_ai_item({"safety_pass": False, "title": "Clean", "caption": "Clean"})
    assert not ok
    assert reason == "ai_safety_rejected"

    # safety_pass=True but AI-rewritten text contains unsafe keyword -> reject
    ok, reason = validate_ai_item({
        "safety_pass": True,
        "title": "Clean title",
        "caption": "Check out this onlyfans link!",
        "key_takeaway": "Safe takeaway",
        "source_url": "https://example.com/post",
    })
    assert not ok
    assert "keyword:" in reason

    # Valid safe AI item -> accept
    ok, reason = validate_ai_item({
        "safety_pass": True,
        "title": "SQLite WAL Mode Deep Dive",
        "caption": "Why WAL mode improves concurrent reads.",
        "key_takeaway": "Enable WAL for better read concurrency.",
        "source_url": "https://sqlite.org/wal.html",
    })
    assert ok
    assert reason == "ok"


def test_malformed_ai_json_falls_back_safely(app, client, monkeypatch):
    signup_user(client)
    user_id = _get_user_id(app)

    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active) "
                "VALUES(%s, 'tech_sig', 'Tech Signal', '⚡', 'Clean tech', 'signal', 1) RETURNING id",
                (user_id,),
            )
            cid = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO curator_sources(curator_id, source_type, source_url, label) "
                "VALUES(%s, 'hackernews', 'https://news.ycombinator.com', 'HN')",
                (cid,),
            )

    app.config["GEMINI_API_KEY"] = "fake-gemini-key"
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    mock_items = [
        {
            "title": "Clean Systems Post",
            "text": "Deterministic memory management in Rust.",
            "url": "https://example.com/rust-mem",
            "embed_url": None,
            "thumbnail_url": None,
            "source_label": "HN",
            "source_hash": "hash_clean_1",
            "metadata": {"score": 120},
        },
        {
            "title": "Free porn leak",
            "text": "Unsafe adult content",
            "url": "https://pornhub.com/bad",
            "embed_url": None,
            "thumbnail_url": None,
            "source_label": "HN",
            "source_hash": "hash_unsafe_1",
            "metadata": {"score": 500},
        },
    ]

    bad_resp = MagicMock()
    bad_resp.raise_for_status.return_value = None
    bad_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "not valid json {{{"}]}}]
    }

    with patch("app.services.curator_engine.fetch_source_items", return_value=mock_items), \
         patch("app.services.curator_engine.requests.post", return_value=bad_resp):
        with app.app_context():
            stats = run_drop_for_user(user_id, trigger="manual")

    assert stats["items_fetched"] == 2
    assert stats["items_blocked_safety"] == 1
    assert stats["items_published"] == 1
    assert stats["ai_calls_used"] == 0

    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT source_url FROM posts WHERE user_id = %s", (user_id,))
            urls = [r[0] for r in cur.fetchall()]
            assert urls == ["https://example.com/rust-mem"]


# ---------------------------------------------------------------------------
# 2. Single-Call 10x Efficiency & 0-AI Fallback Tests
# ---------------------------------------------------------------------------


def test_single_call_batched_efficiency_and_zero_ai_fallback(app, client, monkeypatch):
    signup_user(client)
    user_id = _get_user_id(app)

    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            for idx in range(2):
                cur.execute(
                    "INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active) "
                    "VALUES(%s, %s, %s, '⚡', 'High signal', 'signal', 1) RETURNING id",
                    (user_id, f"curator_{idx}", f"Curator {idx}"),
                )
                cid = cur.fetchone()[0]
                cur.execute(
                    "INSERT INTO curator_sources(curator_id, source_type, source_url, label) "
                    "VALUES(%s, 'hackernews', %s, %s)",
                    (cid, f"https://news.ycombinator.com/src{idx}", f"HN {idx}"),
                )

    def fake_fetch(source_type, source_url, resolved_url=None, limit=8):
        prefix = "a" if "src0" in source_url else "b"
        count = 8 if prefix == "a" else 7
        return [
            {
                "title": f"Engineering Article {prefix}-{i}",
                "text": f"Deep dive into distributed systems topic {i}.",
                "url": f"https://example.com/{prefix}/{i}",
                "embed_url": None,
                "thumbnail_url": None,
                "source_label": f"HN {prefix}",
                "source_hash": f"hash_{prefix}_{i}",
                "metadata": {"score": 50 + i},
            }
            for i in range(count)
        ]

    # Part A: 1-call batched Gemini execution for 15 fetched items (capped to 12 candidates)
    app.config["GEMINI_API_KEY"] = "test-gemini-key"
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    batched_items = [
        {
            "id": i,
            "safety_pass": True,
            "drop_clickbait": False,
            "caption": f"Curated summary #{i}",
            "key_takeaway": f"Takeaway #{i}.",
            "hashtags": ["engineering", "signal"],
            "feed_mode": "signal",
        }
        for i in range(12)
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": json.dumps({"items": batched_items})}]}}]
    }

    with patch("app.services.curator_engine.fetch_source_items", side_effect=fake_fetch), \
         patch("app.services.curator_engine.requests.post", return_value=mock_resp) as mock_post:
        with app.app_context():
            stats = run_drop_for_user(user_id, trigger="manual")

    assert mock_post.call_count == 1
    assert stats["items_fetched"] == 15
    assert stats["ai_calls_used"] == 1
    assert stats["items_published"] == 10

    # Part B: 0-AI deterministic fallback when no API keys are configured
    app.config.pop("GEMINI_API_KEY", None)
    app.config.pop("GROQ_API_KEY", None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    def fake_fetch_round2(source_type, source_url, resolved_url=None, limit=8):
        prefix = "c" if "src0" in source_url else "d"
        return [
            {
                "title": f"Fallback Article {prefix}-{i}",
                "text": f"First sentence here. Second sentence {i}.",
                "url": f"https://example.com/{prefix}/{i}",
                "embed_url": None,
                "thumbnail_url": None,
                "source_label": "HN",
                "source_hash": f"hash_fallback_{prefix}_{i}",
                "metadata": {"score": 30 + i},
            }
            for i in range(6)
        ]

    with patch("app.services.curator_engine.fetch_source_items", side_effect=fake_fetch_round2), \
         patch("app.services.curator_engine.requests.post") as mock_post_zero:
        with app.app_context():
            stats_zero = run_drop_for_user(user_id, trigger="manual")

    assert mock_post_zero.call_count == 0
    assert stats_zero["ai_calls_used"] == 0
    assert stats_zero["items_published"] == 10


# ---------------------------------------------------------------------------
# 3. YouTube RSS & Handle Resolution Tests
# ---------------------------------------------------------------------------


def test_youtube_feed_urls_and_handle_resolution():
    cid = "UCYO_jab_esuFRV4b17AJtAw"
    suffix = cid[2:]

    assert build_youtube_feed_urls(cid, "youtube") == [
        f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    ]
    assert build_youtube_feed_urls(cid, "youtube_shorts") == [
        f"https://www.youtube.com/feeds/videos.xml?playlist_id=UUSH{suffix}",
        f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
    ]
    assert build_youtube_feed_urls(cid, "youtube_long") == [
        f"https://www.youtube.com/feeds/videos.xml?playlist_id=UULF{suffix}",
        f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
    ]

    assert resolve_youtube_channel_id(cid) == cid
    assert resolve_youtube_channel_id(f"https://www.youtube.com/channel/{cid}") == cid

    html_resp = MagicMock()
    html_resp.raise_for_status.return_value = None
    html_resp.text = f'<html><head><meta itemprop="channelId"></head><body>"channelId":"{cid}"</body></html>'

    with patch("app.services.sources.requests.get", return_value=html_resp) as mock_get:
        resolved = resolve_youtube_channel_id("@3blue1brown")
    assert resolved == cid
    assert mock_get.call_count == 1

    atom_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
          xmlns:media="http://search.yahoo.com/mrss/"
          xmlns="http://www.w3.org/2005/Atom">
      <title>3Blue1Brown</title>
      <entry>
        <yt:videoId>aircAruvnKk</yt:videoId>
        <title>But what is a neural network?</title>
        <author><name>3Blue1Brown</name></author>
        <media:group>
          <media:description>Visual introduction to deep learning.</media:description>
        </media:group>
      </entry>
    </feed>""".encode("utf-8")

    xml_resp = MagicMock()
    xml_resp.status_code = 200
    xml_resp.content = atom_xml

    with patch("app.services.sources.requests.get", return_value=xml_resp):
        items = fetch_source_items("youtube_long", "https://www.youtube.com/@3blue1brown", resolved_url=cid, limit=5)

    assert len(items) == 1
    assert items[0]["title"] == "But what is a neural network?"
    assert items[0]["url"] == "https://www.youtube.com/watch?v=aircAruvnKk"
    assert items[0]["embed_url"] == "https://www.youtube-nocookie.com/embed/aircAruvnKk"
    assert items[0]["thumbnail_url"] == "https://i.ytimg.com/vi/aircAruvnKk/hqdefault.jpg"


# ---------------------------------------------------------------------------
# 4. End-to-End API, SPA, Feed Isolation & Profile Separation Tests
# ---------------------------------------------------------------------------


def test_curators_spa_and_crud_and_starter_import(client):
    signup_user(client)

    # Full page & SPA partial rendering
    full_res = client.get("/curators")
    assert full_res.status_code == 200
    assert b"AI Curators" in full_res.data
    assert b"<!DOCTYPE html>" in full_res.data

    partial_res = client.get("/curators", headers={"X-Partial": "true"})
    assert partial_res.status_code == 200
    assert b'id="spa-meta"' in partial_res.data
    assert b"<!DOCTYPE html>" not in partial_res.data

    # Create curator
    create_res = client.post(
        "/api/curators",
        json={
            "handle": "systems_digest",
            "display_name": "Systems Digest",
            "avatar_emoji": "🛠️",
            "vibe_prompt": "Databases and compilers.",
            "mode": "signal",
        },
    )
    assert create_res.status_code == 201
    curator_id = create_res.get_json()["curator"]["id"]

    # Update curator
    upd_res = client.put(
        f"/api/curators/{curator_id}",
        json={"display_name": "Systems Weekly", "mode": "chill", "is_active": False},
    )
    assert upd_res.status_code == 200
    assert upd_res.get_json()["curator"]["display_name"] == "Systems Weekly"
    assert upd_res.get_json()["curator"]["is_active"] is False

    # Add & remove source
    src_res = client.post(
        f"/api/curators/{curator_id}/sources",
        json={"source_type": "hackernews", "source_url": "https://news.ycombinator.com", "label": "HN"},
    )
    assert src_res.status_code == 201
    source_id = src_res.get_json()["source"]["id"]

    del_src_res = client.delete(f"/api/curators/{curator_id}/sources/{source_id}")
    assert del_src_res.status_code == 200

    # Delete curator
    del_cur_res = client.delete(f"/api/curators/{curator_id}")
    assert del_cur_res.status_code == 200

    # Import starter curators (idempotent)
    imp1 = client.post("/api/curators/import-starter", json={"run_drop": False})
    assert imp1.status_code == 200
    assert imp1.get_json()["imported"] == len(STARTER_CURATORS)

    imp2 = client.post("/api/curators/import-starter", json={"run_drop": False})
    assert imp2.status_code == 200
    assert imp2.get_json()["imported"] == 0


def test_feed_isolation_profile_separation_block_and_cron(app, client):
    signup_user(client)
    user_id = _get_user_id(app)

    # Create a normal social post via route
    post_res = client.post("/create-post", data={"caption": "My normal social update"}, follow_redirects=False)
    assert post_res.status_code in (200, 302)

    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active) "
                "VALUES(%s, 'signal_bot', 'Signal Bot', '⚡', 'Engineering', 'signal', 1) RETURNING id",
                (user_id,),
            )
            sig_cid = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active) "
                "VALUES(%s, 'chill_bot', 'Chill Bot', '🌿', 'Calm science', 'chill', 1) RETURNING id",
                (user_id,),
            )
            chill_cid = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO posts(
                    user_id, caption, post_type, feed_mode, curator_id,
                    source_url, embed_url, key_takeaway, source_label, source_hash
                )
                VALUES(%s, %s, 'text', 'signal', %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    user_id,
                    "Signal Drop Post Body",
                    sig_cid,
                    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
                    "Crucial engineering insight.",
                    "3Blue1Brown",
                    "sig_hash_1",
                ),
            )
            signal_post_id = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO posts(
                    user_id, caption, post_type, feed_mode, curator_id,
                    source_url, key_takeaway, source_label, source_hash
                )
                VALUES(%s, %s, 'text', 'chill', %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    user_id,
                    "Chill Drop Post Body",
                    chill_cid,
                    "https://example.com/chill-art",
                    "Calm visual takeaway.",
                    "Design Weekly",
                    "chill_hash_1",
                ),
            )
            chill_post_id = cur.fetchone()[0]

    # Signal feed: shows signal post + curator authorship + YouTube facade + Key Takeaway + Finish Card
    sig_feed = client.get("/feed?tab=signal")
    assert sig_feed.status_code == 200
    assert b"Signal Drop Post Body" in sig_feed.data
    assert b"Signal Bot" in sig_feed.data
    assert b"@signal_bot" in sig_feed.data
    assert b'data-embed-url="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"' in sig_feed.data
    assert b"Key Takeaway" in sig_feed.data
    assert b"Crucial engineering insight." in sig_feed.data
    assert b"drop-finish-card" in sig_feed.data
    assert b"Chill Drop Post Body" not in sig_feed.data
    assert b"My normal social update" not in sig_feed.data

    # Chill feed: shows chill post + Finish Card, excludes signal & social
    chill_feed = client.get("/feed?tab=chill")
    assert chill_feed.status_code == 200
    assert b"Chill Drop Post Body" in chill_feed.data
    assert b"Chill Bot" in chill_feed.data
    assert b"drop-finish-card" in chill_feed.data
    assert b"Signal Drop Post Body" not in chill_feed.data
    assert b"My normal social update" not in chill_feed.data

    # Social feed: shows social post, excludes signal & chill
    social_feed = client.get("/feed?tab=social")
    assert social_feed.status_code == 200
    assert b"My normal social update" in social_feed.data
    assert b"Signal Drop Post Body" not in social_feed.data
    assert b"Chill Drop Post Body" not in social_feed.data

    # Profile Posts tab excludes signal/chill drops
    profile_posts = client.get("/profile")
    assert profile_posts.status_code == 200
    assert b"My normal social update" in profile_posts.data
    assert b"Signal Drop Post Body" not in profile_posts.data
    assert b"Chill Drop Post Body" not in profile_posts.data

    # Bookmarking signal post makes it appear in /profile?tab=saved
    bm_res = client.post(f"/bookmark/{signal_post_id}")
    assert bm_res.status_code == 200
    profile_saved = client.get("/profile?tab=saved")
    assert profile_saved.status_code == 200
    assert b"Signal Drop Post Body" in profile_saved.data

    # Block source saves to blocked_sources and removes matching curated posts
    block_res = client.post(
        "/api/sources/block",
        json={"pattern": "Design Weekly", "post_id": chill_post_id},
    )
    assert block_res.status_code == 200
    assert block_res.get_json()["removed_posts"] == 1

    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT pattern FROM blocked_sources WHERE user_id = %s", (user_id,))
            assert [r[0] for r in cur.fetchall()] == ["Design Weekly"]
            cur.execute("SELECT id FROM posts WHERE id = %s", (chill_post_id,))
            assert cur.fetchone() is None

    # Cron endpoint auth & execution
    app.config["CRON_SECRET"] = "super-secret-cron-token"
    assert client.get("/api/cron/daily-drop").status_code == 401
    assert client.post("/api/cron/daily-drop", headers={"Authorization": "Bearer wrong"}).status_code == 401

    with patch("app.services.curator_engine.fetch_source_items", return_value=[]):
        cron_get = client.get("/api/cron/daily-drop", headers={"Authorization": "Bearer super-secret-cron-token"})
        assert cron_get.status_code == 200
        assert cron_get.get_json()["success"] is True

        cron_post = client.post("/api/cron/daily-drop", headers={"Authorization": "Bearer super-secret-cron-token"})
        assert cron_post.status_code == 200
        assert cron_post.get_json()["success"] is True


def test_video_first_starters_and_balanced_signal_chill_quotas(app, client, monkeypatch):
    from app.services.curator_engine import STARTER_CURATORS

    # Verify STARTER_CURATORS are video-first across all 3 personas
    by_handle = {c["handle"]: c for c in STARTER_CURATORS}
    assert any(s["source_type"] == "youtube" for s in by_handle["builder_signal"]["sources"])
    assert any(s["source_type"] == "youtube" for s in by_handle["ai_brief"]["sources"])
    assert any(s["source_type"] in ("youtube", "youtube_shorts") for s in by_handle["clean_chill"]["sources"])

    signup_user(client)
    user_id = _get_user_id(app)

    # Create a Signal curator (articles + YouTube) and a Chill curator (articles + YouTube)
    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active) "
                "VALUES(%s, 'sig_mix', 'Signal Mix', '⚡', 'Tech', 'signal', 1) RETURNING id",
                (user_id,),
            )
            sig_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO curator_sources(curator_id, source_type, source_url, label) "
                "VALUES(%s, 'hackernews', 'https://news.ycombinator.com/sig', 'HN')",
                (sig_id,),
            )
            cur.execute(
                "INSERT INTO curator_sources(curator_id, source_type, source_url, label) "
                "VALUES(%s, 'youtube', 'https://www.youtube.com/channel/UCcefcZRL2oaA_uBNeo5UOWg', 'YC')",
                (sig_id,),
            )
            cur.execute(
                "INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active) "
                "VALUES(%s, 'chill_mix', 'Chill Mix', '🌿', 'Science', 'chill', 1) RETURNING id",
                (user_id,),
            )
            chill_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO curator_sources(curator_id, source_type, source_url, label) "
                "VALUES(%s, 'youtube_shorts', 'https://www.youtube.com/channel/UCY1kMZp36IQSyNx_9h4mpCg', 'Mark Rober')",
                (chill_id,),
            )

    def fake_fetch(source_type, source_url, resolved_url=None, limit=8):
        if source_type == "hackernews":
            return [
                {
                    "title": f"High Score Text Article {i}",
                    "text": "Architecture deep dive.",
                    "url": f"https://example.com/hn/{i}",
                    "embed_url": None,
                    "thumbnail_url": None,
                    "source_label": "HN",
                    "source_hash": f"hn_text_{i}",
                    "metadata": {"score": 500 - i},
                }
                for i in range(10)
            ]
        if source_type == "youtube":
            return [
                {
                    "title": f"Founder Video {i}",
                    "text": "Startup lesson.",
                    "url": f"https://www.youtube.com/watch?v=sigvid{i:04d}",
                    "embed_url": f"https://www.youtube-nocookie.com/embed/sigvid{i:04d}",
                    "thumbnail_url": f"https://i.ytimg.com/vi/sigvid{i:04d}/hqdefault.jpg",
                    "source_label": "YC",
                    "source_hash": f"sig_vid_{i}",
                    "metadata": {"score": 10},
                }
                for i in range(6)
            ]
        return [
            {
                "title": f"Chill Short {i}",
                "text": "Cool science.",
                "url": f"https://www.youtube.com/watch?v=chlvid{i:04d}",
                "embed_url": f"https://www.youtube-nocookie.com/embed/chlvid{i:04d}",
                "thumbnail_url": f"https://i.ytimg.com/vi/chlvid{i:04d}/hqdefault.jpg",
                "source_label": "Mark Rober",
                "source_hash": f"chill_vid_{i}",
                "metadata": {"score": 10},
            }
            for i in range(9)
        ]

    app.config["GEMINI_API_KEY"] = "test-key"
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    batched_items = [
        {
            "id": i,
            "safety_pass": True,
            "drop_clickbait": False,
            "caption": f"Balanced item #{i}",
            "key_takeaway": f"Takeaway #{i}",
            "hashtags": ["balanced", "curated"],
            "feed_mode": "signal" if i < 10 else "chill",
        }
        for i in range(18)
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": json.dumps({"items": batched_items})}]}}]
    }

    with patch("app.services.curator_engine.fetch_source_items", side_effect=fake_fetch), \
         patch("app.services.curator_engine.requests.post", return_value=mock_resp) as mock_post:
        with app.app_context():
            stats = run_drop_for_user(user_id, trigger="manual")

    assert mock_post.call_count == 1
    assert stats["ai_calls_used"] == 1
    assert stats["items_published"] == 18

    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*) FROM posts WHERE user_id = %s AND feed_mode = 'signal' AND embed_url IS NOT NULL",
                (user_id,),
            )
            signal_video_count = cur.fetchone()[0]
            cur.execute(
                "SELECT COUNT(*) FROM posts WHERE user_id = %s AND feed_mode = 'chill'",
                (user_id,),
            )
            chill_count = cur.fetchone()[0]
            assert signal_video_count >= 5
            assert chill_count == 8


def test_interactive_curator_comment_reply(app, client, monkeypatch):
    signup_user(client)
    user_id = _get_user_id(app)

    with app.app_context():
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO curators(user_id, handle, display_name, avatar_emoji, vibe_prompt, mode, is_active) "
                "VALUES(%s, 'builder_signal', 'Tech Leaders', '⚡', 'Concise founder advice', 'signal', 1) RETURNING id",
                (user_id,),
            )
            cid = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO posts(user_id, caption, post_type, feed_mode, curator_id, key_takeaway, source_hash) "
                "VALUES(%s, 'Ship small iterations daily', 'text', 'signal', %s, 'Small iterations win.', 'hash_c_1') RETURNING id",
                (user_id, cid),
            )
            post_id = cur.fetchone()[0]

    # Without API key -> gracefully skips curator reply
    app.config.pop("GEMINI_API_KEY", None)
    app.config.pop("GROQ_API_KEY", None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    res1 = client.post(f"/add-comment/{post_id}", json={"text": "Great point!"})
    assert res1.status_code == 200
    assert "curator_reply" not in res1.get_json()

    # With API key -> generates 1 threaded curator reply
    app.config["GEMINI_API_KEY"] = "test-key"
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "Totally! Daily shipping compounds fast."}]}}]
    }
    with patch("app.services.curator_engine.requests.post", return_value=mock_resp):
        res2 = client.post(f"/add-comment/{post_id}", json={"text": "How often should we ship?"})
        assert res2.status_code == 200
        data2 = res2.get_json()
        assert "curator_reply" in data2
        assert data2["curator_reply"]["parent_id"] == data2["comment_id"]
        assert "@builder_signal" in data2["curator_reply"]["text"]
