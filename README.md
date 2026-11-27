# HengSeng Sentiment Price Prediction Agent

Multi-source social & news sentiment pipeline for **HKEX (Hang Seng)** and **KRX (Korea Exchange)** equities with strict UTC alignment, technical + sentiment feature engineering, `n+1` price forecasting with purged walk-forward out-of-sample validation, SQLite persistence, and a FastAPI + HTML visual analytics terminal.

## Quickstart

```bash
uv sync --extra dev
uv run hengseng-run --mode full
uv run uvicorn hengseng.api.app:app --host 127.0.0.1 --port 8000
```
