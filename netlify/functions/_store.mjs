import { getStore } from "@netlify/blobs";

const STORE_NAME = "ca-daily-brief-state";

async function readJsonKey(key, fallback) {
  try {
    const store = getStore(STORE_NAME);
    const data = await store.get(key, { type: "json" });
    return data ?? fallback;
  } catch {
    return fallback;
  }
}

async function writeJsonKey(key, value) {
  try {
    const store = getStore(STORE_NAME);
    await store.setJSON(key, value);
    return true;
  } catch {
    return false;
  }
}

export async function getPublishedItems() {
  return readJsonKey("published_items", []);
}

export async function addPublishedItems(newItems) {
  const existing = await getPublishedItems();
  const seen = new Set(existing.map(x => x.link));
  const merged = [...existing];
  for (const item of newItems) {
    if (item?.link && !seen.has(item.link)) {
      seen.add(item.link);
      merged.unshift({
        link: item.link,
        title: item.title || "",
        category: item.category || "",
        publishedAt: item.publishedAt || ""
      });
    }
  }
  const trimmed = merged.slice(0, 500);
  const durable = await writeJsonKey("published_items", trimmed);
  return { items: trimmed, durable };
}

export async function removePublishedItem(link) {
  const existing = await getPublishedItems();
  const filtered = existing.filter(x => x.link !== link);
  const durable = await writeJsonKey("published_items", filtered);
  return { items: filtered, durable };
}

export async function getUsedQuotes() {
  return readJsonKey("used_quotes", []);
}

export async function addUsedQuotes(quotes) {
  const existing = await getUsedQuotes();
  const set = new Set(existing);
  for (const q of quotes) {
    const clean = String(q || "").trim();
    if (clean) set.add(clean);
  }
  const trimmed = Array.from(set).slice(-300);
  const durable = await writeJsonKey("used_quotes", trimmed);
  return { quotes: trimmed, durable };
}
