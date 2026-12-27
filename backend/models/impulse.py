from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PurchaseAssessment(Base):
    __tablename__ = "purchase_assessments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("user_profiles.session_id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(128), index=True, default="kharcha_demo_user", nullable=False)
    input_source: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    account: Mapped[str] = mapped_column(String(16), default="bank", nullable=False)
    urgency: Mapped[str] = mapped_column(String(16), default="low", nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str] = mapped_column(String(16), nullable=False)
    prob_buy: Mapped[float] = mapped_column(Float, nullable=False)
    prob_wait: Mapped[float] = mapped_column(Float, nullable=False)
    prob_avoid: Mapped[float] = mapped_column(Float, nullable=False)
    affordability_math_json: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_json: Mapped[str] = mapped_column(Text, nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ImpulseShieldItem(Base):
    __tablename__ = "impulse_shield_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("user_profiles.session_id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(128), index=True, default="kharcha_demo_user", nullable=False)
    assessment_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="cooling_off", nullable=False)
    initial_recommendation: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    cooling_off_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    boosted_goal_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class PurchaseOverride(Base):
    __tablename__ = "purchase_overrides"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("user_profiles.session_id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(128), index=True, default="kharcha_demo_user", nullable=False)
    assessment_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("purchase_assessments.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_transcript: Mapped[str] = mapped_column(Text, nullable=False)
    justification_score: Mapped[float] = mapped_column(Float, nullable=False)
    detected_triggers_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_recommendation: Mapped[str] = mapped_column(String(16), nullable=False)
    updated_probabilities_json: Mapped[str] = mapped_column(Text, nullable=False)
    gate_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    coach_response: Mapped[str] = mapped_column(Text, nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
