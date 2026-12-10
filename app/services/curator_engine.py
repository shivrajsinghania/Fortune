"""1-call batched curator engine with deterministic 0-AI fallback."""

import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import current_app, has_app_context

from app.db import get_connection
from app.services.safety import is_content_safe, validate_ai_item
from app.services.sources import fetch_source_items

logger = logging.getLogger(__name__)

MAX_CANDIDATES = 18
SIGNAL_QUOTA = 10
CHILL_QUOTA = 8
MIN_SIGNAL_VIDEOS = 5
LLM_TIMEOUT = 18

STARTER_CURATORS: list[dict] = [
    {
        "handle": "builder_signal",
        "display_name": "Tech Leaders & Founders",
        "avatar_emoji": "⚡",
        "mode": "signal",
        "vibe_prompt": (
            "Crisp startup lessons, engineering architecture, and shipped products. "
            "No hype, no clickbait."
        ),
        "sources": [
            {
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/channel/UCcefcZRL2oaA_uBNeo5UOWg",
                "resolved_url": "UCcefcZRL2oaA_uBNeo5UOWg",
                "label": "Y Combinator",
            },
            {
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/channel/UCsBjURrPoezykLs9EqgamOA",
                "resolved_url": "UCsBjURrPoezykLs9EqgamOA",
                "label": "Fireship",
            },
            {
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/channel/UCBJycsmduvYEL83R_U4JriQ",
                "resolved_url": "UCBJycsmduvYEL83R_U4JriQ",
                "label": "Marques Brownlee",
            },
            {
                "source_type": "hackernews",
                "source_url": "https://news.ycombinator.com",
                "label": "Hacker News Top",
            },
        ],
    },
    {
        "handle": "ai_brief",
        "display_name": "AI & Deep Builders",
        "avatar_emoji": "🧠",
        "mode": "signal",
        "vibe_prompt": (
            "Practical AI engineering, visual math, research breakthroughs, and open-weights tools. "
            "Skip doomposting and fluff."
        ),
        "sources": [
            {
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/channel/UCYO_jab_esuFRV4b17AJtAw",
                "resolved_url": "UCYO_jab_esuFRV4b17AJtAw",
                "label": "3Blue1Brown",
            },
            {
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/channel/UCbfYPyITQ-7l4upoX8nvctg",
                "resolved_url": "UCbfYPyITQ-7l4upoX8nvctg",
                "label": "Two Minute Papers",
            },
            {
                "source_type": "devto",
                "source_url": "https://dev.to/t/programming",
                "label": "Dev.to Programming",
            },
        ],
    },
    {
        "handle": "clean_chill",
        "display_name": "Clean Chill & Curiosity",
        "avatar_emoji": "🌿",
        "mode": "chill",
        "vibe_prompt": (
            "Curiosity, engineering builds, science, and thoughtful craft. "
            "Calm, inspiring, family-friendly."
        ),
        "sources": [
            {
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/channel/UCHnyfMqiRRG1u-2MsSQLbXA",
                "resolved_url": "UCHnyfMqiRRG1u-2MsSQLbXA",
                "label": "Veritasium",
            },
            {
                "source_type": "youtube",
                "source_url": "https://www.youtube.com/channel/UCsXVk37bltHxD1rDPwtNM8Q",
                "resolved_url": "UCsXVk37bltHxD1rDPwtNM8Q",
                "label": "Kurzgesagt",
            },
            {
                "source_type": "youtube_shorts",
                "source_url": "https://www.youtube.com/channel/UCY1kMZp36IQSyNx_9h4mpCg",
                "resolved_url": "UCY1kMZp36IQSyNx_9h4mpCg",
                "label": "Mark Rober Shorts",
            },
        ],
    },
]

