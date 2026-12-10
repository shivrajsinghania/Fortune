"""Zero-tolerance 3-layer safety gatekeeper for curated content."""

import re
import unicodedata
from urllib.parse import urlparse

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad]")
_REDDIT_SUB_RE = re.compile(r"(?:^|/)r/([a-zA-Z0-9_]+)", re.IGNORECASE)

_NSFW_DOMAINS = frozenset({
    "pornhub.com",
    "xvideos.com",
    "xnxx.com",
    "onlyfans.com",
    "fansly.com",
    "chaturbate.com",
    "stripchat.com",
    "redtube.com",
    "youporn.com",
    "xhamster.com",
    "brazzers.com",
    "rule34.xxx",
    "nhentai.net",
    "e-hentai.org",
    "liveleak.com",
    "bestgore.com",
    "stake.com",
    "bet365.com",
    "1xbet.com",
    "draftkings.com",
    "fanduel.com",
    "dream11.com",
    "parimatch.com",
})

_NSFW_SUBREDDIT_EXACT = frozenset({
    "nsfw",
    "nsfl",
    "gonewild",
    "realgirls",
    "hentai",
    "rule34",
    "porn",
    "pornvids",
    "watchpeopledie",
    "gore",
    "thirsttrap",
    "onlyfans",
    "celebhub",
    "rateme",
    "amihot",
    "sportsbook",
    "gambling",
    "problemgambling",
})

_NSFW_SUBREDDIT_SUBSTRINGS = (
    "nsfw",
    "nsfl",
    "porn",
    "hentai",
    "gonewild",
    "onlyfans",
    "rule34",
    "gore",
    "thirst",
)

