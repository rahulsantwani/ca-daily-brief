import os
import re
import html
import hmac
import json
import time
import random
import hashlib
import sqlite3
import calendar
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote_plus
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests
import feedparser
from bs4 import BeautifulSoup
import streamlit as st
import streamlit.components.v1 as components

try:
    from googlenewsdecoder import gnewsdecoder
except ImportError:
    gnewsdecoder = None

try:
    import psycopg
except ImportError:
    psycopg = None

IST = ZoneInfo("Asia/Kolkata")
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

CONFIG_PATH = os.path.join(APP_DIR, "config.json")
FEEDS_PATH = os.path.join(APP_DIR, "feeds.json")
DB_PATH = os.path.join(DATA_DIR, "history.db")

CATEGORIES = ["Income Tax", "IDT / GST", "Ind AS", "Audit", "Company Law", "MSME"]

HIGH_SIGNAL_KEYWORDS = [
    "supreme court", "high court", "cbdt", "cbic", "gst", "gstr", "itc", "cgst", "igst",
    "mca", "nfra", "icai", "notification", "circular", "amendment", "ind as", "caro",
    "section 148", "section 149", "section 43b", "msme", "msmed", "udyam", "treds", "msefc",
    "penalty", "audit", "statutory", "schedule iii", "ifrs", "order", "gazette",
    "itat", "gstat", "nclt", "nclat", "tribunal", "ruling", "clarification", "extension", "due date"
]
KEYWORD_PATTERNS = [re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE) for kw in HIGH_SIGNAL_KEYWORDS]

CONCLUSION_MARKERS = [
    "held that", "observed that", "ruled that", "clarified that", "directed that",
    "effective from", "with effect from", "notified", "amended", "penalty",
    "conclusion", "in summary", "accordingly", "therefore", "bench held",
    "court held", "tribunal held", "disallowance", "quashed", "set aside",
    "applicable from", "key highlights", "mandates", "requires"
]

QUOTEFANCY_URLS = [
    "https://quotefancy.com/discipline-quotes",
    "https://quotefancy.com/success-quotes",
    "https://quotefancy.com/integrity-quotes",
    "https://quotefancy.com/wisdom-quotes",
    "https://quotefancy.com/leadership-quotes",
    "https://quotefancy.com/motivational-quotes"
]

BRAINYQUOTE_URLS = [
    "https://www.brainyquote.com/topics/motivational-quotes",
    "https://www.brainyquote.com/topics/success-quotes",
    "https://www.brainyquote.com/topics/wisdom-quotes",
    "https://www.brainyquote.com/topics/leadership-quotes"
]

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9"
}

st.set_page_config(
    page_title="CA Daily Brief Studio",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="collapsed"
)


def get_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key, "")
    try:
        if key in st.secrets:
            val = str(st.secrets[key])
    except Exception:
        pass
    return val.strip() if val else default


def now_ist() -> datetime:
    return datetime.now(IST)


def make_item_id(link: str) -> str:
    return hashlib.sha1(link.encode("utf-8")).hexdigest()[:12]


def get_database_url() -> str:
    return get_secret("DATABASE_URL", "")


def using_postgres() -> bool:
    return bool(get_database_url() and psycopg is not None)


def _sqlite_conn():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    if using_postgres():
        with psycopg.connect(get_database_url(), autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS published_items (
                        link TEXT PRIMARY KEY,
                        title TEXT,
                        category TEXT,
                        published_at TEXT
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS used_quotes (
                        quote_text TEXT PRIMARY KEY,
                        used_at TEXT
                    )
                """)
    else:
        with _sqlite_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS published_items (
                    link TEXT PRIMARY KEY,
                    title TEXT,
                    category TEXT,
                    published_at TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS used_quotes (
                    quote_text TEXT PRIMARY KEY,
                    used_at TEXT
                )
            """)


def get_published_links() -> set:
    if using_postgres():
        with psycopg.connect(get_database_url()) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT link FROM published_items")
                return {r[0] for r in cur.fetchall()}
    else:
        with _sqlite_conn() as conn:
            rows = conn.execute("SELECT link FROM published_items").fetchall()
            return {r[0] for r in rows}


def get_recent_published(limit: int = 30) -> list:
    if using_postgres():
        with psycopg.connect(get_database_url()) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT link, title, category, published_at FROM published_items ORDER BY published_at DESC LIMIT %s",
                    (limit,)
                )
                return cur.fetchall()
    else:
        with _sqlite_conn() as conn:
            return conn.execute(
                "SELECT link, title, category, published_at FROM published_items ORDER BY published_at DESC LIMIT ?",
                (limit,)
            ).fetchall()


