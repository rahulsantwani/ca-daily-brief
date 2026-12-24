# CA Daily Brief Cloud — 3-Minute Free Deployment Guide

## Option A: Free Cloud Hosting (Streamlit Community Cloud — Recommended)
Access from any mobile or laptop with zero server maintenance:

1. Create a **GitHub** repository (public or private) and upload all files from this folder.
2. Go to **https://share.streamlit.io** and sign in with GitHub.
3. Click **Create app** → **Yup, I have an app** → select your repository, branch `main`, and file `streamlit_app.py`.
4. *(Optional Security)* Click **Advanced settings → Secrets** and add:
   ```toml
   APP_PIN = "1234"
   ```
   (Replace `1234` with your private PIN so only you can open it.)
5. Click **Deploy!** You will get a live `https://your-name.streamlit.app` URL.
6. Bookmark that URL on your phone's home screen. At 11:00 AM daily, open it, verify sources, and tap **Share on WhatsApp** or **1-Tap Copy**.

## Option B: Self-Hosted Cloud (Docker + Cloudflare Tunnel)
If you want to host it on your own domain (e.g., `brief.yourdomain.in`):
```bash
docker compose up -d
```
Then point your Cloudflare Tunnel to `http://localhost:8501`.
