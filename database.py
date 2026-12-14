"""Database configuration supporting Supabase Supavisor (port 6543) and local SQLite."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy import inspect, text

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _normalize_database_url(raw_url: str | None) -> str:
    if not raw_url:
        return f"sqlite:///{(BASE_DIR / 'orders.db').as_posix()}"

    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)

    # Supabase requires SSL in production / serverless environments
    if ("supabase.com" in url or "supabase.co" in url) and "sslmode=" not in url:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}sslmode=require"

    return url


DATABASE_URL = _normalize_database_url(os.getenv("DATABASE_URL"))
IS_SQLITE = DATABASE_URL.startswith("sqlite")
IS_SERVERLESS_OR_SUPAVISOR = (
    bool(os.getenv("VERCEL"))
    or ":6543" in DATABASE_URL
    or "pooler.supabase.com" in DATABASE_URL
)

engine_kwargs: dict = {"pool_pre_ping": True}
if IS_SQLITE:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
elif IS_SERVERLESS_OR_SUPAVISOR:
    # NullPool prevents stale connections in Vercel serverless and works cleanly with Supavisor port 6543
    engine_kwargs["poolclass"] = NullPool

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_order_schema() -> None:
    """Add fields used by the order management UI to existing databases."""
    with engine.begin() as connection:
        inspector = inspect(connection)
        if "orders" not in inspector.get_table_names():
            return

        existing = {column["name"] for column in inspector.get_columns("orders")}
        is_sqlite = DATABASE_URL.startswith("sqlite")
        columns = {
            "customer_email": "VARCHAR(255)" if is_sqlite else "VARCHAR(255)",
            "customer_phone": "VARCHAR(30)" if is_sqlite else "VARCHAR(30)",
            "quantity": "INTEGER NOT NULL DEFAULT 1" if is_sqlite else "INTEGER NOT NULL DEFAULT 1",
            "total_amount": "NUMERIC(12, 2) NOT NULL DEFAULT 0" if is_sqlite else "NUMERIC(12, 2) NOT NULL DEFAULT 0",
            "payment_status": "VARCHAR(30) NOT NULL DEFAULT 'Pending'" if is_sqlite else "VARCHAR(30) NOT NULL DEFAULT 'Pending'",
        }
        for name, definition in columns.items():
            if name not in existing:
                connection.execute(text(f'ALTER TABLE orders ADD COLUMN "{name}" {definition}'))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
