# CA Daily Brief Studio (Production)

Automated, source-verified daily update studio for Chartered Accountants covering **Income Tax**, **IDT / GST**, **Ind AS**, **Audit**, **Company Law**, and **MSME**.

## Streamlit Community Cloud Setup
1. Upload `streamlit_app.py`, `feeds.json`, `config.json`, `requirements.txt`, and `.streamlit/config.toml` to your GitHub repo.
2. In **Streamlit → App Settings → Secrets**, add:
```toml
APP_PIN = "YourStrongPinHere"
SIGN_NAME = "CA Rahul Santwani"
SIGN_MOBILE = "+91 9766731340"
SIGN_WEBSITE = "www.rscg.in"
# Optional (for permanent history on Streamlit Cloud):
# DATABASE_URL = "postgresql://user:password@host/dbname?sslmode=require"
```
