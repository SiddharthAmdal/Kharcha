import os
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import get_settings


class Base(DeclarativeBase):
    pass


def _ensure_sqlite_parent_dir(db_url: str) -> None:
    if not db_url.startswith("sqlite:///"):
        return
    file_part = db_url[len("sqlite:///"):]
    if not file_part or file_part == ":memory:":
        return
    parent = Path(file_part).parent
    if str(parent) and str(parent) != ".":
        os.makedirs(parent, exist_ok=True)


settings = get_settings()
resolved_db_url = settings.resolved_database_url
_ensure_sqlite_parent_dir(resolved_db_url)
connect_args = {"check_same_thread": False} if resolved_db_url.startswith("sqlite") else {}

engine = create_engine(
    resolved_db_url,
    connect_args=connect_args,
    future=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    # Ensure all ORM models are registered on Base.metadata before create_all
    import backend.models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # Lightweight idempotent column migration for existing SQLite kharcha.db
    if resolved_db_url.startswith("sqlite"):
        with engine.begin() as conn:
            cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(user_profiles)")).fetchall()
            }
            if "preferred_language" not in cols:
                conn.execute(
                    text("ALTER TABLE user_profiles ADD COLUMN preferred_language VARCHAR(16) NOT NULL DEFAULT 'en-IN'")
                )
            if "cloned_voice_id" not in cols:
                conn.execute(
                    text("ALTER TABLE user_profiles ADD COLUMN cloned_voice_id VARCHAR(128)")
                )
            if "cloned_voice_name" not in cols:
                conn.execute(
                    text("ALTER TABLE user_profiles ADD COLUMN cloned_voice_name VARCHAR(120)")
                )
            shield_cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(impulse_shield_items)")).fetchall()
            }
            if "boosted_goal_id" not in shield_cols:
                conn.execute(
                    text("ALTER TABLE impulse_shield_items ADD COLUMN boosted_goal_id VARCHAR(64)")
                )
            txn_cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(transactions)")).fetchall()
            }
            if "date_confirmed" not in txn_cols:
                conn.execute(
                    text("ALTER TABLE transactions ADD COLUMN date_confirmed BOOLEAN NOT NULL DEFAULT 1")
                )