POPULAR_CREATORS: list[dict] = [
    {"category": "Tech Leaders", "label": "Y Combinator", "channel_id": "UCcefcZRL2oaA_uBNeo5UOWg", "source_type": "youtube"},
    {"category": "Tech Leaders", "label": "Marques Brownlee", "channel_id": "UCBJycsmduvYEL83R_U4JriQ", "source_type": "youtube"},
    {"category": "Tech Leaders", "label": "Fireship", "channel_id": "UCsBjURrPoezykLs9EqgamOA", "source_type": "youtube"},
    {"category": "Tech Leaders", "label": "Theo - t3.gg", "channel_id": "UCbRP3c757lWg9M-U7TyEkXA", "source_type": "youtube"},
    {"category": "AI / Coding", "label": "3Blue1Brown", "channel_id": "UCYO_jab_esuFRV4b17AJtAw", "source_type": "youtube"},
    {"category": "AI / Coding", "label": "Two Minute Papers", "channel_id": "UCbfYPyITQ-7l4upoX8nvctg", "source_type": "youtube"},
    {"category": "AI / Coding", "label": "Andrej Karpathy", "channel_id": "UCXUPKJO5MZQN11PqgIvyuvQ", "source_type": "youtube"},
    {"category": "AI / Coding", "label": "freeCodeCamp", "channel_id": "UC8butISFwT-Wl7EV0hUK0BQ", "source_type": "youtube"},
    {"category": "Science", "label": "Veritasium", "channel_id": "UCHnyfMqiRRG1u-2MsSQLbXA", "source_type": "youtube"},
    {"category": "Science", "label": "Kurzgesagt", "channel_id": "UCsXVk37bltHxD1rDPwtNM8Q", "source_type": "youtube"},
    {"category": "Science", "label": "SmarterEveryDay", "channel_id": "UC6107grRI4m0o2-emgoDnAA", "source_type": "youtube"},
    {"category": "Clean Chill", "label": "Mark Rober", "channel_id": "UCY1kMZp36IQSyNx_9h4mpCg", "source_type": "youtube"},
    {"category": "Clean Chill", "label": "Mark Rober Shorts", "channel_id": "UCY1kMZp36IQSyNx_9h4mpCg", "source_type": "youtube_shorts"},
    {"category": "Clean Chill", "label": "Stuff Made Here", "channel_id": "UCj1VqrHhDte54oLgPG4xpuQ", "source_type": "youtube"},
    {"category": "Clean Chill", "label": "Cleo Abram", "channel_id": "UC415bOPUcGSamy543abLmKw", "source_type": "youtube_shorts"},
]


def _get_cfg(key: str, default: str = "") -> str:
    if has_app_context():
        val = current_app.config.get(key)
        if val:
            return str(val)
    return os.environ.get(key) or default


def _normalize_hashtag(tag: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "", (tag or "").lstrip("#").lower())
    return cleaned[:32]


def _format_hashtags(tags: list[str] | None, fallback_mode: str) -> tuple[str, list[str]]:
    clean_tags: list[str] = []
    for raw in tags or []:
        norm = _normalize_hashtag(str(raw))
        if norm and norm not in clean_tags:
            clean_tags.append(norm)
        if len(clean_tags) >= 3:
            break
    if not clean_tags:
        clean_tags = ["signal", "curated"] if fallback_mode == "signal" else ["chill", "curated"]
    tag_line = " ".join(f"#{t}" for t in clean_tags)
    return tag_line, clean_tags


def _score_candidate(item: dict, order_idx: int) -> float:
    meta = item.get("metadata") or {}
    score = float(meta.get("score") or 0)
    has_media_bonus = 15.0 if (item.get("embed_url") or item.get("thumbnail_url")) else 0.0
    recency_bonus = max(0.0, 20.0 - order_idx * 0.5)
    return min(score, 500.0) * 0.2 + has_media_bonus + recency_bonus


def _select_balanced_candidates(safe_candidates: list[dict]) -> list[dict]:
    """Select balanced per-tab quotas (up to 10 Signal, 8 Chill) prioritizing playable YouTube videos."""
    signal_cands = [c for c in safe_candidates if c.get("curator_mode") != "chill"]
    chill_cands = [c for c in safe_candidates if c.get("curator_mode") == "chill"]

    signal_videos = sorted(
        [c for c in signal_cands if c.get("embed_url")],
        key=lambda c: c["score"],
        reverse=True,
    )
    signal_others = sorted(
        [c for c in signal_cands if not c.get("embed_url")],
        key=lambda c: c["score"],
        reverse=True,
    )

    selected_signal: list[dict] = []
    # Guarantee at least MIN_SIGNAL_VIDEOS playable YouTube videos/Shorts when available
    selected_signal.extend(signal_videos[:MIN_SIGNAL_VIDEOS])
    remaining_signal_pool = sorted(
        signal_videos[MIN_SIGNAL_VIDEOS:] + signal_others,
        key=lambda c: c["score"],
        reverse=True,
    )
    needed_signal = max(0, SIGNAL_QUOTA - len(selected_signal))
    selected_signal.extend(remaining_signal_pool[:needed_signal])

    # Chill prioritizes playable YouTube videos/Shorts first
    chill_videos = sorted(
        [c for c in chill_cands if c.get("embed_url")],
        key=lambda c: c["score"],
        reverse=True,
    )
    chill_others = sorted(
        [c for c in chill_cands if not c.get("embed_url")],
        key=lambda c: c["score"],
        reverse=True,
    )
    selected_chill = (chill_videos + chill_others)[:CHILL_QUOTA]

    return (selected_signal + selected_chill)[:MAX_CANDIDATES]


