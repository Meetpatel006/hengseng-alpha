"""FastAPI application factory with lifespan, static files, and Jinja2 templates."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from hengseng.db import Database

_HERE = Path(__file__).parent
STATIC_DIR = _HERE / "static"
TEMPLATES_DIR = _HERE / "templates"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = Database()
    db.init_db()
    yield


app = FastAPI(
    title="HengSeng Sentiment Alpha Terminal",
    description="HKEX & KRX multi-source social & news sentiment pipeline with n+1 OOS price prediction",
    version="0.1.0",
    lifespan=lifespan,
)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Re-export get_db from deps so tests can import it from app.py
from hengseng.api.deps import get_db as get_db  # noqa: E402, F401

# Import and include routes after app+templates are defined
from hengseng.api import routes as _routes  # noqa: E402, F401

app.include_router(_routes.router)
