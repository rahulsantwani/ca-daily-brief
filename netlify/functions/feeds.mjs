import crypto from "node:crypto";
import { XMLParser } from "fast-xml-parser";
import * as cheerio from "cheerio";
import { verifyRequestAuth, jsonResponse } from "./_auth.mjs";
import { getPublishedItems } from "./_store.mjs";

const FEEDS = {
  "Income Tax": [
    { name: "TaxGuru - Income Tax", url: "https://taxguru.in/income-tax/feed/", priority: 3 },
    { name: "CBDT & Income Tax Circulars", url: "https://news.google.com/rss/search?q=CBDT+notification+OR+CBDT+circular+OR+%22Income+Tax+Act%22+when:7d&hl=en-IN&gl=IN&ceid=IN:en", priority: 3 },
    { name: "Income Tax Rulings (HC/SC/ITAT)", url: "https://news.google.com/rss/search?q=ITAT+OR+%22High+Court%22+%22Income+Tax%22+OR+%22Supreme+Court%22+%22Income+Tax%22+when:7d&hl=en-IN&gl=IN&ceid=IN:en", priority: 2 }
  ],
  "IDT / GST": [
    { name: "TaxGuru - GST", url: "https://taxguru.in/goods-and-service-tax/feed/", priority: 3 },
    { name: "CBIC & GST Council Updates", url: "https://news.google.com/rss/search?q=CBIC+notification+OR+CBIC+circular+OR+%22GST+Council%22+OR+CGST+amendment+when:7d&hl=en-IN&gl=IN&ceid=IN:en", priority: 3 },
    { name: "GST Rulings (HC/GSTAT)", url: "https://news.google.com/rss/search?q=GST+%22High+Court%22+OR+GSTAT+OR+%22Input+Tax+Credit%22+GST+when:7d&hl=en-IN&gl=IN&ceid=IN:en", priority: 2 }
  ],
  "Ind AS": [
    { name: "TaxGuru - CA & Accounting", url: "https://taxguru.in/chartered-accountant/feed/", priority: 2 },
    { name: "Ind AS & Accounting Standards", url: "https://news.google.com/rss/search?q=%22Ind+AS%22+OR+%22Accounting+Standard%22+ICAI+when:14d&hl=en-IN&gl=IN&ceid=IN:en", priority: 3 },
    { name: "IFRS & Schedule III Updates", url: "https://news.google.com/rss/search?q=IFRS+accounting+OR+%22Schedule+III%22+OR+%22Ind+AS+118%22+when:14d&hl=en-IN&gl=IN&ceid=IN:en", priority: 2 }
  ],
  "Audit": [
    { name: "NFRA Orders & Circulars", url: "https://news.google.com/rss/search?q=NFRA+order+OR+NFRA+penalty+OR+NFRA+audit+when:14d&hl=en-IN&gl=IN&ceid=IN:en", priority: 3 },
    { name: "ICAI Audit & CARO Updates", url: "https://news.google.com/rss/search?q=ICAI+audit+OR+%22statutory+audit%22+OR+CARO+OR+%22tax+audit%22+when:14d&hl=en-IN&gl=IN&ceid=IN:en", priority: 3 }
  ],
  "Company Law": [
    { name: "TaxGuru - Company Law", url: "https://taxguru.in/company-law/feed/", priority: 3 },
    { name: "MCA & Companies Act Updates", url: "https://news.google.com/rss/search?q=MCA+notification+OR+%22Companies+Act%22+amendment+OR+NCLT+OR+NCLAT+when:7d&hl=en-IN&gl=IN&ceid=IN:en", priority: 3 }
  ],
  "MSME": [
    { name: "MSME Ministry, MSMED & TReDS", url: "https://news.google.com/rss/search?q=MSMED+Act+OR+Udyam+registration+OR+TReDS+MSME+OR+MSEFC+when:14d&hl=en-IN&gl=IN&ceid=IN:en", priority: 3 },
    { name: "MSME 43B(h) & Payment Rulings", url: "https://news.google.com/rss/search?q=MSME+%2243B%22+OR+%22delayed+payment%22+MSME+OR+MSME+notification+India+when:14d&hl=en-IN&gl=IN&ceid=IN:en", priority: 2 }
  ]
};

