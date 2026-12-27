from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.deps import (
    APIError,
    create_access_token,
    hash_password,
    require_authenticated_user,
    verify_password,
)
from backend.models import SavingsGoal, User, UserProfile
from backend.schemas.common import FinancialSnapshot
from backend.services.finance_engine import compute_financial_snapshot

router = APIRouter(prefix="/auth", tags=["Authentication & Onboarding"])


class OnboardingGoalInput(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    target_amount: float = Field(..., gt=0)
    current_amount: float = Field(default=0.0, ge=0)
    monthly_pledge: float = Field(default=0.0, ge=0)
    target_date: Optional[date] = None


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(..., min_length=1, max_length=120)
    monthly_budget: Optional[float] = Field(default=None, ge=0)
    bank_balance: Optional[float] = Field(default=None, ge=0)
    cash_balance: Optional[float] = Field(default=None, ge=0)
    emergency_reserve: Optional[float] = Field(default=None, ge=0)
    custom_categories: Optional[List[str]] = None
    goals: Optional[List[OnboardingGoalInput]] = None


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class OnboardingUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    monthly_budget: Optional[float] = Field(default=None, ge=0)
    bank_balance: Optional[float] = Field(default=None, ge=0)
    cash_balance: Optional[float] = Field(default=None, ge=0)
    emergency_reserve: Optional[float] = Field(default=None, ge=0)
    custom_categories: Optional[List[str]] = None
    goals: Optional[List[OnboardingGoalInput]] = None


class AuthProfileSummary(BaseModel):
    monthly_budget: float
    bank_balance: float
    cash_balance: float
    emergency_reserve: float
    preferred_language: str
    goals_count: int


class AuthUserResponse(BaseModel):
    id: str
    email: str
    name: str
    custom_categories: List[str]
    created_at: datetime
    profile: Optional[AuthProfileSummary] = None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: AuthUserResponse


class AuthMeResponse(BaseModel):
    user: AuthUserResponse
    snapshot: FinancialSnapshot


def _normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
        raise APIError(422, "VALIDATION_ERROR", "Please provide a valid email address.")
    return cleaned


def _build_user_response(db: Session, user: User) -> AuthUserResponse:
    profile = db.query(UserProfile).filter(UserProfile.session_id == user.id).first()
    goals_count = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.session_id == user.id, SavingsGoal.is_active.is_(True))
        .count()
    )
    summary: Optional[AuthProfileSummary] = None
    if profile is not None:
        snap = compute_financial_snapshot(db, user.id)
        summary = AuthProfileSummary(
            monthly_budget=round(float(profile.monthly_allowance), 2),
            bank_balance=snap.bank_balance,
            cash_balance=snap.cash_balance,
            emergency_reserve=round(float(profile.emergency_reserve), 2),
            preferred_language=profile.preferred_language,
            goals_count=goals_count,
        )
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        custom_categories=user.custom_categories_list,
        created_at=user.created_at,
        profile=summary,
    )


