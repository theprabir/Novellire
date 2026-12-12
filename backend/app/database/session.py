"""Database session management for Novellire projects.

Each project has its own SQLite database file at `.novellire/project.db`.
This module provides engine creation, session factories, and utilities.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Generator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlmodel import SQLModel

from app.database.models import get_all_models

# Per-project engines cache: project_id -> Engine
_engines: dict[str, Engine] = {}
_session_factories: dict[str, sessionmaker] = {}


def get_database_path(project_root: Path) -> Path:
    """Resolve the database file path for a project.

    Reads from .novellire/project.json if available, otherwise uses default.
    """
    marker_path = project_root / ".novellire" / "project.json"
    if marker_path.is_file():
        try:
            import json
            with marker_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
                db_rel = data.get("database_path", ".novellire/project.db")
                return (project_root / db_rel).resolve()
        except Exception:
            pass
    return (project_root / ".novellire" / "project.db").resolve()


def create_engine_for_project(project_root: Path, *, echo: bool = False) -> Engine:
    """Create a SQLAlchemy engine for the project's database."""
    db_path = get_database_path(project_root)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # SQLite connection string with WAL mode for better concurrency
    url = f"sqlite:///{db_path.as_posix()}?check_same_thread=False"

    engine = create_engine(
        url,
        echo=echo,
        pool_pre_ping=True,
        connect_args={"timeout": 30},
    )

    # Enable WAL mode and foreign keys on connect
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    return engine


def get_engine(project_root: Path) -> Engine:
    """Get or create the engine for a project (cached by project_id)."""
    # Use project root as cache key - we read project_id from marker
    marker_path = project_root / ".novellire" / "project.json"
    project_id = "unknown"
    if marker_path.is_file():
        try:
            import json
            with marker_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
                project_id = data.get("project_id", "unknown")
        except Exception:
            pass

    if project_id not in _engines:
        _engines[project_id] = create_engine_for_project(project_root)
        _session_factories[project_id] = sessionmaker(
            bind=_engines[project_id], class_=Session, expire_on_commit=False
        )
    return _engines[project_id]


def get_session_factory(project_root: Path) -> sessionmaker:
    """Get the session factory for a project."""
    get_engine(project_root)
    return _session_factories[project_id_from_root(project_root)]


def project_id_from_root(project_root: Path) -> str:
    """Extract project_id from marker file."""
    marker_path = project_root / ".novellire" / "project.json"
    if marker_path.is_file():
        try:
            import json
            with marker_path.open("r", encoding="utf-8") as f:
                return json.load(f).get("project_id", "unknown")
        except Exception:
            pass
    return "unknown"


@contextlib.contextmanager
def session_scope(project_root: Path) -> Generator[Session, None, None]:
    """Provide a transactional scope around a series of operations."""
    factory = get_session_factory(project_root)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_database(project_root: Path) -> None:
    """Create all tables in the project database."""
    engine = get_engine(project_root)
    SQLModel.metadata.create_all(engine)


def drop_database(project_root: Path) -> None:
    """Drop all tables in the project database (use with caution!)."""
    engine = get_engine(project_root)
    SQLModel.metadata.drop_all(engine)


def close_project_database(project_root: Path) -> None:
    """Close and remove the cached engine for a project."""
    project_id = project_id_from_root(project_root)
    if project_id in _engines:
        _engines[project_id].dispose()
        del _engines[project_id]
    if project_id in _session_factories:
        del _session_factories[project_id]


def close_all_databases() -> None:
    """Close all cached engines (used on application shutdown)."""
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()
    _session_factories.clear()


def database_exists(project_root: Path) -> bool:
    """Check if the database file exists."""
    return get_database_path(project_root).is_file()


def get_database_size(project_root: Path) -> int:
    """Return database file size in bytes."""
    path = get_database_path(project_root)
    return path.stat().st_size if path.is_file() else 0


def vacuum_database(project_root: Path) -> None:
    """Run VACUUM on the project database to reclaim space."""
    engine = get_engine(project_root)
    with engine.connect() as conn:
        conn.exec_driver_sql("VACUUM")


__all__ = [
    "get_database_path",
    "create_engine_for_project",
    "get_engine",
    "get_session_factory",
    "session_scope",
    "init_database",
    "drop_database",
    "close_project_database",
    "close_all_databases",
    "database_exists",
    "get_database_size",
    "vacuum_database",
    "project_id_from_root",
]