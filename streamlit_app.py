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
    page_title="CA Daily Brief Cloud",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="collapsed"
)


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
    if len(text) > 280:
        text = text[:277].rsplit(" ", 1)[0] + "..."
    return text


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
    headers = {"User-Agent": "Mozilla/5.0 (compatible; CADailyBriefCloud/2.0)"}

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
                    norm_title = re.sub(r"\W+", "", title.lower())[:60]
                    if not link or link in seen_links or norm_title in seen_titles:
                        continue
                    dt = parse_entry_date(entry)
                    if dt < cutoff:
                        continue
                    seen_links.add(link)
                    seen_titles.add(norm_title)
                    summary = clean_html(entry.get("summary", entry.get("description", "")))
                    if summary.lower().startswith(title.lower()[:40]):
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


def main():
    init_db()

    # Optional PIN protection via Streamlit Secrets or Environment Variable (APP_PIN)
    required_pin = os.environ.get("APP_PIN", "")
    try:
        if "APP_PIN" in st.secrets:
            required_pin = str(st.secrets["APP_PIN"])
    except Exception:
        pass

    if required_pin and not st.session_state.get("authenticated", False):
        st.title("⚖️ CA Daily Brief Cloud")
        pin_input = st.text_input("Enter Access PIN", type="password")
        if st.button("Unlock", type="primary"):
            if pin_input == required_pin:
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                st.error("Incorrect PIN.")
        st.stop()

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    # Header
    col_h1, col_h2 = st.columns([4, 1])
    with col_h1:
        st.markdown("### ⚖️ CA Daily Brief Cloud")
        st.caption("Automated Official & Legal Feeds • Auto-Drafted • Mobile & Laptop Ready")
    with col_h2:
        if st.button("🔄 Refresh Feeds", use_container_width=True):
            fetch_all_feeds.clear()
            st.rerun()

    # Sidebar Settings
    with st.sidebar:
        st.header("Settings")
        lookback = st.slider("Lookback Window (Days)", 1, 7, cfg.get("lookback_days", 3))
        auto_n = st.slider("Auto-Select Top Items / Category", 1, 5, cfg.get("auto_select_per_category", 2))
        include_links = st.checkbox("Include Source URLs", value=cfg.get("include_source_links", True))
        header_text = st.text_input("Greeting Header", value=cfg.get("header", "Respected Members,"))
        signature = st.text_area("Brand Sign-Off / Footer", value=cfg.get("signature", ""), height=110)

    # Fetch & Filter Already Published
    with st.spinner("Fetching verified feeds (CBDT, ICAI, NFRA, MCA, TaxGuru, TaxScan, LiveLaw)..."):
        raw_items = fetch_all_feeds(lookback)
    published_links = get_published_links()
    items = [it for it in raw_items if it["link"] not in published_links]

    # Quotes
    if "q1" not in st.session_state:
        q_pair = get_next_two_quotes()
        st.session_state["q1"] = q_pair[0]
        st.session_state["q2"] = q_pair[1]

    # Responsive Layout: 2 columns on desktop, stacks cleanly on mobile
    left_col, right_col = st.columns([1.15, 1], gap="large")

    selected_items = []
    with left_col:
        st.markdown("#### 1. Review & Verify Updates")
        tabs = st.tabs(CATEGORIES)
        for tab, cat in zip(tabs, CATEGORIES):
            with tab:
                cat_items = [it for it in items if it["category"] == cat]
                if not cat_items:
                    st.info(f"No new unpublished {cat} updates in the last {lookback} days.")
                    continue
                for idx, it in enumerate(cat_items):
                    key = f"chk_{cat}_{idx}_{it['link'][:25]}"
                    default_checked = idx < auto_n
                    c1, c2 = st.columns([5, 1.3])
                    with c1:
                        checked = st.checkbox(f"**{it['title']}**", value=default_checked, key=key)
                        st.caption(f"{it['source']} • {it['date']}")
                        if it["summary"]:
                            st.write(it["summary"])
                    with c2:
                        st.link_button("Verify ↗", it["link"], use_container_width=True)
                    st.divider()
                    if checked:
                        selected_items.append(it)

    with right_col:
        st.markdown("#### 2. Quotes & Final Approval")
        q1 = st.text_input("Quote 1", key="q1")
        q2 = st.text_input("Quote 2", key="q2")

        # Build Digest
        today_str = datetime.now().strftime("%d %B %Y")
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
        final_digest = st.text_area("Edit Before Sharing (WhatsApp / Telegram Ready)", value=draft_text, height=380)

        # Action Row
        b1, b2 = st.columns(2)
        with b1:
            if st.button("✅ Approve & Log (No Repeats)", type="primary", use_container_width=True):
                mark_items_published(selected_items)
                mark_quotes_used([q1, q2])
                st.success("Approved & logged! These items & quotes won't repeat tomorrow.")
        with b2:
            wa_url = f"https://wa.me/?text={quote_plus(final_digest)}"
            st.link_button("📲 Share on WhatsApp", wa_url, use_container_width=True)

        with st.expander("📋 1-Tap Copy Box (Mobile & Desktop)"):
            st.code(final_digest, language=None)


if __name__ == "__main__":
    main()
