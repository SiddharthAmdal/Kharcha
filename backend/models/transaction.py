from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("user_profiles.session_id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(128), index=True, default="kharcha_demo_user", nullable=False)
    date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    account: Mapped[str] = mapped_column(String(16), nullable=False)  # bank | cash
    type: Mapped[str] = mapped_column(String(32), nullable=False)  # TransactionType
    category: Mapped[str] = mapped_column(String(64), nullable=False)  # Category
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    merchant: Mapped[str] = mapped_column(String(160), nullable=False)
    raw_description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    duplicate_of_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    refund_of_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    commitment_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    date_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_regretted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    regret_note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
