from datetime import date, datetime, timezone

from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    session_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(128), index=True, default="kharcha_demo_user", nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    persona_tag: Mapped[str] = mapped_column(String(64), default="college_student", nullable=False)
    monthly_allowance: Mapped[float] = mapped_column(Float, default=10000.0, nullable=False)
    emergency_reserve: Mapped[float] = mapped_column(Float, default=1000.0, nullable=False)
    cycle_start_day: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    opening_bank_balance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    opening_cash_balance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(16), default="en-IN", nullable=False)
    cloned_voice_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    cloned_voice_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    commitments: Mapped[list["FixedCommitment"]] = relationship(
        "FixedCommitment",
        back_populates="profile",
        cascade="all, delete-orphan",
    )


class FixedCommitment(Base):
    __tablename__ = "fixed_commitments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("user_profiles.session_id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(128), index=True, default="kharcha_demo_user", nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="rent_utilities", nullable=False)
    is_paid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    profile: Mapped[UserProfile] = relationship("UserProfile", back_populates="commitments")
