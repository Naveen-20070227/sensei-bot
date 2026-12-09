"""SQLAlchemy engine, session factory, connection pooling, and Alembic schema checks."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import Settings

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Base(DeclarativeBase):
    """Declarative base for all Sensei Bot SQLAlchemy models."""


def _normalize_db_url(database_url: str) -> str:
    trimmed = database_url.strip()
    if trimmed.startswith("postgres://"):
        return "postgresql://" + trimmed[len("postgres://") :]
    return trimmed


def create_db_engine(database_url: str, settings: Optional[Settings] = None) -> Engine:
    """Create a SQLAlchemy engine with SQLite WAL/FK pragmas or PostgreSQL connection pooling."""
    normalized_url = _normalize_db_url(database_url)
    if normalized_url.startswith("sqlite"):
        engine = create_engine(
            normalized_url,
            connect_args={"check_same_thread": False, "timeout": 15},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:  # type: ignore[no-untyped-def]
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

        return engine

    pool_size = settings.DB_POOL_SIZE if settings else 10
    max_overflow = settings.DB_MAX_OVERFLOW if settings else 20
    pool_timeout = settings.DB_POOL_TIMEOUT_SECONDS if settings else 30
    return create_engine(
        normalized_url,
        future=True,
        pool_pre_ping=True,
        pool_recycle=280,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
    )


def create_session_factory(engine: Engine) -> sessionmaker:
    """Return a configured SQLAlchemy sessionmaker."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _alembic_config(database_url: str) -> AlembicConfig:
    ini_path = BACKEND_ROOT / "alembic.ini"
    cfg = AlembicConfig(str(ini_path))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _normalize_db_url(database_url).replace("%", "%%"))
    cfg.attributes["skip_settings_url"] = True
    return cfg


def run_alembic_upgrade(database_url: str, revision: str = "head") -> None:
    """Programmatically execute Alembic migrations to target revision."""
    cfg = _alembic_config(database_url)
    command.upgrade(cfg, revision)


def get_expected_alembic_heads(database_url: str) -> set[str]:
    cfg = _alembic_config(database_url)
    script = ScriptDirectory.from_config(cfg)
    return set(script.get_heads())


def verify_database_ready(engine: Engine, database_url: str) -> tuple[bool, str]:
    """Verify database connectivity and that Alembic schema revision matches head."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            inspector = inspect(conn)
            tables = set(inspector.get_table_names())
            if "alembic_version" not in tables or "users" not in tables:
                return (
                    False,
                    "Database schema is not initialized. Run 'python -m alembic upgrade head'.",
                )
            rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            current_revs = {row[0] for row in rows}
    except Exception as exc:
        return False, f"Database check failed: {exc}"

    expected_heads = get_expected_alembic_heads(database_url)
    if current_revs != expected_heads:
        return (
            False,
            f"Database schema revision {sorted(current_revs)} does not match Alembic head {sorted(expected_heads)}. "
            "Run 'python -m alembic upgrade head'.",
        )
    return True, "ok"
