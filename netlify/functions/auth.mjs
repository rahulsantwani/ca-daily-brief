import { checkPinAndIssueToken, getEnv, jsonResponse } from "./_auth.mjs";

export default async (req) => {
  if (req.method === "GET") {
    const pinRequired = Boolean(getEnv("APP_PIN"));
    return jsonResponse({
      pinRequired,
      branding: pinRequired ? null : {
        name: getEnv("SIGN_NAME"),
        mobile: getEnv("SIGN_MOBILE"),
        website: getEnv("SIGN_WEBSITE")
      }
    });
  }

  if (req.method === "POST") {
    try {
      const body = await req.json();
      const clientIp = req.headers.get("x-nf-client-connection-ip") || req.headers.get("x-forwarded-for") || "default";
      const result = await checkPinAndIssueToken(body?.pin || "", clientIp);
      const status = result.ok ? 200 : (result.locked ? 429 : 401);
      return jsonResponse(result, status);
    } catch {
      return jsonResponse({ ok: false, error: "Invalid request" }, 400);
    }
  }

  return jsonResponse({ error: "Method not allowed" }, 405);
};
