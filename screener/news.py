"""Critical news fetcher and catalyst brief builder for shortlisted Nifty 200 stocks."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote_plus

import requests

from screener.config import DATA_DIR


NEWS_CACHE_PATH = DATA_DIR / "news_briefs.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml,application/xml,text/xml,*/*",
}

# Ordered by market-moving severity for swing traders
CATALYST_RULES: List[tuple[str, int, re.Pattern[str]]] = [
    (
        "Regulatory / FDA",
        5,
        re.compile(
            r"\b(usfda|fda|sebi|rbi|penalty|fine|notice|raid|lawsuit|ban|approval|clearance|eir|observation|form 483|warning letter|court|tribunal|nclt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Earnings / Results",
        4,
        re.compile(
            r"\b(q[1-4]|quarter|earnings|results|net profit|revenue|ebitda|margin|guidance|outlook|sales jump|profit jumps|profit falls|loss)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Deal / Order / M&A",
        4,
        re.compile(
            r"\b(acquir|acquisition|merger|demerger|stake|block deal|bulk deal|order win|contract|bagged|qip|fundraise|preferential|rights issue|allotment|promoter|pledge|ipo|buyback|dividend|bonus|split|joint venture|jv|launch)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Brokerage / Rating",
        3,
        re.compile(
            r"\b(upgrade|downgrade|target price|buy rating|sell rating|outperform|underperform|brokerage|jefferies|clsa|morgan stanley|goldman|motilal|kotak|nomura|jp morgan|citi)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Price / Volume Move",
        2,
        re.compile(
            r"\b(rally|surges|soars|jumps|plunges|tumbles|slumps|52-week high|record high|breakout|hits upper|hits lower)\b",
            re.IGNORECASE,
        ),
    ),
]


def classify_headline(title: str) -> tuple[str, int]:
    """Return (catalyst_tag, priority_score) for a news headline."""
    for tag, score, pattern in CATALYST_RULES:
        if pattern.search(title):
            return tag, score
    return "General", 1


def _clean_company_name(company_name: str, symbol: str) -> str:
    if not company_name or company_name.upper() == symbol.upper():
        return symbol
    cleaned = re.sub(r"\b(Limited|Ltd\.?|India|Industries)\b", "", company_name, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.-")
    return cleaned or symbol


def _parse_pub_date(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _format_age(pub_dt: Optional[datetime], now_utc: Optional[datetime] = None) -> str:
    if pub_dt is None:
        return "Recent"
    now = now_utc or datetime.now(timezone.utc)
    delta = now - pub_dt
    days = max(0, delta.days)
    if days == 0:
        hrs = max(1, int(delta.total_seconds() // 3600))
        return f"{hrs}h ago"
    if days == 1:
        return "1d ago"
    if days <= 14:
        return f"{days}d ago"
    return pub_dt.strftime("%d %b")


def _normalize_title_key(title: str) -> str:
    # Strip trailing " - Publisher" and punctuation for deduplication
    base = title.rsplit(" - ", 1)[0]
    return re.sub(r"[^a-z0-9]+", "", base.lower())[:55]


def fetch_stock_news_brief(
    symbol: str,
    company_name: str = "",
    max_items: int = 3,
    lookback_days: int = 14,
    timeout: int = 8,
) -> dict:
    """Fetch recent Indian financial news for one NSE stock via Google News RSS.

    Returns a structured dict with:
      - symbol, company, updated_at, top_tags, summary, items[{title, source, link, age, tag, priority}]
    """
    clean_name = _clean_company_name(company_name, symbol)
    query = f'"{clean_name}" OR "{symbol}" NSE stock' if clean_name.upper() != symbol.upper() else f'"{symbol}" NSE stock'
    url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en"

    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(days=lookback_days)
    items: List[dict] = []
    seen_keys: set[str] = set()

    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        for item_el in root.findall(".//item"):
            raw_title = (item_el.findtext("title") or "").strip()
            link = (item_el.findtext("link") or "").strip()
            pub_raw = item_el.findtext("pubDate")
            source_el = item_el.find("source")
            source = (source_el.text or "").strip() if source_el is not None else ""

            if not raw_title:
                continue

            # Skip generic quote-page listings that aren't actual news stories
            if re.search(r"Stock Price, News, Quote|Share Price Today|Live Share Price", raw_title, re.IGNORECASE):
                continue

            # Strip trailing " - Source" from Google News titles if source is known
            title = raw_title
            if " - " in raw_title:
                head, tail = raw_title.rsplit(" - ", 1)
                if not source:
                    source = tail.strip()
                title = head.strip()

            pub_dt = _parse_pub_date(pub_raw)
            if pub_dt is not None and pub_dt < cutoff_utc:
                continue

            key = _normalize_title_key(title)
            if key in seen_keys:
                continue
            seen_keys.add(key)

            tag, priority = classify_headline(title)
            items.append(
                {
                    "title": title,
                    "source": source or "News",
                    "link": link,
                    "published_iso": pub_dt.isoformat() if pub_dt else "",
                    "age": _format_age(pub_dt, now_utc=now_utc),
                    "tag": tag,
                    "priority": priority,
                }
            )
    except Exception:
        pass

    # Sort by catalyst priority first, then recency
    items.sort(key=lambda x: (x["priority"], x["published_iso"]), reverse=True)
    top_items = items[:max_items]

    top_tags = list(dict.fromkeys([it["tag"] for it in top_items if it["tag"] != "General"]))
    if not top_items:
        summary = f"No major news catalysts found for {symbol} in the last {lookback_days} days."
    else:
        lead = top_items[0]
        if top_tags:
            summary = f"Key catalysts ({', '.join(top_tags[:2])}): {lead['title']} ({lead['source']}, {lead['age']})."
        else:
            summary = f"Latest headline: {lead['title']} ({lead['source']}, {lead['age']})."

    return {
        "symbol": symbol,
        "company": company_name or symbol,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M IST"),
        "top_tags": top_tags or ["General"],
        "summary": summary,
        "items": top_items,
    }


def save_news_cache(briefs: Dict[str, dict], cache_path: Optional[Path] = None) -> Path:
    """Persist shortlisted stock news briefs to data/news_briefs.json."""
    target = cache_path or NEWS_CACHE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(briefs, indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def load_news_cache(cache_path: Optional[Path] = None) -> Dict[str, dict]:
    """Load persisted news briefs from data/news_briefs.json if available."""
    target = cache_path or NEWS_CACHE_PATH
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}
