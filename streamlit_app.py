import os
import re
import json
import random
import sqlite3
from urllib.parse import quote_plus
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests
import feedparser
from bs4 import BeautifulSoup
import streamlit as st

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
FEEDS_PATH = os.path.join(APP_DIR, "feeds.json")
DB_PATH = os.path.join(APP_DIR, "history.db")

CATEGORIES = ["Income Tax", "Ind AS", "Audit", "Company Law"]

HIGH_SIGNAL_KEYWORDS = [
    "supreme court", "high court", "cbdt", "mca", "nfra", "icai", "notification",
    "circular", "amendment", "ind as", "caro", "section 148", "section 149",
    "penalty", "audit", "statutory", "schedule iii", "ifrs", "order", "gazette",
    "itat", "tribunal", "ruling", "clarification", "extension", "due date"
]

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

st.set_page_config(
    page_title="CA Daily Brief Studio",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="collapsed"
)


def inject_custom_css(font_px: int):
    st.markdown(f"""
    <style>
        html, body, [class*="css"] {{
            font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
            font-size: {font_px}px;
            color: #1B2A4A;
        }}
        .stApp {{
            background-color: #FAF9F5;
        }}
        .block-container {{
            padding-top: 1.4rem;
            padding-bottom: 2rem;
            max-width: 1380px;
        }}
        .hero-bar {{
            background: linear-gradient(135deg, #1B365D 0%, #24477A 100%);
            color: #FFFFFF;
            padding: 1.05rem 1.4rem;
            border-radius: 12px;
            border-bottom: 3px solid #C5A059;
            margin-bottom: 1.1rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.5rem;
        }}
        .hero-title {{
            font-size: 1.3rem;
            font-weight: 700;
            letter-spacing: 0.3px;
            margin: 0;
        }}
        .hero-sub {{
            font-size: 0.84rem;
            color: #E2E8F0;
            margin: 0.15rem 0 0 0;
        }}
        .hero-date {{
            background: rgba(197, 160, 89, 0.22);
            border: 1px solid #C5A059;
            color: #FFFDF7;
            padding: 0.32rem 0.85rem;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
        }}
        .stat-row {{
            display: flex;
            gap: 0.75rem;
            margin-bottom: 1rem;
            flex-wrap: wrap;
        }}
        .stat-pill {{
            background: #FFFFFF;
            border: 1px solid #E5E7EB;
            border-left: 4px solid #1B365D;
            border-radius: 8px;
            padding: 0.5rem 0.95rem;
            flex: 1;
            min-width: 130px;
            box-shadow: 0 1px 2px rgba(0,0,0,0.03);
        }}
        .stat-pill.gold {{
            border-left-color: #C5A059;
        }}
        .stat-label {{
            font-size: 0.72rem;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            color: #64748B;
            font-weight: 600;
        }}
        .stat-val {{
            font-size: 1.12rem;
            font-weight: 700;
            color: #1B365D;
        }}
        .badge-row {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            margin: 0.15rem 0 0.4rem 1.7rem;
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
        .date-badge {{
            color: #64748B;
            font-size: 0.75rem;
        }}
        .stTabs [data-baseweb="tab-list"] {{
            gap: 0.4rem;
            background: #FFFFFF;
            padding: 0.35rem;
            border-radius: 10px;
            border: 1px solid #E5E7EB;
        }}
        .stTabs [data-baseweb="tab"] {{
            border-radius: 8px;
            padding: 0.45rem 1rem;
            font-weight: 600;
            color: #475569;
        }}
        .stTabs [aria-selected="true"] {{
            background-color: #1B365D !important;
            color: #FFFFFF !important;
        }}
        textarea, input {{
            border-radius: 8px !important;
        }}
        div.stButton > button[kind="primary"] {{
            background-color: #1B365D;
            border: none;
            border-radius: 8px;
            font-weight: 600;
        }}
        div.stButton > button[kind="primary"]:hover {{
            background-color: #274C77;
        }}
    </style>
    """, unsafe_allow_html=True)


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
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
    conn.commit()
    conn.close()


def get_published_links():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT link FROM published_items")
    links = {r[0] for r in cur.fetchall()}
    conn.close()
    return links


def mark_items_published(items):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    now = datetime.now().isoformat(timespec="seconds")
    for item in items:
        cur.execute(
            "INSERT OR IGNORE INTO published_items (link, title, category, published_at) VALUES (?, ?, ?, ?)",
            (item["link"], item["title"], item["category"], now)
        )
    conn.commit()
    conn.close()


def get_used_quotes():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT quote_text FROM used_quotes")
    used = {r[0] for r in cur.fetchall()}
    conn.close()
    return used