def _extract_json_payload(raw_text: str) -> list[dict] | None:
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
    except Exception:
        match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(1))
        except Exception:
            return None

    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    if isinstance(parsed, dict):
        for key in ("items", "results", "curated", "posts"):
            val = parsed.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return None


def _build_batch_prompt(candidates: list[dict]) -> str:
    compact = []
    for idx, c in enumerate(candidates):
        compact.append({
            "id": idx,
            "curator_mode": c["curator_mode"],
            "vibe": c["curator_vibe"][:160],
            "source_label": c["source_label"],
            "title": c["title"][:180],
            "text": c["text"][:360],
            "url": c["url"],
        })

    return (
        "You are Fortune's strict content safety & curation filter.\n"
        "Evaluate each candidate item and return ONLY a JSON object: {\"items\": [...]}.\n"
        "For EVERY item id, return an object with:\n"
        "- \"id\": integer matching input id\n"
        "- \"safety_pass\": boolean (MUST be false if adult, NSFW, suggestive, profanity, hate, gore, violence, gambling, or thirst-trap)\n"
        "- \"drop_clickbait\": boolean (true if pure ragebait/clickbait/spam)\n"
        "- \"caption\": string (concise 1-2 sentence post matching the curator vibe, no clickbait)\n"
        "- \"key_takeaway\": string (1 crisp sentence takeaway)\n"
        "- \"hashtags\": array of 2-3 short lowercase tags\n"
        "- \"feed_mode\": \"signal\" or \"chill\" (respect curator_mode)\n\n"
        f"Candidates:\n{json.dumps(compact, ensure_ascii=False)}"
    )


