# Deploy CA Daily Brief Studio v2 on Netlify + GoDaddy Domain (Free)

## What's Fixed in v2
- **Real Google News URL Decoder (`brief.mjs`):** Decodes `news.google.com/rss/articles/CBMi...` links to the actual publisher URL before extracting full summaries & conclusions.
- **Cross-Device Durable Persistence (`@netlify/blobs`):** Published history and used quotes sync automatically across your mobile and laptop — zero external DB setup required.
- **Brute-Force PIN Lockout (`_auth.mjs`):** Timing-safe PIN comparison with 5-attempt / 60-second lockout stored in Netlify Blobs.
- **HTML vs. RSS Detection (`feeds.mjs`):** Feed Health modal accurately flags HTML endpoints, timeouts, HTTP errors, and 0-item feeds.

## Deployment Steps
1. Create a **Private** GitHub repo (e.g., `ca-daily-brief-netlify`) and upload all files inside this folder.
2. In **https://app.netlify.com** → **Add new site** → **Import an existing project** → **GitHub** → select your repo → **Deploy site**.
3. In Netlify → **Site configuration** → **Environment variables**, add:
   - `APP_PIN` = Your strong secret PIN
   - `SIGN_NAME` = `CA Your Name`
   - `SIGN_MOBILE` = `+91 XXXXX XXXXX`
   - `SIGN_WEBSITE` = `www.yourwebsite.in`
4. Trigger a redeploy (**Deploys → Trigger deploy → Deploy site**).
5. In Netlify → **Domain management** → add `brief.yourdomain.in`, then add a **CNAME** record in GoDaddy DNS (`Name: brief`, `Value: <your-site>.netlify.app`).
