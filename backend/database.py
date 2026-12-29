import os
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import get_settings

DEMO_USER_ID = "kharcha_demo_user"

USER_SCOPED_TABLES = (
    "user_profiles",
    "fixed_commitments",
    "transactions",
    "savings_goals",
    "purchase_assessments",
    "impulse_shield_items",
    "purchase_overrides",
    "split_entries",
)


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


@event.listens_for(Session, "before_flush")
def _sync_session_and_user_ids(session: Session, _flush_context, _instances) -> None:
    """Keep `user_id` and `session_id` strictly aligned on all user-scoped ORM rows."""
    for obj in session.new:
        has_sid = hasattr(obj, "session_id")
        has_uid = hasattr(obj, "user_id")
        if has_sid and has_uid:
            sid = getattr(obj, "session_id", None)
            uid = getattr(obj, "user_id", None)
            if sid and (not uid or (uid == DEMO_USER_ID and sid != DEMO_USER_ID)):
                setattr(obj, "user_id", sid)
            elif uid and not sid:
                setattr(obj, "session_id", uid)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def run_idempotent_sqlite_migrations(target_engine: Engine) -> None:
    """
    Safely upgrade existing SQLite databases (such as Railway's persistent /data/kharcha.db)
    by checking PRAGMA table_info(...) and running ALTER TABLE ADD COLUMN only when missing.
    """
    if not str(target_engine.url).startswith("sqlite"):
        return

    with target_engine.begin() as conn:
        existing_tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }

        # 1. Multi-tenant user_id migration across every user-scoped table
        for table_name in USER_SCOPED_TABLES:
            if table_name not in existing_tables:
                continue
            cols = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            if "user_id" not in cols:
                conn.execute(
                    text(
                        f"ALTER TABLE {table_name} ADD COLUMN user_id TEXT DEFAULT '{DEMO_USER_ID}'"
                    )
                )
                if "session_id" in cols:
                    conn.execute(
                        text(
                            f"UPDATE {table_name} "
                            f"SET user_id = COALESCE(NULLIF(session_id, ''), '{DEMO_USER_ID}') "
                            f"WHERE user_id IS NULL OR user_id = '' OR user_id = '{DEMO_USER_ID}'"
                        )
                    )
                conn.execute(
                    text(
                        f"CREATE INDEX IF NOT EXISTS ix_{table_name}_user_id "
                        f"ON {table_name} (user_id)"
                    )
                )

        # 2. Earlier lightweight column migrations
        if "user_profiles" in existing_tables:
            cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(user_profiles)")).fetchall()
            }
            if "preferred_language" not in cols:
                conn.execute(
                    text(
                        "ALTER TABLE user_profiles ADD COLUMN preferred_language VARCHAR(16) NOT NULL DEFAULT 'en-IN'"
                    )
                )
            if "cloned_voice_id" not in cols:
                conn.execute(
                    text("ALTER TABLE user_profiles ADD COLUMN cloned_voice_id VARCHAR(128)")
                )
            if "cloned_voice_name" not in cols:
                conn.execute(
                    text("ALTER TABLE user_profiles ADD COLUMN cloned_voice_name VARCHAR(120)")
                )

        if "impulse_shield_items" in existing_tables:
            shield_cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(impulse_shield_items)")).fetchall()
            }
            if "boosted_goal_id" not in shield_cols:
                conn.execute(
                    text("ALTER TABLE impulse_shield_items ADD COLUMN boosted_goal_id VARCHAR(64)")
                )

        if "transactions" in existing_tables:
            txn_cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(transactions)")).fetchall()
            }
            if "date_confirmed" not in txn_cols:
                conn.execute(
                    text(
                        "ALTER TABLE transactions ADD COLUMN date_confirmed BOOLEAN NOT NULL DEFAULT 1"
                    )
                )
            if "is_regretted" not in txn_cols:
                conn.execute(
                    text(
                        "ALTER TABLE transactions ADD COLUMN is_regretted BOOLEAN DEFAULT 0"
                    )
                )
            if "regret_note" not in txn_cols:
                conn.execute(
                    text(
                        "ALTER TABLE transactions ADD COLUMN regret_note TEXT"
                    )
                )
            if "source" not in txn_cols:
                conn.execute(
                    text(
                        "ALTER TABLE transactions ADD COLUMN source TEXT DEFAULT 'manual'"
                    )
                )


def init_db() -> None:
    # Ensure all ORM models are registered on Base.metadata before create_all
    import backend.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    run_idempotent_sqlite_migrations(engine)