def _call_single_llm_batch(candidates: list[dict]) -> tuple[list[dict] | None, int]:
    gemini_key = _get_cfg("GEMINI_API_KEY")
    groq_key = _get_cfg("GROQ_API_KEY")
    if not gemini_key and not groq_key:
        return None, 0

    prompt = _build_batch_prompt(candidates)

    if gemini_key:
        model = _get_cfg("GEMINI_MODEL", "gemini-3.5-flash-lite")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        try:
            resp = requests.post(url, json=payload, timeout=LLM_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = _extract_json_payload(raw_text)
            if parsed is not None:
                return parsed, 1
        except Exception as exc:
            logger.warning("Gemini batch curation failed (%s); falling back.", exc)

    if groq_key:
        model = _get_cfg("GROQ_MODEL", "openai/gpt-oss-20b")
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {groq_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "Return strict JSON only."},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=LLM_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["choices"][0]["message"]["content"]
            parsed = _extract_json_payload(raw_text)
            if parsed is not None:
                return parsed, 1
        except Exception as exc:
            logger.warning("Groq batch curation failed (%s); falling back.", exc)

    return None, 0


def _deterministic_format(candidate: dict) -> dict:
    title = candidate["title"].strip()
    body = candidate["text"].strip()
    mode = candidate["curator_mode"] if candidate["curator_mode"] in ("signal", "chill") else "signal"

    takeaway = ""
    if body:
        first_sentence = re.split(r"(?<=[.!?])\s+", body, maxsplit=1)[0].strip()
        takeaway = first_sentence[:220]
    if not takeaway:
        takeaway = title[:220]

    default_tags = [mode, _normalize_hashtag(candidate["source_type"]) or "curated"]
    tag_line, clean_tags = _format_hashtags(default_tags, mode)

    caption_body = title
    if body and body.lower() != title.lower():
        snippet = body[:180].rstrip()
        if len(body) > 180:
            snippet += "..."
        caption_body = f"{title}\n\n{snippet}"

    return {
        "caption": f"{caption_body}\n\n{tag_line}",
        "key_takeaway": takeaway,
        "hashtags": clean_tags,
        "feed_mode": mode,
    }


def run_drop_for_user(user_id: int, trigger: str = "manual") -> dict:
    """Fetch, safety-filter, curate (max 1 AI call), and publish a Signal/Chill drop."""
    items_fetched = 0
    items_blocked_safety = 0
    items_published = 0
    ai_calls_used = 0

    with get_connection() as conn:
        cur = conn.cursor()

        cur.execute(
            """
            SELECT id, handle, display_name, vibe_prompt, mode
            FROM curators
            WHERE user_id = %s AND is_active = 1
            ORDER BY id ASC
            """,
            (user_id,),
        )
        curator_rows = cur.fetchall()
        curators = {
            row[0]: {
                "id": row[0],
                "handle": row[1],
                "display_name": row[2],
                "vibe_prompt": row[3] or "",
                "mode": row[4] if row[4] in ("signal", "chill") else "signal",
            }
            for row in curator_rows
        }

        sources_to_fetch: list[tuple[dict, dict]] = []
        if curators:
            placeholders = ",".join(["%s"] * len(curators))
            cur.execute(
                f"""
                SELECT id, curator_id, source_type, source_url, resolved_url, label
                FROM curator_sources
                WHERE curator_id IN ({placeholders}) AND is_active = 1
                ORDER BY id ASC
                """,
                tuple(curators.keys()),
            )
            for row in cur.fetchall():
                cid = row[1]
                if cid in curators:
                    sources_to_fetch.append((
                        curators[cid],
                        {
                            "id": row[0],
                            "source_type": row[2],
                            "source_url": row[3],
                            "resolved_url": row[4],
                            "label": row[5] or "",
                        },
                    ))

        cur.execute(
            "SELECT pattern FROM blocked_sources WHERE user_id = %s",
            (user_id,),
        )
        blocked_patterns = [row[0] for row in cur.fetchall() if row[0]]

        cur.execute(
            "SELECT source_hash FROM posts WHERE user_id = %s AND source_hash IS NOT NULL",
            (user_id,),
        )
        seen_hashes = {row[0] for row in cur.fetchall() if row[0]}

    if not sources_to_fetch:
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO drop_runs
                    (user_id, triggered_by, items_fetched, items_blocked_safety, items_published, ai_calls_used, status)
                VALUES (%s, %s, 0, 0, 0, 0, 'ok')
                """,
                (user_id, trigger),
            )
        return {
            "items_fetched": 0,
            "items_blocked_safety": 0,
            "items_published": 0,
            "ai_calls_used": 0,
            "status": "ok",
        }

    def _worker(pair: tuple[dict, dict]) -> tuple[dict, dict, list[dict]]:
        curator, src = pair
        fetched = fetch_source_items(
            src["source_type"],
            src["source_url"],
            resolved_url=src["resolved_url"],
            limit=8,
        )
        return curator, src, fetched

    with ThreadPoolExecutor(max_workers=6) as pool:
        fetch_results = list(pool.map(_worker, sources_to_fetch))

    safe_candidates: list[dict] = []
    order_idx = 0
    for curator, src, raw_items in fetch_results:
        items_fetched += len(raw_items)
        for item in raw_items:
            shash = item.get("source_hash")
            if not shash or shash in seen_hashes:
                continue
            seen_hashes.add(shash)

            safe, _reason = is_content_safe(
                title=item.get("title", ""),
                text=item.get("text", ""),
                url=item.get("url", ""),
                metadata=item.get("metadata"),
                blocked_patterns=blocked_patterns,
            )
            if not safe:
                items_blocked_safety += 1
                continue

            candidate = {
                "title": item["title"],
                "text": item["text"],
                "url": item["url"],
                "embed_url": item.get("embed_url"),
                "thumbnail_url": item.get("thumbnail_url"),
                "source_label": src["label"] or item.get("source_label") or src["source_type"],
                "source_hash": shash,
                "source_type": src["source_type"],
                "curator_id": curator["id"],
                "curator_mode": curator["mode"],
                "curator_vibe": curator["vibe_prompt"],
                "metadata": item.get("metadata") or {},
                "score": _score_candidate(item, order_idx),
            }
            safe_candidates.append(candidate)
            order_idx += 1

    safe_candidates.sort(key=lambda c: c["score"], reverse=True)
    top_candidates = _select_balanced_candidates(safe_candidates)

    to_publish: list[dict] = []
    if top_candidates:
        ai_items, ai_calls_used = _call_single_llm_batch(top_candidates)
        if ai_items is not None:
            by_id = {}
            for entry in ai_items:
                idx = entry.get("id")
                if isinstance(idx, int) and 0 <= idx < len(top_candidates):
                    by_id[idx] = entry

            for idx, cand in enumerate(top_candidates):
                ai_entry = by_id.get(idx)
                if ai_entry is None:
                    continue
                if ai_entry.get("drop_clickbait") is True:
                    continue

                enriched = {
                    **ai_entry,
                    "title": cand["title"],
                    "source_url": cand["url"],
                    "source_label": cand["source_label"],
                }
                ok, _reason = validate_ai_item(enriched, blocked_patterns=blocked_patterns)
                if not ok:
                    items_blocked_safety += 1
                    continue

                mode = ai_entry.get("feed_mode")
                if mode not in ("signal", "chill"):
                    mode = cand["curator_mode"]
                tag_line, clean_tags = _format_hashtags(ai_entry.get("hashtags"), mode)
                caption_text = (ai_entry.get("caption") or cand["title"]).strip()
                if tag_line and "#" not in caption_text:
                    caption_text = f"{caption_text}\n\n{tag_line}"

                to_publish.append({
                    **cand,
                    "caption": caption_text,
                    "key_takeaway": (ai_entry.get("key_takeaway") or cand["title"]).strip()[:280],
                    "hashtags": clean_tags,
                    "feed_mode": mode,
                })
        else:
            for cand in top_candidates:
                formatted = _deterministic_format(cand)
                to_publish.append({**cand, **formatted})

    with get_connection() as conn:
        cur = conn.cursor()
        for pub in to_publish:
            thumb = pub.get("thumbnail_url")
            post_type = "image" if thumb else "text"
            cur.execute(
                """
                INSERT INTO posts (
                    user_id, image_url, caption, post_type, feed_mode,
                    curator_id, source_url, embed_url, key_takeaway,
                    source_label, source_hash
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    user_id,
                    thumb,
                    pub["caption"],
                    post_type,
                    pub["feed_mode"],
                    pub["curator_id"],
                    pub["url"],
                    pub.get("embed_url"),
                    pub["key_takeaway"],
                    pub["source_label"],
                    pub["source_hash"],
                ),
            )
            post_row = cur.fetchone()
            post_id = post_row[0] if post_row else None
            if post_id:
                for tag in pub.get("hashtags", []):
                    cur.execute(
                        "SELECT 1 FROM post_hashtags WHERE post_id = %s AND tag = %s",
                        (post_id, tag),
                    )
                    if not cur.fetchone():
                        cur.execute(
                            "INSERT INTO post_hashtags (post_id, tag) VALUES (%s, %s)",
                            (post_id, tag),
                        )
            items_published += 1

        cur.execute(
            """
            INSERT INTO drop_runs
                (user_id, triggered_by, items_fetched, items_blocked_safety, items_published, ai_calls_used, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'ok')
            """,
            (user_id, trigger, items_fetched, items_blocked_safety, items_published, ai_calls_used),
        )

    return {
        "items_fetched": items_fetched,
        "items_blocked_safety": items_blocked_safety,
        "items_published": items_published,
        "ai_calls_used": ai_calls_used,
        "status": "ok",
    }


