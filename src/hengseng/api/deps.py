"""FastAPI dependency definitions — isolated to avoid circular imports."""

from __future__ import annotations

from hengseng.db import Database


def get_db() -> Database:
    """Dependency — overridable in tests via app.dependency_overrides[get_db]."""
    return Database()