const KEYWORDS = [
  "supreme court", "high court", "cbdt", "cbic", "gst", "gstr", "itc", "cgst", "igst",
  "mca", "nfra", "icai", "notification", "circular", "amendment", "ind as", "caro",
  "section 148", "section 149", "section 43b", "msme", "msmed", "udyam", "treds", "msefc",
  "penalty", "audit", "statutory", "schedule iii", "ifrs", "order", "gazette",
  "itat", "gstat", "nclt", "nclat", "tribunal", "ruling", "clarification", "extension", "due date"
];
const KW_REGEX = KEYWORDS.map(k => new RegExp(`\\b${k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "i"));

const parser = new XMLParser({ ignoreAttributes: false, attributeNamePrefix: "@_" });

function cleanText(raw) {
  if (!raw) return "";
  const $ = cheerio.load(String(raw));
  let text = $.text().replace(/\s+/g, " ").trim();
  text = text.replace(/The post .*? appeared first on .*?\.?$/i, "").trim();
  text = text.replace(/Read more at:.*$/i, "").trim();
  return text;
}

function isJunk(t) {
  const s = (t || "").trim();
  return s.length < 18 || s.startsWith("-") || /^[\w.-]+\.(gov|in|org|com)$/i.test(s);
}

function formatIST(dateObj) {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric"
  }).format(dateObj);
}

function scoreItem(title, summary, basePriority) {
  const blob = `${title} ${summary}`;
  let score = basePriority * 10;
  for (const rx of KW_REGEX) {
    if (rx.test(blob)) score += 5;
  }
  return score;
}

async function fetchOne(category, feed, cutoffMs) {
  const health = { category, name: feed.name, status: "OK", count: 0 };
  const items = [];
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 9000);

  try {
    const resp = await fetch(feed.url, {
      signal: ctrl.signal,
      headers: { "User-Agent": "Mozilla/5.0 (compatible; CADailyBriefNetlify/2.0)" }
    });
    clearTimeout(timer);
    if (!resp.ok) {
      health.status = `HTTP ${resp.status}`;
      return { items, health };
    }
    const ctype = (resp.headers.get("content-type") || "").toLowerCase();
    const xml = await resp.text();
    const headSnippet = xml.slice(0, 600).toLowerCase();
    if (ctype.includes("text/html") && !headSnippet.includes("<rss") && !headSnippet.includes("<feed")) {
      health.status = "HTML (Not RSS)";
      return { items, health };
    }

    const parsed = parser.parse(xml);
    const rawEntries = parsed?.rss?.channel?.item || parsed?.feed?.entry || [];
    const list = Array.isArray(rawEntries) ? rawEntries : [rawEntries];

    for (const entry of list.slice(0, 18)) {
      const title = cleanText(typeof entry.title === "object" ? entry.title["#text"] : entry.title);
      const linkObj = entry.link;
      const link = (typeof linkObj === "object" ? (linkObj["@_href"] || linkObj["#text"]) : linkObj || "").trim();
      if (!link || isJunk(title)) continue;

      const dateStr = entry.pubDate || entry.published || entry.updated || "";
      const parsedDate = dateStr ? new Date(dateStr) : new Date();
      const dt = Number.isNaN(parsedDate.getTime()) ? new Date() : parsedDate;
      if (dt.getTime() < cutoffMs) continue;

      let summary = cleanText(entry.description || entry.summary || "");
      if (isJunk(summary)) summary = "";

      const id = crypto.createHash("sha1").update(link).digest("hex").slice(0, 12);
      items.push({
        id,
        category,
        source: feed.name,
        title,
        summary,
        link,
        date: formatIST(dt),
        score: scoreItem(title, summary, feed.priority || 1)
      });
    }
    health.count = items.length;
    if (items.length === 0) health.status = "0 items";
  } catch (err) {
    clearTimeout(timer);
    health.status = err.name === "AbortError" ? "Timeout" : "Error";
  }
  return { items, health };
}

export default async (req) => {
  const auth = verifyRequestAuth(req);
  if (!auth.ok) return jsonResponse({ error: "Unauthorized" }, 401);

  const url = new URL(req.url);
  const lookback = Math.min(14, Math.max(1, parseInt(url.searchParams.get("days") || "5", 10) || 5));
  const cutoffMs = Date.now() - lookback * 86400 * 1000;

  const jobs = [];
  for (const [cat, list] of Object.entries(FEEDS)) {
    for (const feed of list) jobs.push(fetchOne(cat, feed, cutoffMs));
  }

  const [settled, published] = await Promise.all([Promise.all(jobs), getPublishedItems()]);
  const pubLinks = new Set(published.map(p => p.link));

  const rawItems = [];
  const health = [];
  for (const r of settled) {
    rawItems.push(...r.items);
    health.push(r.health);
  }

  rawItems.sort((a, b) => b.score - a.score);
  const seenLinks = new Set();
  const seenTitles = new Set();
  const deduped = [];

  for (const it of rawItems) {
    const normTitle = it.title.toLowerCase().replace(/\W+/g, "").slice(0, 60);
    if (pubLinks.has(it.link) || seenLinks.has(it.link) || seenTitles.has(normTitle)) continue;
    seenLinks.add(it.link);
    seenTitles.add(normTitle);
    deduped.push(it);
  }

  return jsonResponse({ items: deduped, health, published });
};
