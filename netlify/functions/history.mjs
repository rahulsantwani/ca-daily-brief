import { verifyRequestAuth, jsonResponse } from "./_auth.mjs";
import { getPublishedItems, addPublishedItems, removePublishedItem, addUsedQuotes } from "./_store.mjs";

export default async (req) => {
  const auth = verifyRequestAuth(req);
  if (!auth.ok) return jsonResponse({ error: "Unauthorized" }, 401);

  if (req.method === "GET") {
    const items = await getPublishedItems();
    return jsonResponse({ items });
  }

  if (req.method === "POST") {
    try {
      const body = await req.json();
      const items = Array.isArray(body?.items) ? body.items : [];
      const quotes = Array.isArray(body?.quotes) ? body.quotes : [];
      const pubRes = await addPublishedItems(items);
      if (quotes.length) await addUsedQuotes(quotes);
      return jsonResponse({ ok: true, durable: pubRes.durable, items: pubRes.items });
    } catch {
      return jsonResponse({ error: "Bad request" }, 400);
    }
  }

  if (req.method === "DELETE") {
    try {
      const body = await req.json();
      const link = String(body?.link || "").trim();
      if (!link) return jsonResponse({ error: "Missing link" }, 400);
      const res = await removePublishedItem(link);
      return jsonResponse({ ok: true, durable: res.durable, items: res.items });
    } catch {
      return jsonResponse({ error: "Bad request" }, 400);
    }
  }

  return jsonResponse({ error: "Method not allowed" }, 405);
};
