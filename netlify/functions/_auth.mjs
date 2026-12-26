import crypto from "node:crypto";
import { getStore } from "@netlify/blobs";

export function getEnv(key, fallback = "") {
  return (process.env[key] || fallback).trim();
}

function signToken(pin) {
  return crypto.createHmac("sha256", pin).update("ca-daily-brief-session-v2").digest("hex");
}

export function verifyRequestAuth(req) {
  const requiredPin = getEnv("APP_PIN");
  if (!requiredPin) return { ok: true, pinRequired: false };

  const token = req.headers.get("x-session-token") || "";
  const expected = signToken(requiredPin);
  if (token.length !== expected.length) return { ok: false, pinRequired: true };

  const match = crypto.timingSafeEqual(Buffer.from(token), Buffer.from(expected));
  return { ok: match, pinRequired: true };
}

async function getLockState(ipKey) {
  try {
    const store = getStore("ca-daily-brief-auth");
    return (await store.get(ipKey, { type: "json" })) || { fails: 0, lockUntil: 0 };
  } catch {
    return { fails: 0, lockUntil: 0 };
  }
}

async function setLockState(ipKey, state) {
  try {
    const store = getStore("ca-daily-brief-auth");
    await store.setJSON(ipKey, state);
  } catch {
    // ignore if blobs unavailable locally
  }
}

export async function checkPinAndIssueToken(submittedPin, clientIp = "default") {
  const requiredPin = getEnv("APP_PIN");
  if (!requiredPin) {
    return {
      ok: true,
      pinRequired: false,
      token: "",
      branding: {
        name: getEnv("SIGN_NAME"),
        mobile: getEnv("SIGN_MOBILE"),
        website: getEnv("SIGN_WEBSITE")
      }
    };
  }

  const ipKey = "lock_" + crypto.createHash("sha256").update(clientIp).digest("hex").slice(0, 16);
  const state = await getLockState(ipKey);
  const now = Date.now();

  if (state.lockUntil && now < state.lockUntil) {
    const waitSec = Math.ceil((state.lockUntil - now) / 1000);
    return { ok: false, pinRequired: true, locked: true, error: `Too many failed attempts. Locked for ${waitSec}s.` };
  }

  const a = Buffer.from(String(submittedPin || "").trim());
  const b = Buffer.from(requiredPin);
  const valid = a.length === b.length && crypto.timingSafeEqual(a, b);

  if (!valid) {
    const fails = (state.fails || 0) + 1;
    if (fails >= 5) {
      await setLockState(ipKey, { fails: 0, lockUntil: now + 60_000 });
      return { ok: false, pinRequired: true, locked: true, error: "5 failed attempts. Locked for 60 seconds." };
    }
    await setLockState(ipKey, { fails, lockUntil: 0 });
    return { ok: false, pinRequired: true, error: `Incorrect PIN. ${5 - fails} attempts remaining.` };
  }

  await setLockState(ipKey, { fails: 0, lockUntil: 0 });
  return {
    ok: true,
    pinRequired: true,
    token: signToken(requiredPin),
    branding: {
      name: getEnv("SIGN_NAME"),
      mobile: getEnv("SIGN_MOBILE"),
      website: getEnv("SIGN_WEBSITE")
    }
  };
}

export function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store"
    }
  });
}
