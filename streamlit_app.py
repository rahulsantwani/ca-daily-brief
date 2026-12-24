import os
import re
import json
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
QUOTES_PATH = os.path.join(APP_DIR, "quotes.json")
DB_PATH = os.path.join(APP_DIR, "history.db")

CATEGORIES = ["Income Tax", "Ind AS", "Audit", "Company Law"]

HIGH_SIGNAL_KEYWORDS = [
    "supreme court", "high court", "cbdt", "mca", "nfra", "icai", "notification",
    "circular", "amendment", "ind as", "caro", "section 148", "section 149",
    "penalty", "audit", "statutory", "schedule iii", "ifrs", "order", "gazette",
    "itat", "tribunal", "ruling", "clarification", "extension", "due date"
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
        /* Base Editorial Palette: Ivory White, Royal Blue, Champagne Gold */
        html, body, [class*="css"] {{
            font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
            font-size: {font_px}px;
            color: #1B2A4A;
        }}
        .stApp {{
            background-color: #FAF9F5;
        }}
        .block-container {{
            padding-top: 1.5rem;
            padding-bottom: 2rem;
            max-width: 1380px;
        }}
        /* Top Banner */
        .hero-bar {{
            background: linear-gradient(135deg, #1B365D 0%, #24477A 100%);
            color: #FFFFFF;
            padding: 1.1rem 1.5rem;
            border-radius: 12px;
            border-bottom: 3px solid #C5A059;
            margin-bottom: 1.2rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.5rem;
        }}
        .hero-title {{
            font-size: 1.35rem;
            font-weight: 700;
            letter-spacing: 0.3px;
            margin: 0;
        }}
        .hero-sub {{
            font-size: 0.85rem;
            color: #E2E8F0;
            margin: 0.15rem 0 0 0;
        }}
        .hero-date {{
            background: rgba(197, 160, 89, 0.22);
            border: 1px solid #C5A059;
            color: #FFFDF7;
            padding: 0.35rem 0.85rem;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
        }}
        /* Metric Pills */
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
            padding: 0.55rem 1rem;
            flex: 1;
            min-width: 140px;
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
            font-size: 1.15rem;
            font-weight: 700;
            color: #1B365D;
        }}
        /* Update Cards */
        .update-card {{
            background: #FFFFFF;
            border: 1px solid #E5E7EB;
            border-radius: 10px;
            padding: 0.85rem 1rem;
            margin-bottom: 0.75rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }}
        .badge-row {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            margin: 0.2rem 0 0.45rem 1.7rem;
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
        .summary-text {{
            margin: 0.25rem 0 0 1.7rem;
            color: #334155;
            font-size: 0.9rem;
            line-height: 1.45;
        }}
        /* Tabs */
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
        /* Right Panel Card */
        .panel-box {{
            background: #FFFFFF;
            border: 1px solid #E5E7EB;
            border-radius: 12px;
            padding: 1rem 1.15rem;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
        }}
        /* TextArea & Inputs */
        textarea, input {{
            border-radius: 8px !important;
        }}
        /* Primary Button */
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


def get_next_two_quotes():
    with open(QUOTES_PATH, "r", encoding="utf-8") as f:
        all_quotes = json.load(f)
    if not all_quotes:
        return ["", ""]
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT quote_text FROM used_quotes")
    used = {r[0] for r in cur.fetchall()}
    available = [q for q in all_quotes if q not in used]
    if len(available) < 2:
        cur.execute("DELETE FROM used_quotes")
        conn.commit()
        available = list(all_quotes)
    conn.close()
    return available[:2]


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


def clean_html(raw_html):
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    # Strip WordPress / TaxGuru / TaxScan RSS boilerplate
    text = re.sub(r"The post .*? appeared first on .*?\.?$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"Read more at:.*$", "", text, flags=re.IGNORECASE).strip()
    if len(text) > 260:
        text = text[:257].rsplit(" ", 1)[0] + "..."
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


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_all_feeds(lookback_days):
    with open(FEEDS_PATH, "r", encoding="utf-8") as f:
        feeds = json.load(f)

    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    headers = {"User-Agent": "Mozilla/5.0 (compatible; CADailyBriefCloud/3.0)"}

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

    # Font Size Preference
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

    # Pull private signature from Streamlit Secrets if configured
    default_sig = get_secret("SIGNATURE", cfg.get("signature", ""))

    today_str = datetime.now().strftime("%d %B %Y")

    # Hero Header
    st.markdown(f"""
    <div class="hero-bar">
        <div>
            <div class="hero-title">⚖️ CA Daily Brief Studio</div>
            <div class="hero-sub">Income Tax • Ind AS • Audit • Company Law — Automated & Source-Verified</div>
        </div>
        <div class="hero-date">{today_str}</div>
    </div>
    """, unsafe_allow_html=True)

    # Sidebar Controls
    with st.sidebar:
        st.markdown("### ⚙️ Workspace Settings")
        st.session_state["font_px"] = st.slider("Text Size (px)", 13, 19, st.session_state["font_px"])
        lookback = st.slider("Lookback Window (Days)", 1, 7, cfg.get("lookback_days", 3))
        auto_n = st.slider("Auto-Select Top Items / Category", 1, 5, cfg.get("auto_select_per_category", 2))
        include_links = st.checkbox("Include Source URLs", value=cfg.get("include_source_links", True))
        header_text = st.text_input("Greeting Header", value=cfg.get("header", "Respected Members,"))
        signature = st.text_area("Brand Sign-Off / Footer", value=default_sig, height=110)
        st.caption("Tip: Add `SIGNATURE` in Streamlit Secrets so your private footer loads automatically.")

    # Fetch Fresh Feeds
    with st.spinner("Fetching verified official & legal updates..."):
        raw_items = fetch_all_feeds(lookback)
    published_links = get_published_links()
    items = [it for it in raw_items if it["link"] not in published_links]

    # Quotes Initialization
    if "q1" not in st.session_state:
        q_pair = get_next_two_quotes()
        st.session_state["q1"] = q_pair[0]
        st.session_state["q2"] = q_pair[1]

    # Top Action & Search Strip
    s_col1, s_col2, s_col3 = st.columns([3, 1, 1])
    with s_col1:
        search_q = st.text_input("Search updates", placeholder="🔍 Filter by keyword (e.g., ITAT, CBDT, NFRA, Ind AS, Section 148)...", label_visibility="collapsed")
    with s_col2:
        if st.button("🔄 Refresh Feeds", use_container_width=True):
            fetch_all_feeds.clear()
            st.rerun()
    with s_col3:
        if st.button("🎲 New Quotes", use_container_width=True):
            q_pair = get_next_two_quotes()
            st.session_state["q1"] = q_pair[0]
            st.session_state["q2"] = q_pair[1]
            st.rerun()

    filtered_items = items
    if search_q.strip():
        q_low = search_q.strip().lower()
        filtered_items = [it for it in items if q_low in it["title"].lower() or q_low in it["summary"].lower() or q_low in it["source"].lower()]

    # Main Split Layout
    left_col, right_col = st.columns([1.2, 1], gap="large")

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
                            if it["summary"]:
                                st.markdown(f'<div class="summary-text">{it["summary"]}</div>', unsafe_allow_html=True)
                        with c2:
                            st.link_button("Verify ↗", it["link"], use_container_width=True)
                        st.markdown("<hr style='margin:0.65rem 0; border:none; border-top:1px solid #E5E7EB;'>", unsafe_allow_html=True)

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

        st.markdown("#### 2. Quotes & Final Approval")
        q1 = st.text_input("Quote 1", key="q1")
        q2 = st.text_input("Quote 2", key="q2")

        # Build Clean Digest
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
                block = f"{n}. *{it['title']}*"
                if it["summary"]:
                    block += f"\n   {it['summary']}"
                if include_links and it["link"].startswith("http"):
                    block += f"\n   Source: {it['link']}"
                lines.append(block)
                lines.append("")

        if signature.strip():
            lines.append(signature.strip())

        draft_text = "\n".join(lines).strip()
        final_digest = st.text_area("Final Digest (Editable Before Sharing)", value=draft_text, height=360)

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
