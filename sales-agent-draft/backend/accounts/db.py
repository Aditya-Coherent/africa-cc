"""FastAPI DB dependency — wraps backend.database.get_session as a generator."""
from __future__ import annotations

from typing import Generator

from sqlalchemy.orm import Session

from backend.database import get_session


def get_db() -> Generator[Session, None, None]:
    """Yields a SQLAlchemy session bound to the backend's Postgres engine, closes on exit."""
    db = get_session()
    try:
        yield db
    finally:
        db.close()