def mark_quotes_used(quotes_list):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    now = datetime.now().isoformat(timespec="seconds")
    for q in quotes_list:
        q = q.strip()
        if q:
            cur.execute("INSERT OR IGNORE INTO used_quotes (quote_text, used_at) VALUES (?, ?)", (q, now))
    conn.commit()
    conn.close()


def strip_quote_author(text: str) -> str:
    """Cleans surrounding quotes and removes any trailing author attribution."""
    t = re.sub(r"\s+", " ", text).strip()
    t = t.strip("“”\"' ")
    t = re.split(r"\s+[—–-]\s+[A-Z]", t)[0].strip()
    t = t.strip("“”\"' ")
    return t


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_live_web_quotes():
    """Fetches live quotes from QuoteFancy.com and BrainyQuote.com (no local static DB)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9"
    }
    pool = []
    seen = set()

    # 1. Fetch from QuoteFancy.com
    for url in random.sample(QUOTEFANCY_URLS, k=2):
        try:
            resp = requests.get(url, headers=headers, timeout=10)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select("a.quote-a, div.q-wrapper p.quote-p a"):
                    q = strip_quote_author(a.get_text(" ", strip=True))
                    if 35 <= len(q) <= 220 and q not in seen:
                        seen.add(q)
                        pool.append({"text": q, "source": "QuoteFancy.com"})
        except Exception:
            continue

    # 2. Fetch from BrainyQuote.com
    for url in random.sample(BRAINYQUOTE_URLS, k=2):
        try:
            resp = requests.get(url, headers=headers, timeout=10)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select("a.b-qt, div.clearfix a[title='view quote']"):
                    q = strip_quote_author(a.get_text(" ", strip=True))
                    if 35 <= len(q) <= 220 and q not in seen:
                        seen.add(q)
                        pool.append({"text": q, "source": "BrainyQuote.com"})
        except Exception:
            continue

    # 3. Live API fallback (ZenQuotes) ONLY if both sites block cloud server IP
    if len(pool) < 2:
        try:
            resp = requests.get("https://zenquotes.io/api/quotes", headers=headers, timeout=10)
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
    elif len(fresh) == 1:
        return fresh[0]["text"], "", fresh[0]["source"]
    return "", "", "Unavailable (Click New Quotes to retry)"


def clean_html(raw_html):
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"The post .*? appeared first on .*?\.?$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"Read more at:.*$", "", text, flags=re.IGNORECASE).strip()
    return text


def is_junk_title(title: str) -> bool:
    t = title.strip()
    if len(t) < 18:
        return True
    if t.startswith("-") or re.fullmatch(r"[\w\.-]+\.(gov|in|org|com)", t.lower()):
        return True
    return False


def parse_entry_date(entry):
    for key in ("published", "updated"):
        val = entry.get(key)
        if val:
            try:
                dt = parsedate_to_datetime(val)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except Exception:
                pass
    return datetime.now(timezone.utc)


def score_item(title, summary, base_priority):
    blob = f"{title} {summary}".lower()
    score = base_priority * 10
    for kw in HIGH_SIGNAL_KEYWORDS:
        if kw in blob:
            score += 5
    return score


@st.cache_data(ttl=3600, show_spinner=False)
def extract_article_brief(url: str, fallback_summary: str = "") -> str:
    """Fetches the source article and extracts a crisp 2-3 sentence summary & conclusion."""
    if not url or not url.startswith("http"):
        return fallback_summary

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    try:
        resp = requests.get(url, headers=headers, timeout=10, allow_redirects=True)
        if resp.status_code != 200:
            return fallback_summary

        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
            tag.decompose()

        container = (
            soup.find("article")
            or soup.find("div", class_=re.compile(r"(entry-content|post-content|article-content|td-post-content)", re.I))
            or soup
        )

        paras = []
        skip_phrases = (
            "appeared first on", "join our whatsapp", "subscribe", "disclaimer:",
            "copyright", "all rights reserved", "follow us on", "click here to",
            "read also:", "also read:", "tags:", "leave a reply", "comment"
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
            return fallback_summary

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
        return fallback_summary


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_all_feeds(lookback_days):
    with open(FEEDS_PATH, "r", encoding="utf-8") as f:
        feeds = json.load(f)

    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    headers = {"User-Agent": "Mozilla/5.0 (compatible; CADailyBriefCloud/5.0)"}

    results = []
    seen_links = set()
    seen_titles = set()

    for cat, feed_list in feeds.items():
        for feed_info in feed_list:
            try:
                resp = requests.get(feed_info["url"], headers=headers, timeout=12)
                parsed = feedparser.parse(resp.content)
                base_priority = feed_info.get("priority", 1)
                for entry in parsed.entries[:15]:
                    link = entry.get("link", "").strip()
                    title = entry.get("title", "").strip()
                    if not link or is_junk_title(title):
                        continue
                    norm_title = re.sub(r"\W+", "", title.lower())[:60]
                    if link in seen_links or norm_title in seen_titles:
                        continue
                    dt = parse_entry_date(entry)
                    if dt < cutoff:
                        continue
                    seen_links.add(link)
                    seen_titles.add(norm_title)
                    summary = clean_html(entry.get("summary", entry.get("description", "")))
                    if summary.lower().startswith(title.lower()[:35]) or is_junk_title(summary):
                        summary = ""
                    results.append({
                        "category": cat,
                        "source": feed_info["name"],
                        "title": title,
                        "summary": summary,
                        "link": link,
                        "date": dt.astimezone().strftime("%d %b %Y"),
                        "score": score_item(title, summary, base_priority)
                    })
            except Exception:
                continue

    results.sort(key=lambda x: x["score"], reverse=True)
    return results


def get_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key, "")
    try:
        if key in st.secrets:
            val = str(st.secrets[key])
    except Exception:
        pass
    return val if val else default


def main():
    init_db()

    if "font_px" not in st.session_state:
        st.session_state["font_px"] = 15

    inject_custom_css(st.session_state["font_px"])

    # PIN Lock Screen
    required_pin = get_secret("APP_PIN", "")
    if required_pin and not st.session_state.get("authenticated", False):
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
            pin_input = st.text_input("Enter Access PIN", type="password", placeholder="••••••")
            if st.button("Unlock Workspace", type="primary", use_container_width=True):
                if pin_input == required_pin:
                    st.session_state["authenticated"] = True
                    st.rerun()
                else:
                    st.error("Incorrect PIN. Please try again.")
        st.stop()

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    default_name = get_secret("SIGN_NAME", "")
    default_mobile = get_secret("SIGN_MOBILE", "")
    default_website = get_secret("SIGN_WEBSITE", "")

    today_str = datetime.now().strftime("%d %B %Y")

    # Hero Header
    st.markdown(f"""
    <div class="hero-bar">
        <div>
            <div class="hero-title">⚖️ CA Daily Brief Studio</div>
            <div class="hero-sub">Income Tax • Ind AS • Audit • Company Law — Live Web Quotes & Full Briefs</div>
        </div>
        <div class="hero-date">{today_str}</div>
    </div>
    """, unsafe_allow_html=True)

    # Sidebar Controls & Branding
    with st.sidebar:
        st.markdown("### 👤 Your Brand Sign-Off")
        sign_name = st.text_input("Your Name", value=default_name, placeholder="e.g., CA Rahul Santwani")
        sign_mobile = st.text_input("Mobile No.", value=default_mobile, placeholder="e.g., +91 98XXX XXXXX")
        sign_website = st.text_input("Website", value=default_website, placeholder="e.g., www.rscg.in")
        st.caption("Add `SIGN_NAME`, `SIGN_MOBILE`, and `SIGN_WEBSITE` in Streamlit Secrets for automatic private fill.")

        st.divider()
        st.markdown("### ⚙️ Workspace Settings")
        st.session_state["font_px"] = st.slider("Text Size (px)", 13, 19, st.session_state["font_px"])
        lookback = st.slider("Lookback Window (Days)", 1, 7, cfg.get("lookback_days", 3))
        auto_n = st.slider("Auto-Select Top Items / Category", 1, 5, cfg.get("auto_select_per_category", 2))
        header_text = st.text_input("Greeting Header", value=cfg.get("header", "Respected Members,"))

    # Fetch Fresh Feeds
    with st.spinner("Fetching verified official & legal updates..."):
        raw_items = fetch_all_feeds(lookback)
    published_links = get_published_links()
    items = [it for it in raw_items if it["link"] not in published_links]

    # Live Web Quotes Initialization (QuoteFancy.com & BrainyQuote.com)
    if "q1" not in st.session_state:
        with st.spinner("Fetching live quotes from QuoteFancy.com & BrainyQuote.com..."):
            q1_val, q2_val, q_src = pick_two_live_quotes()
            st.session_state["q1"] = q1_val
            st.session_state["q2"] = q2_val
            st.session_state["q_src"] = q_src

    # Top Action & Search Strip
    s_col1, s_col2, s_col3 = st.columns([3, 1, 1])
    with s_col1:
        search_q = st.text_input("Search updates", placeholder="🔍 Filter by keyword (e.g., ITAT, CBDT, NFRA, Ind AS, Section 148)...", label_visibility="collapsed")
    with s_col2:
        if st.button("🔄 Refresh Feeds", use_container_width=True):
            fetch_all_feeds.clear()
            extract_article_brief.clear()
            st.rerun()
    with s_col3:
        if st.button("🎲 New Live Quotes", use_container_width=True):
            fetch_live_web_quotes.clear()
            q1_val, q2_val, q_src = pick_two_live_quotes()
            st.session_state["q1"] = q1_val
            st.session_state["q2"] = q2_val
            st.session_state["q_src"] = q_src
            st.rerun()

    filtered_items = items
    if search_q.strip():
        q_low = search_q.strip().lower()
        filtered_items = [it for it in items if q_low in it["title"].lower() or q_low in it["summary"].lower() or q_low in it["source"].lower()]

    # Main Split Layout
    left_col, right_col = st.columns([1.15, 1], gap="large")

    selected_items = []
    with left_col:
        st.markdown("#### 1. Review & Verify Updates")
        tab_labels = [f"{cat} ({sum(1 for x in filtered_items if x['category'] == cat)})" for cat in CATEGORIES]
        tabs = st.tabs(tab_labels)

        for tab, cat in zip(tabs, CATEGORIES):
            with tab:
                cat_items = [it for it in filtered_items if it["category"] == cat]
                if not cat_items:
                    st.info(f"No fresh unpublished {cat} updates in the last {lookback} days.")
                    continue

                for idx, it in enumerate(cat_items):
                    key = f"chk_{cat}_{idx}_{it['link'][:25]}"
                    default_checked = idx < auto_n

                    with st.container():
                        c1, c2 = st.columns([5.2, 1.2])
                        with c1:
                            checked = st.checkbox(f"**{it['title']}**", value=default_checked, key=key)
                            st.markdown(
                                f'<div class="badge-row"><span class="source-badge">{it["source"]}</span><span class="date-badge">• {it["date"]}</span></div>',
                                unsafe_allow_html=True
                            )
                        with c2:
                            st.link_button("Verify ↗", it["link"], use_container_width=True)
                        st.markdown("<hr style='margin:0.55rem 0; border:none; border-top:1px solid #E5E7EB;'>", unsafe_allow_html=True)

                    if checked:
                        selected_items.append(it)

    with right_col:
        st.markdown(f"""
        <div class="stat-row">
            <div class="stat-pill">
                <div class="stat-label">Fresh Updates</div>
                <div class="stat-val">{len(items)}</div>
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

        # Build Clean Digest with Full Article Briefs/Conclusions & NO Source URLs
        lines = [f"*{header_text}*", f"_Daily Professional Update — {today_str}_", ""]
        if q1.strip() or q2.strip():
            lines.append("*Quotes of the Day:*")
            if q1.strip():
                lines.append(f"1. {q1.strip()}")
            if q2.strip():
                lines.append(f"2. {q2.strip()}")
            lines.append("")

        with st.spinner("Extracting full summaries & conclusions for selected updates..."):
            for cat in CATEGORIES:
                cat_sel = [it for it in selected_items if it["category"] == cat]
                if not cat_sel:
                    continue
                lines.append(f"*{cat} Update:*")
                for n, it in enumerate(cat_sel, 1):
                    brief = extract_article_brief(it["link"], it["summary"])
                    if brief:
                        block = f"{n}. *{it['title']}*\n{brief}"
                    else:
                        block = f"{n}. *{it['title']}*"
                    lines.append(block)
                    lines.append("")

        sig_lines = []
        if sign_name.strip() or sign_mobile.strip() or sign_website.strip():
            sig_lines.append("Best Regards,")
            if sign_name.strip():
                sig_lines.append(f"*{sign_name.strip()}*")
            if sign_mobile.strip():
                sig_lines.append(f"Mob: {sign_mobile.strip()}")
            if sign_website.strip():
                sig_lines.append(f"Web: {sign_website.strip()}")
            lines.append("\n".join(sig_lines))

        draft_text = "\n".join(lines).strip()
        final_digest = st.text_area("Final Digest (Editable Before Sharing — No Source Links)", value=draft_text, height=400)

        b1, b2 = st.columns(2)
        with b1:
            if st.button("✅ Approve & Log", type="primary", use_container_width=True):
                mark_items_published(selected_items)
                mark_quotes_used([q1, q2])
                st.success("Approved & logged! Won't repeat tomorrow.")
        with b2:
            wa_url = f"https://wa.me/?text={quote_plus(final_digest)}"
            st.link_button("📲 Share on WhatsApp", wa_url, use_container_width=True)

        with st.expander("📋 1-Tap Copy Box (Telegram / LinkedIn)"):
            st.code(final_digest, language=None)


if __name__ == "__main__":
    main()
