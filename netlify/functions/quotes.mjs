import * as cheerio from "cheerio";
import { verifyRequestAuth, jsonResponse } from "./_auth.mjs";
import { getUsedQuotes } from "./_store.mjs";

const QUOTEFANCY = [
  "https://quotefancy.com/discipline-quotes",
  "https://quotefancy.com/success-quotes",
  "https://quotefancy.com/integrity-quotes",
  "https://quotefancy.com/wisdom-quotes",
  "https://quotefancy.com/leadership-quotes",
  "https://quotefancy.com/motivational-quotes"
];

const BRAINYQUOTE = [
  "https://www.brainyquote.com/topics/motivational-quotes",
  "https://www.brainyquote.com/topics/success-quotes",
  "https://www.brainyquote.com/topics/wisdom-quotes",
  "https://www.brainyquote.com/topics/leadership-quotes"
];

function stripAuthor(text) {
  let t = String(text || "").replace(/\s+/g, " ").trim();
  t = t.replace(/^[“”"'\s]+|[“”"'\s]+$/g, "");
  t = t.replace(/\s+[—–-]\s+[A-Z][A-Za-z.\s']{1,45}$/, "").trim();
  return t.replace(/^[“”"'\s]+|[“”"'\s]+$/g, "");
}

function pickRandom(arr, count) {
  const copy = [...arr];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy.slice(0, count);
}

async function scrapeQuotes(url, source, selector) {
  const out = [];
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 7000);
  try {
    const resp = await fetch(url, {
      signal: ctrl.signal,
      headers: {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9"
      }
    });
    clearTimeout(timer);
    if (!resp.ok) return out;
    const html = await resp.text();
    const $ = cheerio.load(html);
    $(selector).each((_, el) => {
      const q = stripAuthor($(el).text());
      if (q.length >= 35 && q.length <= 220) out.push({ text: q, source });
    });
  } catch {
    clearTimeout(timer);
  }
  return out;
}

export default async (req) => {
  const auth = verifyRequestAuth(req);
  if (!auth.ok) return jsonResponse({ error: "Unauthorized" }, 401);

  const jobs = [
    ...pickRandom(QUOTEFANCY, 2).map(u => scrapeQuotes(u, "QuoteFancy.com", "a.quote-a, div.q-wrapper p.quote-p a")),
    ...pickRandom(BRAINYQUOTE, 2).map(u => scrapeQuotes(u, "BrainyQuote.com", "a.b-qt, div.clearfix a[title='view quote']"))
  ];

  const [settled, usedList] = await Promise.all([Promise.all(jobs), getUsedQuotes()]);
  const usedSet = new Set(usedList);

  const seen = new Set();
  const pool = [];
  for (const list of settled) {
    for (const item of list) {
      if (!seen.has(item.text)) {
        seen.add(item.text);
        pool.push(item);
      }
    }
  }

  if (pool.length < 2) {
    try {
      const resp = await fetch("https://zenquotes.io/api/quotes");
      if (resp.ok) {
        const data = await resp.json();
        for (const item of data) {
          const q = stripAuthor(item.q);
          if (q.length >= 35 && q.length <= 220 && !seen.has(q)) {
            seen.add(q);
            pool.push({ text: q, source: "ZenQuotes Live" });
          }
        }
      }
    } catch {
      // ignore
    }
  }

  const fresh = pool.filter(p => !usedSet.has(p.text));
  const sourcePool = fresh.length >= 2 ? fresh : pool;
  const chosen = pickRandom(sourcePool, 2);

  return jsonResponse({
    q1: chosen[0]?.text || "",
    q2: chosen[1]?.text || "",
    source: chosen.length === 2 ? `${chosen[0].source} & ${chosen[1].source}` : (chosen[0]?.source || "Unavailable")
  });
};
