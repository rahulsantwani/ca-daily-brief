import * as cheerio from "cheerio";
import { verifyRequestAuth, jsonResponse } from "./_auth.mjs";

const BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36";

const CONCLUSION_MARKERS = [
  "held that", "observed that", "ruled that", "clarified that", "directed that",
  "effective from", "with effect from", "notified", "amended", "penalty",
  "conclusion", "in summary", "accordingly", "therefore", "bench held",
  "court held", "tribunal held", "disallowance", "quashed", "set aside",
  "applicable from", "key highlights", "mandates", "requires"
];

const SKIP_PHRASES = [
  "appeared first on", "join our whatsapp", "subscribe", "disclaimer:",
  "copyright", "all rights reserved", "follow us on", "click here to",
  "read also:", "also read:", "tags:", "leave a reply", "comment", "cookie"
];

async function resolveGoogleNewsUrl(url) {
  if (!url || !url.includes("news.google.com/")) return url;

  try {
    const u = new URL(url);
    const parts = u.pathname.split("/").filter(Boolean);
    const artIdx = parts.findIndex(p => p === "articles" || p === "read");
    if (artIdx === -1 || !parts[artIdx + 1]) return url;
    const base64Str = parts[artIdx + 1];

    // Step 1: Try direct legacy base64 URL extraction
    try {
      const padded = base64Str.replace(/-/g, "+").replace(/_/g, "/");
      const buf = Buffer.from(padded, "base64").toString("latin1");
      const match = buf.match(/https?:\/\/[^\x00-\x1f\x7f-\xff"'<> ]+/);
      if (match && !match[0].includes("news.google.com") && !buf.includes("AU_yqL")) {
        return match[0];
      }
    } catch {
      // continue to batchexecute decoder
    }

    // Step 2: Decode modern Google News CBMi... via batchexecute RPC
    const pageCtrl = new AbortController();
    const pageTimer = setTimeout(() => pageCtrl.abort(), 5000);
    const pageResp = await fetch(`https://news.google.com/rss/articles/${base64Str}`, {
      signal: pageCtrl.signal,
      headers: { "User-Agent": BROWSER_UA }
    });
    clearTimeout(pageTimer);
    if (!pageResp.ok) return url;

    const html = await pageResp.text();
    const $ = cheerio.load(html);
    const node = $("c-wiz > div[data-n-a-sg]").first();
    const sg = node.attr("data-n-a-sg");
    const ts = node.attr("data-n-a-ts");
    if (!sg || !ts) return url;

    const payload = [
      "Fbv4je",
      `["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,null,0],"${base64Str}",${ts},"${sg}"]`
    ];
    const formBody = "f.req=" + encodeURIComponent(JSON.stringify([[payload]]));

    const rpcCtrl = new AbortController();
    const rpcTimer = setTimeout(() => rpcCtrl.abort(), 5000);
    const rpcResp = await fetch("https://news.google.com/_/DotsSplashUi/data/batchexecute", {
      method: "POST",
      signal: rpcCtrl.signal,
      headers: {
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "User-Agent": BROWSER_UA
      },
      body: formBody
    });
    clearTimeout(rpcTimer);
    if (!rpcResp.ok) return url;

    const rpcText = await rpcResp.text();
    const chunks = rpcText.split("\n\n");
    if (chunks.length > 1) {
      const parsed = JSON.parse(chunks[1]);
      const inner = JSON.parse(parsed[0][2]);
      if (inner && typeof inner[1] === "string" && inner[1].startsWith("http")) {
        return inner[1];
      }
    }
  } catch {
    // fallback safely
  }
  return url;
}

async function extractOne(item) {
  const fallback = item.summary && !item.summary.toLowerCase().startsWith(item.title.toLowerCase().slice(0, 35))
    ? item.summary : "";

  if (!item.link || !item.link.startsWith("http")) {
    return { id: item.id, brief: fallback, resolvedUrl: item.link };
  }

  const targetUrl = await resolveGoogleNewsUrl(item.link);
  if (!targetUrl || targetUrl.includes("news.google.com/")) {
    return { id: item.id, brief: fallback, resolvedUrl: item.link };
  }

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 7500);
  try {
    const resp = await fetch(targetUrl, {
      signal: ctrl.signal,
      redirect: "follow",
      headers: { "User-Agent": BROWSER_UA }
    });
    clearTimeout(timer);
    if (!resp.ok) return { id: item.id, brief: fallback, resolvedUrl: targetUrl };

    const html = await resp.text();
    const $ = cheerio.load(html);
    $("script, style, nav, header, footer, aside, form, noscript").remove();

    const container = $("article, .entry-content, .post-content, .article-content, .td-post-content, .story-content").first();
    const scope = container.length ? container : $("body");

    const paras = [];
    scope.find("p").each((_, el) => {
      const txt = $(el).text().replace(/\s+/g, " ").trim();
      if (txt.length < 55) return;
      const low = txt.toLowerCase();
      if (SKIP_PHRASES.some(sp => low.includes(sp))) return;
      paras.push(txt);
    });

    if (!paras.length) return { id: item.id, brief: fallback, resolvedUrl: targetUrl };

    const firstPara = paras[0];
    let bestConclusion = "";
    let bestHits = 0;
    for (const p of paras.slice(1, 12)) {
      const low = p.toLowerCase();
      const hits = CONCLUSION_MARKERS.reduce((acc, m) => acc + (low.includes(m) ? 1 : 0), 0);
      if (hits > bestHits) {
        bestHits = hits;
        bestConclusion = p;
      }
    }

    const chosen = [firstPara];
    if (bestConclusion && bestConclusion !== firstPara) chosen.push(bestConclusion);
    else if (paras.length > 1) chosen.push(paras[1]);

    let brief = chosen.join(" ");
    if (brief.length > 480) {
      const cut = brief.slice(0, 480);
      const lastDot = cut.lastIndexOf(".");
      brief = lastDot > 220 ? cut.slice(0, lastDot + 1) : `${cut.replace(/\s+\S*$/, "")}...`;
    }
    return { id: item.id, brief, resolvedUrl: targetUrl };
  } catch {
    clearTimeout(timer);
    return { id: item.id, brief: fallback, resolvedUrl: targetUrl };
  }
}

export default async (req) => {
  const auth = verifyRequestAuth(req);
  if (!auth.ok) return jsonResponse({ error: "Unauthorized" }, 401);
  if (req.method !== "POST") return jsonResponse({ error: "Method not allowed" }, 405);

  try {
    const body = await req.json();
    const items = Array.isArray(body?.items) ? body.items.slice(0, 18) : [];
    const results = await Promise.all(items.map(extractOne));
    const briefs = {};
    for (const r of results) briefs[r.id] = r.brief;
    return jsonResponse({ briefs });
  } catch {
    return jsonResponse({ error: "Bad request" }, 400);
  }
};