def generate_curator_comment_reply(
    curator_name: str,
    curator_handle: str,
    vibe_prompt: str,
    post_caption: str,
    key_takeaway: str,
    user_comment: str,
    commenter_username: str,
) -> str | None:
    """Generate 1 lightweight, safety-checked AI reply in the Curator's persona."""
    gemini_key = _get_cfg("GEMINI_API_KEY")
    groq_key = _get_cfg("GROQ_API_KEY")
    if not gemini_key and not groq_key:
        return None

    safe_user_comment, _ = is_content_safe(
        title="",
        text=user_comment or "",
        url="",
    )
    if not safe_user_comment:
        return None

    prompt = (
        f"You are {curator_name} (@{curator_handle}), an AI curator on Fortune.\n"
        f"Persona vibe: {(vibe_prompt or 'Helpful, concise, family-friendly.')[:200]}\n"
        f"Post summary: {(key_takeaway or post_caption or '')[:260]}\n"
        f"User @{commenter_username} commented: {(user_comment or '')[:280]}\n\n"
        "Write a helpful, concise 1-2 sentence reply (max 240 characters, no clickbait, strictly family-friendly)."
    )

    reply_text = None
    if gemini_key:
        model = _get_cfg("GEMINI_MODEL", "gemini-3.5-flash-lite")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 120},
        }
        try:
            resp = requests.post(url, json=payload, timeout=8)
            resp.raise_for_status()
            data = resp.json()
            reply_text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception as exc:
            logger.warning("Gemini curator reply failed (%s)", exc)

    if not reply_text and groq_key:
        model = _get_cfg("GROQ_MODEL", "openai/gpt-oss-20b")
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {groq_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "temperature": 0.4,
            "max_tokens": 120,
            "messages": [
                {"role": "system", "content": "Be concise, helpful, and strictly family-friendly."},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=8)
            resp.raise_for_status()
            data = resp.json()
            reply_text = data["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            logger.warning("Groq curator reply failed (%s)", exc)

    if not reply_text:
        return None

    reply_text = reply_text[:280].strip()
    ok, _ = is_content_safe(title="", text=reply_text, url="")
    if not ok:
        return None
    return reply_text