def delete_published_link(link: str):
    if using_postgres():
        with psycopg.connect(get_database_url(), autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM published_items WHERE link = %s", (link,))
    else:
        with _sqlite_conn() as conn:
            conn.execute("DELETE FROM published_items WHERE link = ?", (link,))


def mark_items_published(items: list):
    now_str = now_ist().isoformat(timespec="seconds")
    if using_postgres():
        with psycopg.connect(get_database_url(), autocommit=True) as conn:
            with conn.cursor() as cur:
                for item in items:
                    cur.execute(
                        "INSERT INTO published_items (link, title, category, published_at) VALUES (%s, %s, %s, %s) ON CONFLICT (link) DO NOTHING",
                        (item["link"], item["title"], item["category"], now_str)
                    )
    else:
        with _sqlite_conn() as conn:
            for item in items:
                conn.execute(
                    "INSERT OR IGNORE INTO published_items (link, title, category, published_at) VALUES (?, ?, ?, ?)",
                    (item["link"], item["title"], item["category"], now_str)
                )


def get_used_quotes() -> set:
    if using_postgres():
        with psycopg.connect(get_database_url()) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT quote_text FROM used_quotes")
                return {r[0] for r in cur.fetchall()}
    else:
        with _sqlite_conn() as conn:
            rows = conn.execute("SELECT quote_text FROM used_quotes").fetchall()
            return {r[0] for r in rows}


def mark_quotes_used(quotes_list: list):
    now_str = now_ist().isoformat(timespec="seconds")
    if using_postgres():
        with psycopg.connect(get_database_url(), autocommit=True) as conn:
            with conn.cursor() as cur:
                for q in quotes_list:
                    q = q.strip()
                    if q:
                        cur.execute(
                            "INSERT INTO used_quotes (quote_text, used_at) VALUES (%s, %s) ON CONFLICT (quote_text) DO NOTHING",
                            (q, now_str)
                        )
    else:
        with _sqlite_conn() as conn:
            for q in quotes_list:
                q = q.strip()
                if q:
                    conn.execute(
                        "INSERT OR IGNORE INTO used_quotes (quote_text, used_at) VALUES (?, ?)",
                        (q, now_str)
                    )


def inject_custom_css(font_px: int):
    st.markdown(f"""
    <style>
        html, body, [class*="css"] {{
            font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
            font-size: {font_px}px;
            color: #1B2A4A;
        }}
        .stApp {{ background-color: #FAF9F5; }}
        .block-container {{
            padding-top: 1.3rem;
            padding-bottom: 2rem;
            max-width: 1380px;
        }}
        .hero-bar {{
            background: linear-gradient(135deg, #1B365D 0%, #24477A 100%);
            color: #FFFFFF;
            padding: 1rem 1.4rem;
            border-radius: 12px;
            border-bottom: 3px solid #C5A059;
            margin-bottom: 1.05rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.5rem;
        }}
        .hero-title {{ font-size: 1.28rem; font-weight: 700; letter-spacing: 0.3px; margin: 0; }}
        .hero-sub {{ font-size: 0.84rem; color: #E2E8F0; margin: 0.15rem 0 0 0; }}
        .hero-date {{
            background: rgba(197, 160, 89, 0.22);
            border: 1px solid #C5A059;
            color: #FFFDF7;
            padding: 0.3rem 0.85rem;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
        }}
        .stat-row {{ display: flex; gap: 0.75rem; margin-bottom: 0.9rem; flex-wrap: wrap; }}
        .stat-pill {{
            background: #FFFFFF;
            border: 1px solid #E5E7EB;
            border-left: 4px solid #1B365D;
            border-radius: 8px;
            padding: 0.45rem 0.9rem;
            flex: 1;
            min-width: 120px;
            box-shadow: 0 1px 2px rgba(0,0,0,0.03);
        }}
        .stat-pill.gold {{ border-left-color: #C5A059; }}
        .stat-label {{
            font-size: 0.7rem;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            color: #64748B;
            font-weight: 600;
        }}
        .stat-val {{ font-size: 1.1rem; font-weight: 700; color: #1B365D; }}
        .badge-row {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            margin: 0.12rem 0 0.35rem 1.7rem;
            flex-wrap: wrap;
        }}
        .source-badge {{
            background: #EEF2F7;
            color: #1B365D;
            font-size: 0.72rem;
            font-weight: 600;
            padding: 0.15rem 0.55rem;
            border-radius: 999px;
        }}
        .date-badge {{ color: #64748B; font-size: 0.75rem; }}
        .stTabs [data-baseweb="tab-list"] {{
            gap: 0.35rem;
            background: #FFFFFF;
            padding: 0.35rem;
            border-radius: 10px;
            border: 1px solid #E5E7EB;
            flex-wrap: wrap;
        }}
        .stTabs [data-baseweb="tab"] {{
            border-radius: 8px;
            padding: 0.4rem 0.8rem;
            font-weight: 600;
            color: #475569;
        }}
        .stTabs [aria-selected="true"] {{
            background-color: #1B365D !important;
            color: #FFFFFF !important;
        }}
        textarea, input {{ border-radius: 8px !important; }}
        div.stButton > button[kind="primary"] {{
            background-color: #1B365D;
            border: none;
            border-radius: 8px;
            font-weight: 600;
        }}
        div.stButton > button[kind="primary"]:hover {{ background-color: #274C77; }}
    </style>
    """, unsafe_allow_html=True)


def render_copy_button(text_to_copy: str, label: str = "📋 Copy Full Digest to Clipboard"):
    safe_js_str = json.dumps(text_to_copy)
    components.html(f"""
        <button id="copyBtn" style="
            width:100%; padding:0.55rem 1rem; background:#C5A059; color:#1B2A4A;
            border:none; border-radius:8px; font-weight:700; font-size:14px;
            cursor:pointer; font-family:'Segoe UI', sans-serif;
        ">{html.escape(label)}</button>
        <script>
            const btn = document.getElementById("copyBtn");
            btn.addEventListener("click", async () => {{
                try {{
                    await navigator.clipboard.writeText({safe_js_str});
                    btn.innerText = "✅ Copied to Clipboard!";
                    btn.style.background = "#1B365D";
                    btn.style.color = "#FFFFFF";
                    setTimeout(() => {{
                        btn.innerText = {json.dumps(label)};
                        btn.style.background = "#C5A059";
                        btn.style.color = "#1B2A4A";
                    }}, 2200);
                }} catch (e) {{
                    btn.innerText = "⚠️ Use 1-Tap Copy Box below";
                }}
            }});
        </script>
    """, height=46)


def strip_quote_author(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    t = t.strip("“”\"' ")
    t = re.sub(r"\s+[—–-]\s+[A-Z][A-Za-z\.\s']{1,45}$", "", t).strip()
    t = t.strip("“”\"' ")
    return t


def _fetch_quote_page(url: str, source_name: str, selector: str) -> list:
    out = []
    try:
        resp = requests.get(url, headers=BROWSER_HEADERS, timeout=8)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.select(selector):
                q = strip_quote_author(a.get_text(" ", strip=True))
                if 35 <= len(q) <= 220:
                    out.append({"text": q, "source": source_name})
    except Exception:
        pass
    return out


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_live_web_quotes() -> list:
    tasks = []
    for u in random.sample(QUOTEFANCY_URLS, k=2):
        tasks.append((u, "QuoteFancy.com", "a.quote-a, div.q-wrapper p.quote-p a"))
    for u in random.sample(BRAINYQUOTE_URLS, k=2):
        tasks.append((u, "BrainyQuote.com", "a.b-qt, div.clearfix a[title='view quote']"))

    pool = []
    seen = set()
    with ThreadPoolExecutor(max_workers=4) as ex:
        futures = [ex.submit(_fetch_quote_page, u, s, sel) for u, s, sel in tasks]
        for fut in as_completed(futures):
            for item in fut.result():
                if item["text"] not in seen:
                    seen.add(item["text"])
                    pool.append(item)

    if len(pool) < 2:
        try:
            resp = requests.get("https://zenquotes.io/api/quotes", headers=BROWSER_HEADERS, timeout=8)
            if resp.status_code == 200:
                for item in resp.json():
                    q = strip_quote_author(item.get("q", ""))
                    if 35 <= len(q) <= 220 and q not in seen:
                        seen.add(q)
                        pool.append({"text": q, "source": "ZenQuotes Live"})
        except Exception:
            pass

    return pool


def pick_two_live_quotes():
    pool = fetch_live_web_quotes()
    used = get_used_quotes()
    fresh = [item for item in pool if item["text"] not in used]
    if len(fresh) < 2:
        fresh = pool
    if len(fresh) >= 2:
        chosen = random.sample(fresh, 2)
        return chosen[0]["text"], chosen[1]["text"], f"{chosen[0]['source']} & {chosen[1]['source']}"
    if len(fresh) == 1:
        return fresh[0]["text"], "", fresh[0]["source"]
    return "", "", "Unavailable (Click New Live Quotes to retry)"


def clean_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"The post .*? appeared first on .*?\.?$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"Read more at:.*$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s*(?:Source|Via|Courtesy)\s*:.*$", "", text, flags=re.IGNORECASE).strip()
    return text


def clean_title(title: str) -> str:
    """Strips trailing publisher/site reference names (e.g., ' - TaxGuru', ' | Economic Times')."""
    t = re.sub(r"\s+", " ", (title or "")).strip()
    # Google News & RSS feeds append ' - Site Name' or ' | Site Name' at the end
    t = re.sub(r"\s+[-–—|]\s+[A-Za-z0-9\.&'\s]{2,45}$", "", t).strip()
    return t


def is_junk_title(title: str) -> bool:
    t = title.strip()
    if len(t) < 18:
        return True
    if t.startswith("-") or re.fullmatch(r"[\w\.-]+\.(gov|in|org|com)", t.lower()):
        return True
    return False


def parse_entry_date(entry) -> datetime:
    for key in ("published_parsed", "updated_parsed"):
        st_time = entry.get(key)
        if st_time:
            try:
                return datetime.fromtimestamp(calendar.timegm(st_time), tz=timezone.utc)
            except Exception:
                pass
    for key in ("published", "updated"):
        val = entry.get(key)
        if val:
            try:
                dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                pass
            try:
                dt = parsedate_to_datetime(val)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                pass
    return datetime.now(timezone.utc)


def score_item(title: str, summary: str, base_priority: int) -> int:
    blob = f"{title} {summary}"
    score = base_priority * 10
    for pat in KEYWORD_PATTERNS:
        if pat.search(blob):
            score += 5
    return score


def _fetch_single_feed(cat: str, feed_info: dict, cutoff: datetime):
    name = feed_info["name"]
    url = feed_info["url"]
    base_priority = feed_info.get("priority", 1)
    health = {"category": cat, "name": name, "status": "OK", "count": 0, "note": ""}
    items = []

    try:
        resp = requests.get(url, headers=BROWSER_HEADERS, timeout=10)
        if resp.status_code != 200:
            health["status"] = f"HTTP {resp.status_code}"
            health["note"] = "Feed returned non-200 status"
            return items, health

        ctype = resp.headers.get("Content-Type", "").lower()
        if "text/html" in ctype and "<rss" not in resp.text[:500].lower() and "<feed" not in resp.text[:500].lower():
            health["status"] = "HTML (Not RSS)"
            health["note"] = "Endpoint returned HTML instead of RSS/Atom XML"
            return items, health

        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries[:18]:
            link = entry.get("link", "").strip()
            title = clean_title(entry.get("title", ""))
            if not link or is_junk_title(title):
                continue
            dt = parse_entry_date(entry)
            if dt < cutoff:
                continue
            summary = clean_html(entry.get("summary", entry.get("description", "")))
            if is_junk_title(summary):
                summary = ""
            items.append({
                "id": make_item_id(link),
                "category": cat,
                "source": name,
                "title": title,
                "summary": summary,
                "link": link,
                "date": dt.astimezone(IST).strftime("%d %b %Y"),
                "score": score_item(title, summary, base_priority)
            })

        health["count"] = len(items)
        if len(items) == 0:
            health["status"] = "0 items"
            health["note"] = "No entries within lookback window"
    except requests.Timeout:
        health["status"] = "Timeout"
        health["note"] = "Exceeded 10s timeout"
    except Exception as exc:
        health["status"] = "Error"
        health["note"] = str(exc)[:60]

    return items, health


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_all_feeds(lookback_days: int):
    with open(FEEDS_PATH, "r", encoding="utf-8") as f:
        feeds = json.load(f)

    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    jobs = [(cat, finfo) for cat, flist in feeds.items() for finfo in flist]

    raw_results = []
    health_report = []

    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = [ex.submit(_fetch_single_feed, cat, finfo, cutoff) for cat, finfo in jobs]
        for fut in as_completed(futures):
            items, health = fut.result()
            raw_results.extend(items)
            health_report.append(health)

    raw_results.sort(key=lambda x: x["score"], reverse=True)
    deduped = []
    seen_links = set()
    seen_titles = set()
    for it in raw_results:
        norm_title = re.sub(r"\W+", "", it["title"].lower())[:60]
        if it["link"] in seen_links or norm_title in seen_titles:
            continue
        seen_links.add(it["link"])
        seen_titles.add(norm_title)
        deduped.append(it)

    health_report.sort(key=lambda h: (CATEGORIES.index(h["category"]) if h["category"] in CATEGORIES else 99, h["name"]))
    return deduped, health_report


@st.cache_data(ttl=3600, show_spinner=False)
def resolve_article_url(url: str) -> str:
    if not url or "news.google.com/" not in url:
        return url
    if gnewsdecoder is not None:
        try:
            res = gnewsdecoder(url, timeout=8)
            if isinstance(res, dict) and res.get("status") and res.get("decoded_url"):
                return res["decoded_url"]
            if isinstance(res, dict) and res.get("success") and res.get("decoded_url"):
                return res["decoded_url"]
        except Exception:
            pass
    return url


@st.cache_data(ttl=3600, show_spinner=False)
def extract_article_brief(url: str, title: str, fallback_summary: str = "") -> str:
    target_url = resolve_article_url(url)
    clean_fallback = ""
    if fallback_summary and not fallback_summary.lower().startswith(title.lower()[:35]):
        clean_fallback = fallback_summary

    if not target_url or not target_url.startswith("http") or "news.google.com/" in target_url:
        return clean_fallback

    try:
        resp = requests.get(target_url, headers=BROWSER_HEADERS, timeout=9, allow_redirects=True)
        if resp.status_code != 200:
            return clean_fallback

        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
            tag.decompose()

        container = (
            soup.find("article")
            or soup.find("div", class_=re.compile(r"(entry-content|post-content|article-content|td-post-content|story-content)", re.I))
            or soup
        )

        paras = []
        skip_phrases = (
            "appeared first on", "join our whatsapp", "subscribe", "disclaimer:",
            "copyright", "all rights reserved", "follow us on", "click here to",
            "read also:", "also read:", "tags:", "leave a reply", "comment",
            "sign up", "log in", "cookie"
        )
        for p in container.find_all("p"):
            txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
            if len(txt) < 55:
                continue
            low = txt.lower()
            if any(sp in low for sp in skip_phrases):
                continue
            paras.append(txt)

        if not paras:
            return clean_fallback

        first_para = paras[0]
        conclusion_para = ""
        best_hits = 0
        for p in paras[1:12]:
            low = p.lower()
            hits = sum(1 for m in CONCLUSION_MARKERS if m in low)
            if hits > best_hits:
                best_hits = hits
                conclusion_para = p

        chosen = [first_para]
        if conclusion_para and conclusion_para != first_para:
            chosen.append(conclusion_para)
        elif len(paras) > 1:
            chosen.append(paras[1])

        brief = " ".join(chosen)
        if len(brief) > 480:
            cut = brief[:480]
            last_dot = cut.rfind(".")
            brief = cut[:last_dot + 1] if last_dot > 220 else cut.rsplit(" ", 1)[0] + "..."
        return brief
    except Exception:
        return clean_fallback


def extract_briefs_concurrent(selected_items: list) -> dict:
    briefs = {}
    scrape_items = [it for it in selected_items if it.get("link", "").startswith("http")]
    if not scrape_items:
        return briefs
    with ThreadPoolExecutor(max_workers=6) as ex:
        fut_map = {
            ex.submit(extract_article_brief, it["link"], it["title"], it.get("summary", "")): it["id"]
            for it in scrape_items
        }
        for fut in as_completed(fut_map):
            briefs[fut_map[fut]] = fut.result()
    return briefs


MAX_PIN_ATTEMPTS = 3


def _make_session_token(pin: str) -> str:
    return hmac.new(pin.encode("utf-8"), b"ca-daily-brief-remember-v1", hashlib.sha256).hexdigest()[:32]


def enforce_pin_gate():
    required_pin = get_secret("APP_PIN", "")
    if not required_pin:
        return False

    expected_token = _make_session_token(required_pin)

    # Auto-unlock if a valid saved session token is present in the URL (from "Remember me")
    saved_token = st.query_params.get("session", "")
    if saved_token and hmac.compare_digest(str(saved_token), expected_token):
        st.session_state["authenticated"] = True

    if st.session_state.get("authenticated", False):
        return True

    if "pin_fails" not in st.session_state:
        st.session_state["pin_fails"] = 0
    if "pin_lock_until" not in st.session_state:
        st.session_state["pin_lock_until"] = 0.0

    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        st.markdown("""
        <div class="hero-bar" style="justify-content:center; text-align:center;">
            <div>
                <div class="hero-title">⚖️ CA Daily Brief Studio</div>
                <div class="hero-sub">Private Executive Workspace</div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        remaining = int(st.session_state["pin_lock_until"] - time.time())
        if remaining > 0:
            st.error(f"Too many failed attempts. Locked for {remaining} seconds.")
            st.stop()

        with st.form("pin_login_form", clear_on_submit=False):
            pin_input = st.text_input(
                "Enter Access PIN",
                type="password",
                placeholder="••••••",
                autocomplete="current-password"
            )
            remember_me = st.checkbox("Save login / Keep me signed in (bookmarkable session)", value=True)
            submitted = st.form_submit_button("Unlock Workspace", type="primary", use_container_width=True)

        if submitted:
            if hmac.compare_digest(pin_input.strip(), required_pin):
                st.session_state["authenticated"] = True
                st.session_state["pin_fails"] = 0
                if remember_me:
                    st.query_params["session"] = expected_token
                else:
                    st.query_params.pop("session", None)
                st.rerun()
            else:
                st.session_state["pin_fails"] += 1
                if st.session_state["pin_fails"] >= MAX_PIN_ATTEMPTS:
                    st.session_state["pin_lock_until"] = time.time() + 60
                    st.session_state["pin_fails"] = 0
                    st.error(f"{MAX_PIN_ATTEMPTS} failed attempts. Locked for 60 seconds.")
                else:
                    left = MAX_PIN_ATTEMPTS - st.session_state["pin_fails"]
                    st.error(f"Incorrect PIN. {left} attempt{'s' if left > 1 else ''} remaining.")
    st.stop()


def main():
    init_db()

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    if "font_px" not in st.session_state:
        st.session_state["font_px"] = cfg.get("default_font_px", 15)

    inject_custom_css(st.session_state["font_px"])
    pin_configured = enforce_pin_gate()

    default_name = get_secret("SIGN_NAME", "")
    default_mobile = get_secret("SIGN_MOBILE", "")
    default_website = get_secret("SIGN_WEBSITE", "")
    today_str = now_ist().strftime("%d %B %Y")

    st.markdown(f"""
    <div class="hero-bar">
        <div>
            <div class="hero-title">⚖️ CA Daily Brief Studio</div>
            <div class="hero-sub">Income Tax • IDT / GST • Ind AS • Audit • Company Law • MSME</div>
        </div>
        <div class="hero-date">{html.escape(today_str)} (IST)</div>
    </div>
    """, unsafe_allow_html=True)

    with st.sidebar:
        if not pin_configured:
            st.warning("⚠️ `APP_PIN` is not set in Secrets. App is currently open without PIN protection.")
        else:
            if st.button("🔒 Lock / Sign Out", use_container_width=True):
                st.session_state["authenticated"] = False
                st.query_params.pop("session", None)
                st.rerun()

        if using_postgres():
            st.success("🗄️ Storage: **Cloud PostgreSQL** (Durable)")
        else:
            st.info("💾 Storage: **Local SQLite** (`/app/data/history.db`). Add `DATABASE_URL` in Secrets for permanent Streamlit Cloud persistence.")

        st.markdown("### 👤 Your Brand Sign-Off")
        sign_name = st.text_input("Your Name", value=default_name, placeholder="e.g., CA Rahul Santwani")
        sign_mobile = st.text_input("Mobile No.", value=default_mobile, placeholder="e.g., +91 98XXX XXXXX")
        sign_website = st.text_input("Website", value=default_website, placeholder="e.g., www.rscg.in")

        st.divider()
        st.markdown("### ⚙️ Workspace Settings")
        st.session_state["font_px"] = st.slider("Text Size (px)", 13, 19, st.session_state["font_px"])
        lookback = st.slider("Lookback Window (Days)", 1, 14, cfg.get("lookback_days", 5))
        auto_n = st.slider("Auto-Select Top Items / Category", 1, 5, cfg.get("auto_select_per_category", 2))
        header_text = st.text_input("Greeting Header", value=cfg.get("header", "Respected Members,"))

    with st.spinner("Fetching all feeds concurrently..."):
        raw_items, health_report = fetch_all_feeds(lookback)

    published_links = get_published_links()
    items = [it for it in raw_items if it["link"] not in published_links]

    if "custom_items" not in st.session_state:
        st.session_state["custom_items"] = []
    all_items = st.session_state["custom_items"] + items

    with st.sidebar:
        st.divider()
        broken_count = sum(1 for h in health_report if h["status"] not in ("OK", "0 items"))
        with st.expander(f"📡 Feed Health ({len(health_report) - broken_count}/{len(health_report)} healthy)", expanded=(broken_count > 0)):
            for h in health_report:
                icon = "🟢" if h["status"] == "OK" else ("🟡" if h["status"] == "0 items" else "🔴")
                st.caption(f"{icon} **{h['category']}** — {h['name']}: `{h['status']}` ({h['count']} items)")

    if "selected_ids" not in st.session_state:
        init_sel = set()
        for cat in CATEGORIES:
            cat_list = [it for it in all_items if it["category"] == cat]
            for it in cat_list[:auto_n]:
                init_sel.add(it["id"])
        st.session_state["selected_ids"] = init_sel

    if "q1" not in st.session_state:
        with st.spinner("Fetching live quotes from QuoteFancy.com & BrainyQuote.com..."):
            q1_val, q2_val, q_src = pick_two_live_quotes()
            st.session_state["q1"] = q1_val
            st.session_state["q2"] = q2_val
            st.session_state["q_src"] = q_src

    s_col1, s_col2, s_col3 = st.columns([3, 1, 1])
    with s_col1:
        search_q = st.text_input(
            "Search updates",
            placeholder="🔍 Filter by keyword (e.g., GST, CBIC, MSME, ITAT, NFRA, Ind AS)...",
            label_visibility="collapsed"
        )
    with s_col2:
        if st.button("🔄 Refresh Feeds", use_container_width=True):
            fetch_all_feeds.clear()
            extract_article_brief.clear()
            resolve_article_url.clear()
            st.session_state.pop("selected_ids", None)
            st.rerun()
    with s_col3:
        if st.button("🎲 New Live Quotes", use_container_width=True):
            fetch_live_web_quotes.clear()
            q1_val, q2_val, q_src = pick_two_live_quotes()
            st.session_state["q1"] = q1_val
            st.session_state["q2"] = q2_val
            st.session_state["q_src"] = q_src
            st.rerun()

    filtered_items = all_items
    if search_q.strip():
        q_low = search_q.strip().lower()
        filtered_items = [
            it for it in all_items
            if q_low in it["title"].lower() or q_low in it.get("summary", "").lower() or q_low in it["source"].lower()
        ]

    left_col, right_col = st.columns([1.15, 1], gap="large")

    with left_col:
        st.markdown("#### 1. Review & Verify Updates")

        with st.expander("➕ Add Manual Custom Update (CBDT / CBIC / ICAI / MCA Circular)"):
            with st.form("manual_update_form", clear_on_submit=True):
                m_cat = st.selectbox("Category", CATEGORIES)
                m_title = st.text_input("Headline / Citation")
                m_brief = st.text_area("Brief Summary / Conclusion", height=90)
                if st.form_submit_button("Add & Select Update"):
                    if m_title.strip():
                        cid = make_item_id(f"manual://{time.time()}/{m_title}")
                        new_item = {
                            "id": cid,
                            "category": m_cat,
                            "source": "Manual Official Entry",
                            "title": m_title.strip(),
                            "summary": m_brief.strip(),
                            "link": f"manual://{cid}",
                            "date": now_ist().strftime("%d %b %Y"),
                            "score": 999
                        }
                        st.session_state["custom_items"].insert(0, new_item)
                        st.session_state["selected_ids"].add(cid)
                        st.rerun()
                    else:
                        st.warning("Please enter a headline.")

        tab_labels = [f"{cat} ({sum(1 for x in filtered_items if x['category'] == cat)})" for cat in CATEGORIES]
        tab_labels.append("🕒 History & Undo")
        tabs = st.tabs(tab_labels)

        def _toggle_item(item_id: str, widget_key: str):
            if st.session_state.get(widget_key, False):
                st.session_state["selected_ids"].add(item_id)
            else:
                st.session_state["selected_ids"].discard(item_id)

        for tab, cat in zip(tabs[:-1], CATEGORIES):
            with tab:
                cat_items = [it for it in filtered_items if it["category"] == cat]
                if not cat_items:
                    st.info(f"No fresh unpublished {cat} updates in the last {lookback} days.")
                    continue

                for it in cat_items:
                    iid = it["id"]
                    wkey = f"chk_{iid}"
                    is_checked = iid in st.session_state["selected_ids"]

                    c1, c2 = st.columns([5.2, 1.2])
                    with c1:
                        st.checkbox(
                            f"**{it['title']}**",
                            value=is_checked,
                            key=wkey,
                            on_change=_toggle_item,
                            args=(iid, wkey)
                        )
                        safe_src = html.escape(it["source"])
                        safe_dt = html.escape(it["date"])
                        st.markdown(
                            f'<div class="badge-row"><span class="source-badge">{safe_src}</span><span class="date-badge">• {safe_dt}</span></div>',
                            unsafe_allow_html=True
                        )
                    with c2:
                        if it["link"].startswith("http"):
                            st.link_button("Verify ↗", it["link"], use_container_width=True)
                    st.markdown("<hr style='margin:0.5rem 0; border:none; border-top:1px solid #E5E7EB;'>", unsafe_allow_html=True)

        with tabs[-1]:
            recent = get_recent_published(25)
            if not recent:
                st.info("No published items logged yet.")
            else:
                for p_link, p_title, p_cat, p_at in recent:
                    hc1, hc2 = st.columns([5, 1.4])
                    with hc1:
                        st.markdown(f"**{p_title}**")
                        st.caption(f"{p_cat} • Logged: {p_at}")
                    with hc2:
                        if st.button("↩ Undo", key=f"undo_{make_item_id(p_link)}", use_container_width=True):
                            delete_published_link(p_link)
                            st.rerun()
                    st.markdown("<hr style='margin:0.4rem 0; border:none; border-top:1px solid #E5E7EB;'>", unsafe_allow_html=True)

    selected_items = [it for it in all_items if it["id"] in st.session_state["selected_ids"]]

    with right_col:
        st.markdown(f"""
        <div class="stat-row">
            <div class="stat-pill">
                <div class="stat-label">Fresh Updates</div>
                <div class="stat-val">{len(all_items)}</div>
            </div>
            <div class="stat-pill gold">
                <div class="stat-label">Selected for Brief</div>
                <div class="stat-val">{len(selected_items)}</div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("#### 2. Live Web Quotes & Final Approval")
        st.caption(f"Live quote source: **{st.session_state.get('q_src', 'Web')}** (Author names stripped automatically)")
        q1 = st.text_input("Quote 1", key="q1")
        q2 = st.text_input("Quote 2", key="q2")

        with st.spinner("Extracting summaries & conclusions concurrently..."):
            briefs_map = extract_briefs_concurrent(selected_items)

        lines = [f"*{header_text}*", f"_Daily Professional Update — {today_str}_", ""]
        if q1.strip() or q2.strip():
            lines.append("*Quotes of the Day:*")
            if q1.strip():
                lines.append(f"1. {q1.strip()}")
            if q2.strip():
                lines.append(f"2. {q2.strip()}")
            lines.append("")

        for cat in CATEGORIES:
            cat_sel = [it for it in selected_items if it["category"] == cat]
            if not cat_sel:
                continue
            lines.append(f"*{cat} Update:*")
            for n, it in enumerate(cat_sel, 1):
                brief = briefs_map.get(it["id"], it.get("summary", ""))
                block = f"{n}. *{it['title']}*\n{brief}" if brief else f"{n}. *{it['title']}*"
                lines.append(block)
                lines.append("")

        if sign_name.strip() or sign_mobile.strip() or sign_website.strip():
            sig_lines = ["Best Regards,"]
            if sign_name.strip():
                sig_lines.append(f"*{sign_name.strip()}*")
            if sign_mobile.strip():
                sig_lines.append(f"Mob: {sign_mobile.strip()}")
            if sign_website.strip():
                sig_lines.append(f"Web: {sign_website.strip()}")
            lines.append("\n".join(sig_lines))

        generated_draft = "\n".join(lines).strip()

        fingerprint = hashlib.sha1(generated_draft.encode("utf-8")).hexdigest()
        if st.session_state.get("last_draft_fp") != fingerprint:
            st.session_state["final_digest_box"] = generated_draft
            st.session_state["last_draft_fp"] = fingerprint

        hdr_c1, hdr_c2 = st.columns([3, 1.3])
        with hdr_c1:
            st.caption("Final Digest (Your manual edits stay preserved)")
        with hdr_c2:
            if st.button("↺ Reset Draft", use_container_width=True):
                st.session_state["final_digest_box"] = generated_draft
                st.rerun()

        final_digest = st.text_area(
            "Final Digest",
            key="final_digest_box",
            height=380,
            label_visibility="collapsed"
        )

        encoded_len = len(quote_plus(final_digest))
        if encoded_len > 3500:
            st.warning(f"⚠️ Digest is {len(final_digest):,} chars ({encoded_len:,} URL-encoded). WhatsApp `wa.me` links may truncate long messages — use the **Copy Full Digest** button below and paste directly into WhatsApp.")
        else:
            st.caption(f"Length: {len(final_digest):,} characters (Safe for WhatsApp direct share)")

        render_copy_button(final_digest)

        b1, b2 = st.columns(2)
        with b1:
            if st.button("✅ Approve & Log", type="primary", use_container_width=True):
                mark_items_published(selected_items)
                mark_quotes_used([q1, q2])
                logged_ids = {it["id"] for it in selected_items}
                st.session_state["custom_items"] = [it for it in st.session_state["custom_items"] if it["id"] not in logged_ids]
                st.session_state["selected_ids"] -= logged_ids
                st.success("Approved & logged! Won't repeat tomorrow.")
        with b2:
            wa_url = f"https://wa.me/?text={quote_plus(final_digest)}"
            st.link_button("📲 Share on WhatsApp", wa_url, use_container_width=True)

        with st.expander("📋 Fallback Copy Box (Telegram / LinkedIn)"):
            st.code(final_digest, language=None)


if __name__ == "__main__":
    main()
