"""Engine + session factory.

Picks the database URL from settings. Defaults to the local SQLite file so the
schema and sample data can be created and tested without Docker; switch to
POSTGRES_URL for the full stack.

    from database.session import get_engine, get_sessionmaker, session_scope
    with session_scope() as s:
        s.add(obj)
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from config.settings import settings


def resolve_url(url: Optional[str] = None) -> str:
    """Return the DB URL to use (explicit > sqlite default from settings)."""
    return url or settings.SQLITE_URL


def get_engine(url: Optional[str] = None, echo: bool = False) -> Engine:
    resolved = resolve_url(url)
    connect_args = {"check_same_thread": False} if resolved.startswith("sqlite") else {}
    return create_engine(resolved, echo=echo, future=True, connect_args=connect_args)


def get_sessionmaker(url: Optional[str] = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(url), autoflush=False, expire_on_commit=False, future=True)


@contextmanager
def session_scope(url: Optional[str] = None) -> Iterator[Session]:
    """Transactional session context (commit on success, rollback on error)."""
    factory = get_sessionmaker(url)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
