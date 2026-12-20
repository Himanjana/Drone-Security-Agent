# Drone Security Analyst Agent
Run locally: `pip install -r requirements.txt && streamlit run app.py`
Tests: `pytest -q`

## Deploy (free, ~5 min) — Streamlit Community Cloud
1. Push this folder to a GitHub repo (public is easiest; the repo link is NOT what you submit).
2. Go to https://share.streamlit.io → New app → pick repo → main file `app.py` → Deploy.
3. (Optional) App settings → Secrets: `ANTHROPIC_API_KEY = "sk-..."` to enable Claude-powered Q&A.
4. Open the URL in an incognito window to confirm it is public.

Alternative: Hugging Face Spaces → New Space → SDK: Streamlit → upload files.