def _ensure_user_profile(db: Session, user: User) -> UserProfile:
    profile = db.query(UserProfile).filter(UserProfile.session_id == user.id).first()
    if profile is None:
        profile = UserProfile(
            session_id=user.id,
            user_id=user.id,
            name=user.name,
            persona_tag="registered_user",
            monthly_allowance=0.0,
            emergency_reserve=0.0,
            cycle_start_day=1,
            opening_bank_balance=0.0,
            opening_cash_balance=0.0,
            preferred_language="en-IN",
        )
        db.add(profile)
        db.flush()
    return profile


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    email = _normalize_email(payload.email)
    existing = db.query(User).filter(User.email == email).first()
    if existing is not None:
        raise APIError(409, "EMAIL_EXISTS", "An account with this email already exists.")

    user_id = f"usr_{uuid.uuid4().hex[:16]}"
    user = User(
        id=user_id,
        email=email,
        password_hash=hash_password(payload.password),
        name=payload.name.strip(),
    )
    if payload.custom_categories:
        user.set_custom_categories(payload.custom_categories)
    db.add(user)

    profile = UserProfile(
        session_id=user_id,
        user_id=user_id,
        name=user.name,
        persona_tag="registered_user",
        monthly_allowance=float(payload.monthly_budget or 0.0),
        emergency_reserve=float(payload.emergency_reserve or 0.0),
        cycle_start_day=1,
        opening_bank_balance=float(payload.bank_balance or 0.0),
        opening_cash_balance=float(payload.cash_balance or 0.0),
        preferred_language="en-IN",
    )
    db.add(profile)

    if payload.goals:
        for g in payload.goals:
            db.add(
                SavingsGoal(
                    id=f"goal_{uuid.uuid4().hex[:10]}",
                    session_id=user_id,
                    user_id=user_id,
                    title=g.title.strip(),
                    target_amount=float(g.target_amount),
                    current_amount=float(g.current_amount),
                    monthly_pledge=float(g.monthly_pledge),
                    contributed_this_cycle=0.0,
                    target_date=g.target_date,
                    is_active=True,
                )
            )

    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.email)
    return AuthTokenResponse(
        access_token=token,
        token_type="bearer",
        user=_build_user_response(db, user),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login_user(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    email = _normalize_email(payload.email)
    user = db.query(User).filter(User.email == email).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise APIError(401, "INVALID_CREDENTIALS", "Invalid email or password.")

    _ensure_user_profile(db, user)
    db.commit()

    token = create_access_token(user.id, user.email)
    return AuthTokenResponse(
        access_token=token,
        token_type="bearer",
        user=_build_user_response(db, user),
    )


@router.get("/me", response_model=AuthMeResponse)
def get_me(
    user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    _ensure_user_profile(db, user)
    db.commit()
    snapshot = compute_financial_snapshot(db, user.id)
    return AuthMeResponse(
        user=_build_user_response(db, user),
        snapshot=snapshot,
    )


@router.put("/onboarding", response_model=AuthMeResponse)
def update_onboarding(
    payload: OnboardingUpdateRequest,
    user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    profile = _ensure_user_profile(db, user)

    if payload.name is not None:
        cleaned_name = payload.name.strip()
        user.name = cleaned_name
        profile.name = cleaned_name
    if payload.monthly_budget is not None:
        profile.monthly_allowance = float(payload.monthly_budget)
    if payload.bank_balance is not None:
        profile.opening_bank_balance = float(payload.bank_balance)
    if payload.cash_balance is not None:
        profile.opening_cash_balance = float(payload.cash_balance)
    if payload.emergency_reserve is not None:
        profile.emergency_reserve = float(payload.emergency_reserve)
    if payload.custom_categories is not None:
        user.set_custom_categories(payload.custom_categories)

    if payload.goals is not None:
        db.query(SavingsGoal).filter(SavingsGoal.session_id == user.id).delete()
        for g in payload.goals:
            db.add(
                SavingsGoal(
                    id=f"goal_{uuid.uuid4().hex[:10]}",
                    session_id=user.id,
                    user_id=user.id,
                    title=g.title.strip(),
                    target_amount=float(g.target_amount),
                    current_amount=float(g.current_amount),
                    monthly_pledge=float(g.monthly_pledge),
                    contributed_this_cycle=0.0,
                    target_date=g.target_date,
                    is_active=True,
                )
            )

    db.commit()
    db.refresh(user)
    snapshot = compute_financial_snapshot(db, user.id)
    return AuthMeResponse(
        user=_build_user_response(db, user),
        snapshot=snapshot,
    )


@router.post("/logout")
def logout_user() -> dict[str, str]:
    """
    Stateless JWT logout helper: clears any active Call Kharcha caller handoff
    back to `kharcha_demo_user` so voice calls immediately revert to Demo Mode.
    """
    from backend.routers.voice_tools import clear_active_caller

    clear_active_caller()
    return {"status": "ok", "message": "Signed out cleanly."}
