#!/usr/bin/env python3
"""Haalt het AI-nieuws van de dag op en schrijft docs/data/news.json + archief.

Alleen Python-stdlib: geen dependencies, dus de GitHub Action heeft geen pip nodig.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "docs" / "data"
ARCHIVE_DIR = DATA_DIR / "archive"
AMSTERDAM = ZoneInfo("Europe/Amsterdam")

NOW = datetime.now(timezone.utc)
MAX_AGE_HOURS = 96
FUTURE_TOLERANCE_HOURS = 12
MAX_TOTAL_ITEMS = 180
ARCHIVE_KEEP = 30

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# ---------------------------------------------------------------------------
# Bronnen
# ---------------------------------------------------------------------------
# weight: redactie-gewicht voor de rangschikking; priority: dedupe-voorrang
# (0 = directe feed, 1 = Hacker News, 2 = Google Nieuws)
SOURCES = [
    {
        "id": "techcrunch", "name": "TechCrunch", "weight": 1.0, "lang": "en",
        "type": "rss", "limit": 20,
        "url": "https://techcrunch.com/category/artificial-intelligence/feed/",
        "homepage": "https://techcrunch.com/category/artificial-intelligence/",
    },
    {
        "id": "theverge", "name": "The Verge", "weight": 0.95, "lang": "en",
        "type": "rss", "limit": 15,
        "url": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        "homepage": "https://www.theverge.com/ai-artificial-intelligence",
    },
    {
        "id": "arstechnica", "name": "Ars Technica", "weight": 0.95, "lang": "en",
        "type": "rss", "limit": 20, "max_age": 144,
        "url": "https://arstechnica.com/ai/feed/",
        "homepage": "https://arstechnica.com/ai/",
    },
    {
        "id": "technologyreview", "name": "MIT Technology Review", "weight": 1.0, "lang": "en",
        "type": "rss", "limit": 15, "max_age": 144,
        "url": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
        "homepage": "https://www.technologyreview.com/topic/artificial-intelligence/",
    },
    {
        "id": "wired", "name": "WIRED", "weight": 0.9, "lang": "en",
        "type": "rss", "limit": 15,
        "url": "https://www.wired.com/feed/tag/ai/latest/rss",
        "homepage": "https://www.wired.com/tag/ai/",
    },
    {
        "id": "thedecoder", "name": "The Decoder", "weight": 0.85, "lang": "en",
        "type": "rss", "limit": 20,
        "url": "https://the-decoder.com/feed/",
        "homepage": "https://the-decoder.com/",
    },
    {
        "id": "marktechpost", "name": "MarkTechPost", "weight": 0.75, "lang": "en",
        "type": "rss", "limit": 12,
        "url": "https://www.marktechpost.com/feed/",
        "homepage": "https://www.marktechpost.com/",
    },
    {
        "id": "openai", "name": "OpenAI", "weight": 1.0, "lang": "en",
        "type": "rss", "limit": 10, "max_age": 240,
        "url": "https://openai.com/news/rss.xml",
        "homepage": "https://openai.com/news/",
    },
    {
        "id": "huggingface", "name": "Hugging Face", "weight": 0.85, "lang": "en",
        "type": "rss", "limit": 12, "max_age": 240,
        "url": "https://huggingface.co/blog/feed.xml",
        "homepage": "https://huggingface.co/blog",
    },
    {
        "id": "arxiv", "name": "arXiv cs.AI", "weight": 0.9, "lang": "en",
        "type": "rss", "limit": 15,
        "url": "http://export.arxiv.org/api/query?search_query=cat:cs.AI&sortBy=submittedDate&sortOrder=descending&max_results=25",
        "homepage": "https://arxiv.org/list/cs.AI/recent",
    },
    {
        "id": "bing-nl", "name": "Bing Nieuws NL", "weight": 0.65, "lang": "nl",
        "type": "bing", "limit": 28,
        "queries": ["kunstmatige intelligentie", "generatieve AI", "OpenAI AI"],
        "url": "https://www.bing.com/news/search?q=kunstmatige+intelligentie&format=rss&setlang=nl&cc=NL",
        "homepage": "https://www.bing.com/news/search?q=kunstmatige+intelligentie",
    },
    {
        "id": "bing-en", "name": "Bing News", "weight": 0.65, "lang": "en",
        "type": "bing", "limit": 32,
        "queries": ["artificial intelligence", "OpenAI", "Anthropic Claude", "Google Gemini AI"],
        "url": "https://www.bing.com/news/search?q=artificial+intelligence&format=rss&setlang=en&cc=US",
        "homepage": "https://www.bing.com/news/search?q=artificial+intelligence",
    },
    {
        "id": "hackernews", "name": "Hacker News", "weight": 0.85, "lang": "en",
        "type": "hn", "limit": 18, "min_points": 15,
        "url": "https://news.ycombinator.com/",
        "homepage": "https://news.ycombinator.com/",
    },
]

CATEGORIES = ["Onderzoek", "Producten", "Bedrijven", "Beleid", "Samenleving", "Open source", "Overig"]

CAT_PATTERNS = {
    "Open source": [
        (r"\bopen[- ]source\b", 3), (r"\bopen[- ]weights?\b", 3.5), (r"\bhugging ?face\b", 2),
        (r"\bgithub\b", 2), (r"\b(llama|mistral|qwen|deepseek|gemma|phi-\d|stable diffusion)\b", 2),
        (r"\bapache[- ]2\b", 2), (r"\bweights\b", 1), (r"\bself[- ]host\w*\b", 1.5),
        (r"\bopen model\b|\bopen-source model\b|\bbroncode\b|\bsource code\b|\blokaal draaien\b", 2),
        (r"\b(local (ai|llm|model)|on-device|on device)\b", 1),
    ],
    "Onderzoek": [
        (r"\b(research|researchers|study|studies|paper|papers|benchmark|benchmarks|dataset|datasets|scientists?|breakthrough|state[- ]of[- ]the[- ]art|sota|arxiv|peer[- ]review\w*|experiment\w*|discovery|discovers?|mathematical|equation|theorem|proof)\b", 2),
        (r"\b(onderzoek\w*|studie|wetenschap\w*|doorbraak|benchmark|experiment\w*|ontdekking|wiskundig\w*|raadsel|vergelijking)\b", 2),
        (r"\b(neurons?|transformer|diffusion|reinforcement learning|fine[- ]tun\w*|training|algorithm\w*|algoritme\w*|technique|methode|method)\b", 1),
        (r"\b(universiteit|university|professor|onderzoekers?)\b", 2),
    ],
    "Beleid": [
        (r"\b(regulat\w*|laws?|courts?|judges?|lawsuit|sues?|sued|ban|bans|banned|blocked|bills?|copyright|privacy|antitrust|policy|policymakers|senate|congress|white house|eu ai act|ai act|gdpr|dma|fined?|investigation|probe|settlement|tariff\w*|election\w*|watchdog|military|defen[cs]e|sanctions?)\b", 2),
        (r"\b(wet|wetsvoorstel|wetgeving|rechtbank|rechter\w*|verbod|verbiedt|verbieden|overheid|regering|minister\w*|toezichthouder|toezicht|auteursrecht|privacy|aanklacht|boete|verkiezing\w*|leger|defensie|oorlog|sancties|verplicht\w*)\b", 2),
        (r"\b(europese unie|parlement|politiek|politici|regels|rules|requirements?)\b", 1.5),
    ],
    "Bedrijven": [
        (r"\b(funding|fundrais\w*|raises?|raised|valuation|acquires?|acquired|acquisition|ipo|revenue|profit|layoffs?|hires?|appoints?|ceo|cfo|invest\w*|merger|deal|stake|shares?|partnership|contract|customers?|competition|competitors?|market)\b", 2),
        (r"\b(miljard\w*|miljoen|overname|investeert|investment|omzet|winst|waardering|ontslagen|aandeel\w*|belegger\w*|beurs|concurrent\w*|klanten|opdracht|samenwerking|overeenkomst|prijs|prijzen|kosten)\b", 2),
        (r"\b(billion|million|\$\d+\s?(b|m|bn)|€\s?\d+)\b", 1.5),
    ],
    "Producten": [
        (r"\b(launch\w*|releas\w*|unveil\w*|introduc\w*|rolls? out|roll-out|new feature|update|upgrade|app|tool|plugin|assistant|chatbot|api|agent\w*|integration|beta|available|now live|gets|adds|adding|brings|expands|smartphone)\b", 1.8),
        (r"\b(lanceert|introduceert|beschikbaar|nieuwe functie|update|upgrade|tool|app|applicatie|assistent|chatbot|krijgt|voegt toe|brengt|uitrol|vernieuwt|vernieuwd|gratis)\b", 1.8),
        (r"\b(model|models|chatgpt|gemini|copilot|claude|grok)\b", 1.2),
        (r"\b(ai-chatbot|ai-tool|ai-agent|ai-app|zoekmachine|browser|platform)\b", 1.5),
    ],
    "Samenleving": [
        (r"\b(opinion|essays?|ethic\w*|jobs?|workers?|education|schools?|health\w*|safety|risks?|impact|culture|art\w*|interviews?|podcast|society|human\w*|relationship\w*|worries|worry|warning|criticism|critics?|fear\w*|experts?|people)\b", 1.6),
        (r"\b(ethiek|samenleving|onderwijs|gezondheid|zorg|veiligheid|risico'?s?|banen|baan|werk|interview|opinie|cultuur|mens\w*|gevaar|zorgen|waarschuwing|kritiek|angst|expert\w*|professor|topman|mensen|kinderen|jongeren|deepfake\w*|misbruik)\b", 1.6),
    ],
}
CAT_ORDER = ["Open source", "Onderzoek", "Beleid", "Bedrijven", "Producten", "Samenleving"]

TITLE_KEYWORDS = [
    (r"\b(openai|chatgpt|anthropic|claude|google deepmind|deepmind|gemini|gpt-\d|llama|mistral|grok|qwen|deepseek|hugging face)\b", 2.5),
    (r"\b(launch\w*|releas\w*|unveil\w*|introduc\w*|announc\w*|lanc\w*|introduce\w*)\b", 2.0),
    (r"\b(funding|raises?|valuation|acquires?|acquisition|ipo|miljard|overname)\b", 1.5),
    (r"\b(regulat\w*|lawsuit|sues?|ban|banned|ai act|court|copyright|verbod|rechtbank)\b", 1.5),
    (r"\b(breakthrough|benchmark|state[- ]of[- ]the[- ]art|sota|first|primeur|doorbraak)\b", 1.5),
]

BOILERPLATE = [
    r"The post .{3,140}? appeared first on .{2,80}?\.?$",
    r"Continue reading\.{0,3}$",
    r"Read more\.{0,3}$",
    r"Lees meer\.{0,3}$",
    r"Article URL: .*$",
    r"Comments URL: .*$",
    r"Points: \d+$",
    r"# Comments: \d+$",
]


# ---------------------------------------------------------------------------
# Netwerk
# ---------------------------------------------------------------------------
def fetch(url: str, attempts: int = 2, timeout: int = 25) -> bytes:
    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml, */*",
                    "Accept-Language": "nl-NL,nl;q=0.9,en;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"fetch mislukt ({type(last_err).__name__}: {last_err})")


# ---------------------------------------------------------------------------
# Tekst- en datumhulpjes
# ---------------------------------------------------------------------------
def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def sanitize_xml(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    # Sommige feeds嵌入 raw <script> in CDATA-loze velden; verwijder die.
    text = re.sub(r"(?is)<script[^>]*>.*?</script\s*>", " ", text)
    text = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", text)
    return text.encode("utf-8")


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(html.unescape(s))
    s = s.replace("\xa0", " ").replace("\u200b", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def summarize(text: str | None, limit: int = 260) -> str:
    s = strip_html(text)
    for pat in BOILERPLATE:
        s = re.sub(pat, "", s, flags=re.I).strip()
    s = re.sub(r"^Abstract:\s*", "", s)
    if len(s) < 40:
        return ""
    if len(s) <= limit:
        return s
    cut = s[:limit]
    # Knip bij voorkeur op een zinseinde in de tweede helft.
    sentence = cut.rfind(". ")
    if sentence > limit * 0.55:
        return cut[: sentence + 1].strip()
    return cut.rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        pass
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def clean_url(url: str | None) -> str:
    if not url:
        return ""
    url = html.unescape(url.strip())
    try:
        parts = urllib.parse.urlsplit(url)
    except Exception:  # noqa: BLE001
        return url
    if parts.scheme not in ("http", "https"):
        return ""
    query = [
        (k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if not re.match(r"^(utm_|fbclid|gclid|mc_cid|mc_eid|ref_?src|ito$|oc$|hl$|gl$|ceid$)", k.lower())
    ]
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parts.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit((parts.scheme, netloc, path, urllib.parse.urlencode(query), ""))


def normalize_title(title: str) -> str:
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    s = s.lower()
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def is_good_image(url: str | None) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    u = url.lower()
    if re.search(r"(pixel|tracker|doubleclick|feedburner|gravatar|spacer|stats\.|analytics|1x1|badge|logo)", u):
        return False
    return True


def classify(title: str, summary: str) -> str:
    text = f"{title} {summary}".lower()
    scores = {cat: 0.0 for cat in CAT_ORDER}
    for cat, patterns in CAT_PATTERNS.items():
        for pat, weight in patterns:
            hits = len(re.findall(pat, text, flags=re.I))
            scores[cat] += min(hits, 3) * weight
    best = max(CAT_ORDER, key=lambda c: (scores[c], -CAT_ORDER.index(c)))
    if scores[best] <= 0:
        return "Overig"
    return best


def score_item(item: dict, age_hours: float, position: int, source_weight: float) -> float:
    recency = max(0.0, 1 - age_hours / MAX_AGE_HOURS) * 12.0
    position_bonus = max(0.0, 3.0 - position * 0.3)
    title = item["title"].lower()
    kw = 0.0
    for pat, weight in TITLE_KEYWORDS:
        if re.search(pat, title, flags=re.I):
            kw += weight
    hn_bonus = 0.0
    if item.get("points"):
        hn_bonus = min(4.5, math.log10(item["points"] + 1) * 2.0)
    return round(source_weight * 10 + recency + position_bonus + min(kw, 8.0) + hn_bonus, 2)


# ---------------------------------------------------------------------------
# Feedparsers
# ---------------------------------------------------------------------------
def child(el: ET.Element, name: str) -> ET.Element | None:
    target = name.lower()
    for c in el:
        if local_name(c.tag).lower() == target:
            return c
    return None


def child_text(el: ET.Element, *names: str) -> str:
    for name in names:
        c = child(el, name)
        if c is not None and c.text and c.text.strip():
            return c.text.strip()
    return ""


def extract_image(el: ET.Element, content_html: str, allow_html_scan: bool = True) -> str | None:
    for c in el.iter():
        tag = local_name(c.tag)
        if tag in ("content", "thumbnail"):
            url = c.get("url")
            medium = (c.get("medium") or "").lower()
            typ = (c.get("type") or "").lower()
            if url and (tag == "thumbnail" or medium == "image" or typ.startswith("image")):
                if is_good_image(url):
                    return c.get("url")
        elif tag == "enclosure":
            url = c.get("url") or ""
            typ = (c.get("type") or "").lower()
            if url and (typ.startswith("image") or re.search(r"\.(jpe?g|png|webp)(\?|$)", url, re.I)):
                if is_good_image(url):
                    return c.get("url")
    if allow_html_scan and content_html:
        m = re.search(r"<img[^>]+src=[\"']([^\"']+)[\"']", content_html, re.I)
        if m and is_good_image(m.group(1)):
            return html.unescape(m.group(1))
    return None


def parse_feed(raw: bytes, cfg: dict) -> list[dict]:
    root = ET.fromstring(sanitize_xml(raw))
    parsed: list[tuple[dict, int]] = []

    if local_name(root.tag) == "feed":
        entries = [e for e in root.iter() if local_name(e.tag) == "entry"]
        for position, entry in enumerate(entries):
            title = strip_html(child_text(entry, "title"))
            href = ""
            for link in (c for c in entry if local_name(c.tag) == "link"):
                if link.get("href") and link.get("rel", "alternate") == "alternate":
                    href = link.get("href")
                    break
            if not href:
                for link in (c for c in entry if local_name(c.tag) == "link"):
                    if link.get("href"):
                        href = link.get("href")
                        break
            content_el = child(entry, "content")
            summary_el = child(entry, "summary")
            content_html = (content_el.text if content_el is not None and content_el.text else "") or (
                summary_el.text if summary_el is not None and summary_el.text else ""
            )
            raw_summary = ""
            if summary_el is not None and summary_el.text:
                raw_summary = summary_el.text
            elif content_el is not None and content_el.text:
                raw_summary = content_el.text
            date = parse_date(child_text(entry, "published", "updated"))
            image = extract_image(entry, content_html)
            parsed.append(({
                "title": title, "url": clean_url(href), "summary": summarize(raw_summary),
                "published": date, "image": image, "position": position,
            }, position))
    else:
        entries = [e for e in root.iter() if local_name(e.tag) == "item"]
        for position, entry in enumerate(entries):
            title = strip_html(child_text(entry, "title"))
            href = ""
            for c in entry:
                if local_name(c.tag) == "link":
                    if c.text and c.text.strip():
                        href = c.text.strip()
                        break
                    if c.get("href") and c.get("rel", "alternate") == "alternate":
                        href = c.get("href")
                        break
            if not href:
                guid = child_text(entry, "guid")
                if guid.startswith("http"):
                    href = guid
            content_html = child_text(entry, "encoded", "content") or child_text(entry, "description")
            raw_summary = child_text(entry, "description") or child_text(entry, "encoded")
            date = parse_date(child_text(entry, "pubDate", "date", "published", "updated"))
            image = extract_image(entry, content_html)
            parsed.append(({
                "title": title, "url": clean_url(href), "summary": summarize(raw_summary),
                "published": date, "image": image, "position": position,
            }, position))

    out: list[dict] = []
    max_age = cfg.get("max_age", MAX_AGE_HOURS)
    for item, position in parsed:
        if not item["title"] or not item["url"]:
            continue
        published = item["published"]
        if published is None:
            continue
        age_hours = (NOW - published).total_seconds() / 3600
        if age_hours > max_age or age_hours < -FUTURE_TOLERANCE_HOURS:
            continue
        item["age_hours"] = max(0.0, age_hours)
        item["position"] = position
        out.append(item)
        if len(out) >= cfg.get("limit", 25):
            break
    return out


def fetch_bing(cfg: dict) -> list[dict]:
    """Bing News RSS: directe artikellinks, samenvatting en soms een beeld."""
    out: list[dict] = []
    queries = cfg.get("queries") or [cfg["name"]]
    per_query = max(8, cfg.get("limit", 30) // max(1, len(queries)) + 4)
    for qi, query in enumerate(queries):
        params = urllib.parse.urlencode({
            "q": query, "format": "rss", "setlang": cfg["lang"],
            "cc": "NL" if cfg["lang"] == "nl" else "US",
        })
        root = ET.fromstring(sanitize_xml(fetch(f"https://www.bing.com/news/search?{params}")))
        count = 0
        for position, entry in enumerate(e for e in root.iter() if local_name(e.tag).lower() == "item"):
            title = strip_html(child_text(entry, "title"))
            publisher = re.sub(r"\s+on MSN$", "", strip_html(child_text(entry, "Source")))
            if publisher:
                for sep in (" | ", " - "):
                    suffix = sep + publisher
                    if title.endswith(suffix):
                        title = title[: -len(suffix)].strip()
                        break
            link = child_text(entry, "link")
            if "bing.com/news/apiclick" in link:
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)
                link = (qs.get("url") or [""])[0] or link
            published = parse_date(child_text(entry, "pubDate"))
            if not title or not link or published is None:
                continue
            age_hours = (NOW - published).total_seconds() / 3600
            if age_hours > MAX_AGE_HOURS or age_hours < -FUTURE_TOLERANCE_HOURS:
                continue
            image = child_text(entry, "Image")
            if not is_good_image(image):
                image = None
            elif image.startswith("http://"):
                image = "https://" + image[len("http://"):]
            out.append({
                "title": title,
                "url": clean_url(link) or link.strip(),
                "summary": summarize(child_text(entry, "description")),
                "published": published,
                "image": image,
                "publisher": publisher or cfg["name"],
                "age_hours": max(0.0, age_hours),
                "position": qi * 100 + position,
            })
            count += 1
            if count >= per_query:
                break
    out.sort(key=lambda i: i["published"], reverse=True)
    return out[: cfg.get("limit", 30)]


def fetch_hn(cfg: dict) -> list[dict]:
    since = int((NOW - timedelta(hours=MAX_AGE_HOURS)).timestamp())
    min_points = cfg.get("min_points", 15)
    hits: dict[str, dict] = {}
    for query in ("AI", "LLM", "OpenAI", "Anthropic"):
        url = (
            "https://hn.algolia.com/api/v1/search?"
            f"query={urllib.parse.quote(query)}&tags=story"
            f"&numericFilters=created_at_i>{since},points>{min_points}"
            "&hitsPerPage=40"
        )
        try:
            payload = json.loads(fetch(url))
        except Exception as exc:  # noqa: BLE001
            print(f"  ! HN query '{query}' faalde: {exc}", file=sys.stderr)
            continue
        for hit in payload.get("hits", []):
            hits[hit["objectID"]] = hit

    title_re = re.compile(
        r"\b(AI|A\.I\.|LLM|GPT|ChatGPT|OpenAI|Anthropic|Claude|Gemini|DeepMind|Llama|Mistral|"
        r"Copilot|agentic|machine learning|neural|transformer|diffusion|hugging ?face|Qwen|DeepSeek)\b",
        re.I,
    )
    out: list[dict] = []
    sorted_hits = sorted(hits.values(), key=lambda h: (h.get("points") or 0), reverse=True)
    for position, hit in enumerate(sorted_hits):
        title = strip_html(hit.get("title") or "")
        if not title or not title_re.search(title):
            continue
        if re.match(r"^(ask hn|who is hiring|who wants to be hired|freelancer)", title, re.I):
            continue
        published = parse_date(hit.get("created_at"))
        if published is None:
            continue
        age_hours = (NOW - published).total_seconds() / 3600
        if age_hours > MAX_AGE_HOURS or age_hours < 0:
            continue
        url = clean_url(hit.get("url")) or f"https://news.ycombinator.com/item?id={hit['objectID']}"
        out.append({
            "title": title,
            "url": url,
            "summary": "",
            "published": published,
            "image": None,
            "points": hit.get("points") or 0,
            "comments": hit.get("num_comments") or 0,
            "age_hours": age_hours,
            "position": position,
        })
        if len(out) >= cfg.get("limit", 18):
            break
    return out


# ---------------------------------------------------------------------------
# Verzamelen, dedupliceren, rangschikken
# ---------------------------------------------------------------------------
def collect() -> tuple[list[dict], list[dict], list[dict]]:
    raw_items: list[dict] = []
    source_stats: list[dict] = []
    for cfg in SOURCES:
        started = time.time()
        try:
            if cfg["type"] == "hn":
                items = fetch_hn(cfg)
            elif cfg["type"] == "bing":
                items = fetch_bing(cfg)
            else:
                items = parse_feed(fetch(cfg["url"]), cfg)
            status = "ok"
        except Exception as exc:  # noqa: BLE001
            items = []
            status = "error"
            print(f"  ! {cfg['name']}: {exc}", file=sys.stderr)
        elapsed = round(time.time() - started, 1)
        source_stats.append({
            "id": cfg["id"], "name": cfg["name"], "status": status,
            "count": len(items), "seconds": elapsed,
        })
        print(f"  {cfg['name']:<24} {len(items):>3} items  ({status}, {elapsed}s)")
        for item in items:
            publisher = item.pop("publisher", None)
            item["sourceId"] = cfg["id"]
            item["source"] = publisher or cfg["name"]
            item["language"] = cfg["lang"]
            item["priority"] = 2 if cfg["type"] == "bing" else (1 if cfg["type"] == "hn" else 0)
            item["sourceWeight"] = cfg["weight"]
            item["score"] = score_item(item, item["age_hours"], item.get("position", 0), cfg["weight"])
            item["category"] = classify(item["title"], item.get("summary", ""))
            raw_items.append(item)
    return raw_items, source_stats, []


STOP_WORDS = set(
    "the a an in on of to for and or with from by at as is are was were be been it its this that "
    "new how why what who will can could has have had after over into than about more most says say said "
    "you your they their we our he she his her not but all one two just also now out up off".split()
)
TOKEN_SYNONYMS = {
    "cryptanalysis": "encrypt", "cryptography": "encrypt", "cryptographic": "encrypt",
    "codebreaking": "encrypt", "encryption": "encrypt", "cryptography,": "encrypt",
    "restricts": "block", "restrict": "block", "blocking": "block", "blocks": "block",
    "stops": "block", "stop": "block", "stopping": "block", "prevent": "block",
    "preventing": "block", "limits": "block", "limiting": "block", "curb": "block",
    "adds": "add", "adding": "add", "rolls": "add", "unveils": "add", "introduces": "add",
    "launches": "launch", "launched": "launch", "releases": "launch", "released": "launch",
    "introducing": "launch", "unveiled": "launch", "announces": "launch", "announced": "launch",
    "models": "model", "chips": "chip", "agents": "agent", "tools": "tool", "apps": "app",
}


def title_tokens(title: str) -> set[str]:
    words = normalize_title(title).split()
    tokens = set()
    for w in words:
        if w in STOP_WORDS or len(w) < 2:
            continue
        tokens.add(TOKEN_SYNONYMS.get(w, w))
    return tokens


def dedupe(items: list[dict]) -> list[dict]:
    """Houd bij (bijna-)duplicaten het directe bronitem boven Google Nieuws/HN."""
    import difflib

    ordered = sorted(items, key=lambda i: (i["priority"], -i["score"]))
    kept: list[dict] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()

    for item in ordered:
        url = item["url"]
        if url in seen_urls:
            continue
        norm = normalize_title(item["title"])
        if len(norm) < 12 or norm in seen_titles:
            continue
        tokens = title_tokens(item["title"])
        duplicate = False
        for existing in kept[-180:]:
            other_tokens = existing["_tokens"]
            if not tokens or not other_tokens:
                continue
            inter = len(tokens & other_tokens)
            if inter >= 3 and inter / max(1, min(len(tokens), len(other_tokens))) >= 0.62:
                duplicate = True
                break
            if abs(len(existing["_norm"]) - len(norm)) <= 20 and difflib.SequenceMatcher(None, norm, existing["_norm"]).ratio() >= 0.86:
                duplicate = True
                break
        if duplicate:
            continue
        item["_norm"] = norm
        item["_tokens"] = tokens
        seen_titles.add(norm)
        seen_urls.add(url)
        kept.append(item)
    return kept


def finalize(raw_items: list[dict], source_stats: list[dict]) -> dict:
    items = dedupe(raw_items)
    items.sort(key=lambda i: (i["score"], i["published"]), reverse=True)
    items = items[:MAX_TOTAL_ITEMS]
    items.sort(key=lambda i: i["published"], reverse=True)

    out_items = []
    for item in items:
        slug = hashlib.sha1(item["url"].encode("utf-8")).hexdigest()[:12]
        summary = item.get("summary", "")
        if not summary and item.get("points"):
            summary = ""
        out = {
            "id": slug,
            "title": item["title"],
            "url": item["url"],
            "source": item["source"],
            "sourceId": item["sourceId"],
            "category": item["category"],
            "summary": summary,
            "publishedAt": item["published"].astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "language": item["language"],
            "image": item.get("image"),
            "score": item["score"],
        }
        if item.get("points"):
            out["points"] = item["points"]
            out["comments"] = item.get("comments", 0)
        out_items.append(out)

    generated = NOW
    edition = generated.astimezone(AMSTERDAM).date().isoformat()
    ok_ids = {s["id"] for s in source_stats if s["status"] == "ok"}
    return {
        "generatedAt": generated.isoformat().replace("+00:00", "Z"),
        "edition": edition,
        "stats": {
            "items": len(out_items),
            "sources": len(ok_ids),
            "feedsOk": len(ok_ids),
            "feedsTotal": len(source_stats),
        },
        "sources": [{"id": s["id"], "name": s["name"]} for s in SOURCES if s["id"] in ok_ids],
        "sourceStats": source_stats,
        "items": out_items,
    }


def write_outputs(payload: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    edition = payload["edition"]

    latest_text = json.dumps(payload, ensure_ascii=False, indent=1)
    (DATA_DIR / "news.json").write_text(latest_text, encoding="utf-8")
    (ARCHIVE_DIR / f"{edition}.json").write_text(latest_text, encoding="utf-8")

    # Archiefindex opnieuw opbouwen uit de aanwezige editiebestanden.
    editions = []
    for path in sorted(ARCHIVE_DIR.glob("*.json"), reverse=True):
        if not re.match(r"^\d{4}-\d{2}-\d{2}\.json$", path.name):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            editions.append({
                "date": data.get("edition", path.stem),
                "items": data.get("stats", {}).get("items", len(data.get("items", []))),
            })
        except Exception:  # noqa: BLE001
            continue
    # Bewaar maximaal ARCHIVE_KEEP edities.
    for extra in editions[ARCHIVE_KEEP:]:
        p = ARCHIVE_DIR / f"{extra['date']}.json"
        if p.exists():
            p.unlink()
    editions = editions[:ARCHIVE_KEEP]
    (ARCHIVE_DIR / "index.json").write_text(
        json.dumps({"editions": editions}, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def main() -> int:
    print(f"AI Dagelijks refresh — {NOW.astimezone(AMSTERDAM).strftime('%Y-%m-%d %H:%M %Z')}")
    raw_items, source_stats, _ = collect()
    payload = finalize(raw_items, source_stats)
    print(
        f"→ {payload['stats']['items']} artikelen uit {payload['stats']['sources']} bronnen "
        f"({payload['stats']['feedsOk']}/{payload['stats']['feedsTotal']} feeds ok)"
    )
    ok_feeds = payload["stats"]["feedsOk"]
    if payload["stats"]["items"] < 15 or ok_feeds < 3:
        print("Onvoldoende data opgehaald; bestaande editie blijft staan.", file=sys.stderr)
        return 1
    write_outputs(payload)
    print(f"Geschreven: docs/data/news.json + archief/{payload['edition']}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
