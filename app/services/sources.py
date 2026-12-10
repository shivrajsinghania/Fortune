"""Keyless free source fetcher for YouTube, Hacker News, Dev.to, RSS, and Reddit."""

import hashlib
import html
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 7
_HEADERS = {
    "User-Agent": "FortuneCurator/2.0 (+https://github.com/fortune-app; keyless-rss-reader)",
    "Accept": "application/json, application/xml, application/atom+xml, application/rss+xml, text/html, */*",
}

_UC_ID_RE = re.compile(r"^(UC[a-zA-Z0-9_-]{20,})$")
_CHANNEL_PATH_RE = re.compile(r"/channel/(UC[a-zA-Z0-9_-]{20,})")
_HTML_CHANNEL_ID_RE = re.compile(
    r'"(?:channelId|externalId)"\s*:\s*"(UC[a-zA-Z0-9_-]{20,})"'
    r'|href="https?://(?:www\.)?youtube\.com/channel/(UC[a-zA-Z0-9_-]{20,})"'
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def _canonical_hash(url: str) -> str:
    return hashlib.sha256((url or "").strip().encode("utf-8")).hexdigest()


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(str(raw))
    text = _HTML_TAG_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _make_item(
    *,
    title: str,
    text: str,
    url: str,
    source_label: str,
    embed_url: str | None = None,
    thumbnail_url: str | None = None,
    metadata: dict | None = None,
) -> dict:
    clean_url = (url or "").strip()
    return {
        "title": (title or "").strip(),
        "text": (text or "").strip(),
        "url": clean_url,
        "embed_url": embed_url,
        "thumbnail_url": thumbnail_url,
        "source_label": (source_label or "").strip(),
        "source_hash": _canonical_hash(clean_url),
        "metadata": metadata if isinstance(metadata, dict) else {},
    }


def resolve_youtube_channel_id(url_or_handle: str) -> str | None:
    """Resolve a YouTube UC... channel ID from an ID, channel URL, or @handle."""
    raw = (url_or_handle or "").strip()
    if not raw:
        return None

    uc_match = _UC_ID_RE.match(raw)
    if uc_match:
        return uc_match.group(1)

    path_match = _CHANNEL_PATH_RE.search(raw)
    if path_match:
        return path_match.group(1)

    if raw.startswith("@"):
        target_url = f"https://www.youtube.com/{raw}"
    elif raw.startswith(("http://", "https://")):
        target_url = raw
    elif "youtube.com" in raw:
        target_url = f"https://{raw.lstrip('/')}"
    else:
        target_url = f"https://www.youtube.com/@{raw.lstrip('@')}"

    try:
        resp = requests.get(target_url, headers=_HEADERS, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        match = _HTML_CHANNEL_ID_RE.search(resp.text)
        if match:
            return match.group(1) or match.group(2)
    except Exception as exc:
        logger.warning("Failed to resolve YouTube channel ID for %s: %s", raw, exc)

    return None


def build_youtube_feed_urls(channel_id: str, source_type: str) -> list[str]:
    """Build ordered YouTube Atom feed URLs for standard, Shorts (UUSH), or Long (UULF) feeds."""
    cid = (channel_id or "").strip()
    if not cid.startswith("UC") or len(cid) < 4:
        return []

    suffix = cid[2:]
    if source_type == "youtube_shorts":
        return [
            f"https://www.youtube.com/feeds/videos.xml?playlist_id=UUSH{suffix}",
            f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
        ]
    if source_type == "youtube_long":
        return [
            f"https://www.youtube.com/feeds/videos.xml?playlist_id=UULF{suffix}",
            f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
        ]
    return [f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"]


def _fetch_youtube(source_type: str, source_url: str, resolved_url: str | None, limit: int) -> list[dict]:
    channel_id = resolve_youtube_channel_id(resolved_url or source_url)
    if not channel_id:
        return []

    feed_urls = build_youtube_feed_urls(channel_id, source_type)
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }

    for feed_url in feed_urls:
        try:
            resp = requests.get(feed_url, headers=_HEADERS, timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200 or not resp.content:
                continue
            root = ET.fromstring(resp.content)
        except Exception as exc:
            logger.warning("YouTube feed fetch failed (%s): %s", feed_url, exc)
            continue

        channel_title = (root.findtext("atom:title", default="", namespaces=ns) or "YouTube").strip()
        entries = root.findall("atom:entry", ns)
        if not entries:
            continue

        items: list[dict] = []
        for entry in entries[:limit]:
            video_id = (entry.findtext("yt:videoId", default="", namespaces=ns) or "").strip()
            title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
            if not video_id or not title:
                continue

            author = (entry.findtext("atom:author/atom:name", default="", namespaces=ns) or channel_title).strip()
            desc = (entry.findtext("media:group/media:description", default="", namespaces=ns) or "").strip()
            canonical_url = f"https://www.youtube.com/watch?v={video_id}"

            items.append(
                _make_item(
                    title=title,
                    text=desc[:800],
                    url=canonical_url,
                    embed_url=f"https://www.youtube-nocookie.com/embed/{video_id}",
                    thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                    source_label=author or "YouTube",
                    metadata={
                        "video_id": video_id,
                        "channel_id": channel_id,
                        "over_18": False,
                        "spoiler": False,
                        "source_label": author or "YouTube",
                    },
                )
            )
        if items:
            return items

    return []


def _fetch_hn_item(item_id: int) -> dict | None:
    try:
        resp = requests.get(
            f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json",
            headers=_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict) or data.get("deleted") or data.get("dead"):
            return None
        title = (data.get("title") or "").strip()
        if not title:
            return None
        url = (data.get("url") or f"https://news.ycombinator.com/item?id={item_id}").strip()
        text = _strip_html(data.get("text") or "")
        return _make_item(
            title=title,
            text=text[:800],
            url=url,
            source_label="Hacker News",
            metadata={
                "score": int(data.get("score") or 0),
                "over_18": False,
                "spoiler": False,
                "source_label": "Hacker News",
            },
        )
    except Exception:
        return None


def _fetch_hackernews(source_url: str, limit: int) -> list[dict]:
    lower = (source_url or "").lower()
    if "best" in lower:
        endpoint = "https://hacker-news.firebaseio.com/v0/beststories.json"
    elif "new" in lower:
        endpoint = "https://hacker-news.firebaseio.com/v0/newstories.json"
    else:
        endpoint = "https://hacker-news.firebaseio.com/v0/topstories.json"

    try:
        resp = requests.get(endpoint, headers=_HEADERS, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        ids = resp.json()
        if not isinstance(ids, list):
            return []
    except Exception as exc:
        logger.warning("Hacker News fetch failed (%s): %s", endpoint, exc)
        return []

    target_ids = [int(i) for i in ids[: max(limit, 1)] if isinstance(i, int)]
    if not target_ids:
        return []

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_fetch_hn_item, target_ids))
    return [item for item in results if item is not None][:limit]


def _fetch_devto(source_url: str, limit: int) -> list[dict]:
    api_url = f"https://dev.to/api/articles?per_page={max(1, min(limit, 20))}"
    raw = (source_url or "").strip()
    if "/t/" in raw:
        tag = raw.split("/t/", 1)[1].strip("/").split("/")[0]
        if tag:
            api_url += f"&tag={tag}"
    elif raw and not raw.startswith("http") and "dev.to" not in raw:
        api_url += f"&tag={raw.lstrip('#')}"

    try:
        resp = requests.get(api_url, headers=_HEADERS, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        articles = resp.json()
        if not isinstance(articles, list):
            return []
    except Exception as exc:
        logger.warning("Dev.to fetch failed (%s): %s", api_url, exc)
        return []

    items: list[dict] = []
    for art in articles[:limit]:
        if not isinstance(art, dict):
            continue
        title = (art.get("title") or "").strip()
        url = (art.get("url") or "").strip()
        if not title or not url:
            continue
        desc = (art.get("description") or "").strip()
        thumb = art.get("cover_image") or art.get("social_image") or None
        items.append(
            _make_item(
                title=title,
                text=desc[:800],
                url=url,
                thumbnail_url=thumb,
                source_label="Dev.to",
                metadata={
                    "score": int(art.get("public_reactions_count") or 0),
                    "tags": art.get("tag_list") or [],
                    "over_18": False,
                    "spoiler": False,
                    "source_label": "Dev.to",
                },
            )
        )
    return items


def _fetch_reddit(source_url: str, limit: int) -> list[dict]:
    raw = (source_url or "").strip()
    sub = ""
    if "/r/" in raw:
        sub = raw.split("/r/", 1)[1].strip("/").split("/")[0]
    elif raw.startswith("r/"):
        sub = raw[2:].strip("/").split("/")[0]
    elif raw and not raw.startswith("http"):
        sub = raw.strip("/")

    if not sub:
        return []

    endpoint = f"https://www.reddit.com/r/{sub}/hot.json?limit={max(limit * 2, 12)}"
    try:
        resp = requests.get(endpoint, headers=_HEADERS, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        payload = resp.json()
        children = payload.get("data", {}).get("children", [])
    except Exception as exc:
        logger.warning("Reddit fetch failed (%s): %s", endpoint, exc)
        return []

    items: list[dict] = []
    for child in children:
        post = child.get("data") if isinstance(child, dict) else None
        if not isinstance(post, dict):
            continue
        if post.get("over_18") or post.get("spoiler") or post.get("stickied"):
            continue
        title = (post.get("title") or "").strip()
        permalink = (post.get("permalink") or "").strip()
        url = f"https://www.reddit.com{permalink}" if permalink else (post.get("url") or "").strip()
        if not title or not url:
            continue

        selftext = (post.get("selftext") or "").strip()
        thumb = post.get("thumbnail")
        if not isinstance(thumb, str) or not thumb.startswith(("http://", "https://")):
            thumb = None

        subreddit_name = (post.get("subreddit") or sub).strip()
        label = f"r/{subreddit_name}"
        items.append(
            _make_item(
                title=title,
                text=selftext[:800],
                url=url,
                thumbnail_url=thumb,
                source_label=label,
                metadata={
                    "over_18": False,
                    "spoiler": False,
                    "score": int(post.get("score") or 0),
                    "subreddit": subreddit_name,
                    "source_label": label,
                },
            )
        )
        if len(items) >= limit:
            break

    return items


def _fetch_rss(source_url: str, resolved_url: str | None, limit: int) -> list[dict]:
    target = (resolved_url or source_url or "").strip()
    if not target:
        return []

    try:
        resp = requests.get(target, headers=_HEADERS, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as exc:
        logger.warning("RSS fetch failed (%s): %s", target, exc)
        return []

    domain_label = (urlparse(target).hostname or "RSS").replace("www.", "")
    items: list[dict] = []

    # RSS 2.0
    channel = root.find("channel")
    if channel is not None:
        feed_title = (channel.findtext("title") or domain_label).strip()
        for entry in channel.findall("item")[:limit]:
            title = _strip_html(entry.findtext("title") or "")
            link = (entry.findtext("link") or "").strip()
            desc = _strip_html(entry.findtext("description") or "")
            if not title or not link:
                continue

            thumb = None
            enclosure = entry.find("enclosure")
            if enclosure is not None and (enclosure.get("type") or "").startswith("image/"):
                thumb = enclosure.get("url")

            items.append(
                _make_item(
                    title=title,
                    text=desc[:800],
                    url=link,
                    thumbnail_url=thumb,
                    source_label=feed_title,
                    metadata={"over_18": False, "spoiler": False, "source_label": feed_title},
                )
            )
        return items

    # Atom
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    feed_title = _strip_html(root.findtext("atom:title", default="", namespaces=ns) or root.findtext("title") or "") or domain_label
    entries = root.findall("atom:entry", ns) or root.findall("entry")
    for entry in entries[:limit]:
        title = _strip_html(entry.findtext("atom:title", default="", namespaces=ns) or entry.findtext("title") or "")
        link = ""
        for link_el in entry.findall("atom:link", ns) or entry.findall("link"):
            rel = link_el.get("rel", "alternate")
            href = (link_el.get("href") or "").strip()
            if href and rel == "alternate":
                link = href
                break
            if href and not link:
                link = href
        summary = _strip_html(
            entry.findtext("atom:summary", default="", namespaces=ns)
            or entry.findtext("atom:content", default="", namespaces=ns)
            or entry.findtext("summary")
            or entry.findtext("content")
            or ""
        )
        if not title or not link:
            continue

        items.append(
            _make_item(
                title=title,
                text=summary[:800],
                url=link,
                source_label=feed_title,
                metadata={"over_18": False, "spoiler": False, "source_label": feed_title},
            )
        )

    return items


def fetch_source_items(
    source_type: str,
    source_url: str,
    resolved_url: str | None = None,
    limit: int = 8,
) -> list[dict]:
    """Fetch normalized items for a curator source without API keys."""
    stype = (source_type or "").strip().lower()
    try:
        if stype in ("youtube", "youtube_shorts", "youtube_long"):
            return _fetch_youtube(stype, source_url, resolved_url, limit)
        if stype == "hackernews":
            return _fetch_hackernews(source_url, limit)
        if stype == "devto":
            return _fetch_devto(source_url, limit)
        if stype == "reddit":
            return _fetch_reddit(source_url, limit)
        if stype == "rss":
            return _fetch_rss(source_url, resolved_url, limit)
        logger.warning("Unsupported source_type: %s", stype)
        return []
    except Exception as exc:
        logger.warning("Unexpected error fetching %s (%s): %s", stype, source_url, exc)
        return []