# Word-boundary regexes for English & Hinglish unsafe categories.
# Carefully scoped to avoid false positives on normal tech words (e.g. class, assembly, pass, asset).
_UNSAFE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "adult_nsfw",
        re.compile(
            r"\b(?:"
            r"porn|pornography|pornhub|xvideos|xnxx|xxx|nsfw|nsfl|hentai|onlyfans|fansly|"
            r"nude|nudes|naked|erotic|erotica|sexting|blowjob|handjob|masturbat\w*|orgasm|"
            r"dildo|vibrator|bdsm|fetish|camgirl|camboy|stripper|striptease|escort|"
            r"prostitut\w*|brothel|milf|lingerie|bikini\s+haul|thirst\s*trap|upskirt|"
            r"deepfake\s+nude|boobs|tits|titties|pussy|vagina|penis|cock|dick|cumshot|"
            r"ejaculat\w*|whore|slut|horny|uncensored\s+nude|"
            r"ullu\s+web|altbalaji|desi\s+bhabhi|bhabhi\s+hot|sexy\s+video|suhagrat|chudai"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "profanity",
        re.compile(
            r"\b(?:"
            r"fuck\w*|motherfuck\w*|bullshit|shit\w*|bitch\w*|asshole|dumbass|jackass|"
            r"bastard|cunt|twat|wanker|prick|dipshit|"
            r"chut|choot|lund|lauda|lawda|ga?nd|ga?ndu|bhosdike|bsdk|madarchod|"
            r"be?henchod|chodu|chodna|randi|raand|kamina|kamine|harami|haramzada|"
            r"muth|hilana"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "hate_speech",
        re.compile(
            r"\b(?:"
            r"nigger|nigga|faggot|dyke|tranny|retard(?:ed)?|kike|spic|chink|wetback|paki|"
            r"white\s+supremac\w*|neo-?nazi|heil\s+hitler"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "gore_violence",
        re.compile(
            r"\b(?:"
            r"beheading|beheaded|decapitat\w*|dismember\w*|bestgore|snuff\s+film|"
            r"mass\s+shooting|suicide|self-?harm|kill\s+yourself|kys|"
            r"rape|raping|rapist|molest\w*|pedophil\w*|paedophil\w*|child\s+porn|csam"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "gambling",
        re.compile(
            r"\b(?:"
            r"casino|sportsbook|sports\s+betting|online\s+betting|betting\s+app|"
            r"slot\s+machine|jackpot\s+slots|roulette|poker\s+bonus|gambl\w*|"
            r"satta|matka|satta\s+king|teen\s+patti|rummy\s+cash|fantasy\s+cricket\s+win|"
            r"promo\s+code\s+bet|1xbet|betway"
            r")\b",
            re.IGNORECASE,
        ),
    ),
)

# High-confidence obfuscated patterns (e.g. f*u*c*k, p.o.r.n, n$fw)
_OBFUSCATED_TERMS = (
    "porn",
    "nsfw",
    "hentai",
    "onlyfans",
    "fuck",
    "motherfucker",
    "bitch",
    "cunt",
    "nigger",
    "faggot",
    "madarchod",
    "bhenchod",
    "bhosdike",
)
_OBFUSCATED_RE = re.compile(
    r"\b(?:"
    + "|".join(
        r"[\W_]*".join(re.escape(ch) for ch in term)
        for term in _OBFUSCATED_TERMS
    )
    + r")\b",
    re.IGNORECASE,
)

_LEET_MAP = str.maketrans({
    "@": "a",
    "0": "o",
    "1": "i",
    "3": "e",
    "$": "s",
    "5": "s",
    "7": "t",
    "!": "i",
})


def _clean_text(value: str) -> str:
    if not value:
        return ""
    text = _ZERO_WIDTH_RE.sub("", str(value))
    text = unicodedata.normalize("NFKC", text)
    return text


def _extract_domain(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url if "://" in url else f"https://{url}")
        host = (parsed.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""


def _check_domain_and_subreddit(url: str, metadata: dict | None) -> str | None:
    domain = _extract_domain(url)
    if domain:
        for bad_domain in _NSFW_DOMAINS:
            if domain == bad_domain or domain.endswith(f".{bad_domain}"):
                return f"blocked_domain:{bad_domain}"

    subreddit = ""
    if isinstance(metadata, dict) and metadata.get("subreddit"):
        subreddit = str(metadata["subreddit"]).strip().lower()
    elif url:
        match = _REDDIT_SUB_RE.search(url)
        if match:
            subreddit = match.group(1).strip().lower()

    if subreddit:
        if subreddit in _NSFW_SUBREDDIT_EXACT:
            return f"blocked_subreddit:{subreddit}"
        for sub_kw in _NSFW_SUBREDDIT_SUBSTRINGS:
            if sub_kw in subreddit:
                return f"blocked_subreddit:{subreddit}"
    return None


def is_content_safe(
    title: str,
    text: str,
    url: str,
    metadata: dict | None = None,
    blocked_patterns: list[str] | tuple[str, ...] | set[str] | None = None,
) -> tuple[bool, str]:
    """Check whether content passes the 3-layer safety gatekeeper.

    Returns (True, "ok") when safe, or (False, reason) when rejected.
    """
    meta = metadata if isinstance(metadata, dict) else {}

    # Layer 1: Metadata flags
    if meta.get("over_18"):
        return False, "metadata:over_18"
    if meta.get("nsfw"):
        return False, "metadata:nsfw"
    if meta.get("spoiler"):
        return False, "metadata:spoiler"

    clean_title = _clean_text(title or "")
    clean_body = _clean_text(text or "")
    clean_url = _clean_text(url or "")
    source_label = _clean_text(str(meta.get("source_label") or ""))

    # Layer 2: Domain / subreddit & user-defined blocked patterns
    domain_reason = _check_domain_and_subreddit(clean_url, meta)
    if domain_reason:
        return False, domain_reason

    if blocked_patterns:
        haystack = f"{clean_url}\n{clean_title}\n{clean_body}\n{source_label}".lower()
        domain = _extract_domain(clean_url)
        for raw_pat in blocked_patterns:
            pat = (raw_pat or "").strip().lower()
            if not pat:
                continue
            if pat in haystack or (domain and (domain == pat or domain.endswith(f".{pat}"))):
                return False, f"blocked_pattern:{pat}"

    # Layer 3: Keyword & obfuscation regex checks
    combined = f"{clean_title}\n{clean_body}"
    for category, pattern in _UNSAFE_PATTERNS:
        match = pattern.search(combined)
        if match:
            return False, f"keyword:{category}:{match.group(0).lower()}"

    # Check obfuscated / leetspeak variants (only where separators or leet chars are used)
    de_leeted = combined.translate(_LEET_MAP)
    obf_match = _OBFUSCATED_RE.search(de_leeted)
    if obf_match:
        return False, f"obfuscated:{obf_match.group(0).lower()}"

    return True, "ok"


def validate_ai_item(
    item: dict,
    blocked_patterns: list[str] | tuple[str, ...] | set[str] | None = None,
) -> tuple[bool, str]:
    """Default-deny validation for AI-curated items."""
    if not isinstance(item, dict):
        return False, "invalid_item_type"

    if item.get("safety_pass") is not True:
        return False, "ai_safety_rejected"

    title = str(item.get("title") or "")
    caption = str(item.get("caption") or "")
    takeaway = str(item.get("key_takeaway") or "")
    url = str(item.get("source_url") or item.get("url") or "")
    meta = {"source_label": item.get("source_label")}

    return is_content_safe(
        title=title,
        text=f"{caption}\n{takeaway}",
        url=url,
        metadata=meta,
        blocked_patterns=blocked_patterns,
    )
