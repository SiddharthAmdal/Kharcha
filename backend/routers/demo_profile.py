import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.database import DEMO_USER_ID, get_db
from backend.dependencies import APIError, get_session_id
from backend.models import FixedCommitment, User, UserProfile
from backend.schemas.common import Category
from backend.schemas.profile import (
    DemoResetResponse,
    FixedCommitmentResponse,
    LanguageListResponse,
    LanguageOption,
    LanguageUpdateRequest,
    LanguageUpdateResponse,
    ProfileResponse,
    ProfileUpdateRequest,
)
from backend.seed import DEMO_PERSONA_DISPLAY, reset_and_seed_session
from backend.services.finance_engine import compute_financial_snapshot
from backend.services.sarvam_service import SUPPORTED_LANGUAGES

router = APIRouter(tags=["Demo & Profile"])


def _serialize_profile(db: Session, profile: UserProfile) -> ProfileResponse:
    commitments = (
        db.query(FixedCommitment)
        .filter(FixedCommitment.session_id == profile.session_id)
        .order_by(FixedCommitment.due_date.asc())
        .all()
    )
    return ProfileResponse(
        session_id=profile.session_id,
        name=profile.name,
        persona_tag=profile.persona_tag,
        monthly_allowance=round(float(profile.monthly_allowance), 2),
        emergency_reserve=round(float(profile.emergency_reserve), 2),
        cycle_start_day=profile.cycle_start_day,
        opening_bank_balance=round(float(profile.opening_bank_balance), 2),
        opening_cash_balance=round(float(profile.opening_cash_balance), 2),
        preferred_language=profile.preferred_language,
        cloned_voice_id=profile.cloned_voice_id,
        cloned_voice_name=profile.cloned_voice_name,
        commitments=[
            FixedCommitmentResponse(
                id=c.id,
                title=c.title,
                amount=round(float(c.amount), 2),
                due_date=c.due_date,
                category=Category(c.category),
                is_paid=c.is_paid,
            )
            for c in commitments
        ],
    )


@router.post("/demo/reset", response_model=DemoResetResponse)
def reset_demo(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> DemoResetResponse:
    # Never wipe a registered user's account; demo reset only resets demo ledgers
    is_registered = db.query(User.id).filter(User.id == session_id).first() is not None
    target_session = DEMO_USER_ID if is_registered else session_id
    reset_and_seed_session(db, target_session)
    snapshot = compute_financial_snapshot(db, target_session)
    return DemoResetResponse(
        reset=True,
        session_id=target_session,
        persona_name=DEMO_PERSONA_DISPLAY,
        message="Demo persona reset to baseline state.",
        snapshot=snapshot,
    )


@router.get("/profile", response_model=ProfileResponse)
def get_profile(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    if profile is None:
        raise APIError(404, "NOT_FOUND", "User profile not found.")
    return _serialize_profile(db, profile)


@router.patch("/profile", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    if profile is None:
        raise APIError(404, "NOT_FOUND", "User profile not found.")

    if payload.name is not None:
        profile.name = payload.name
    if payload.monthly_allowance is not None:
        profile.monthly_allowance = float(payload.monthly_allowance)
    if payload.emergency_reserve is not None:
        profile.emergency_reserve = float(payload.emergency_reserve)

    if payload.commitments is not None:
        existing_map = {
            c.id: c
            for c in db.query(FixedCommitment)
            .filter(FixedCommitment.session_id == session_id)
            .all()
        }
        incoming_ids = set()
        for item in payload.commitments:
            cid = item.id or f"cmt_{uuid.uuid4().hex[:8]}"
            incoming_ids.add(cid)
            if cid in existing_map:
                c = existing_map[cid]
                c.title = item.title
                c.amount = float(item.amount)
                c.due_date = item.due_date
                c.category = item.category.value
                c.is_paid = item.is_paid
            else:
                db.add(
                    FixedCommitment(
                        id=cid,
                        session_id=session_id,
                        title=item.title,
                        amount=float(item.amount),
                        due_date=item.due_date,
                        category=item.category.value,
                        is_paid=item.is_paid,
                    )
                )
        for old_id, old_commitment in existing_map.items():
            if old_id not in incoming_ids:
                db.delete(old_commitment)

    db.commit()
    db.refresh(profile)
    return _serialize_profile(db, profile)


@router.get("/languages", response_model=LanguageListResponse)
def list_supported_languages() -> LanguageListResponse:
    return LanguageListResponse(
        default_language="en-IN",
        languages=[LanguageOption(**lang) for lang in SUPPORTED_LANGUAGES.values()],
    )


@router.patch("/profile/language", response_model=LanguageUpdateResponse)
def update_preferred_language(
    payload: LanguageUpdateRequest,
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> LanguageUpdateResponse:
    lang_code = payload.preferred_language.strip()
    if lang_code not in SUPPORTED_LANGUAGES:
        allowed = ", ".join(SUPPORTED_LANGUAGES.keys())
        raise APIError(
            422,
            "VALIDATION_ERROR",
            f"Unsupported language_code '{lang_code}'. Supported: [{allowed}].",
        )
    profile = db.query(UserProfile).filter(UserProfile.session_id == session_id).first()
    if profile is None:
        raise APIError(404, "NOT_FOUND", "User profile not found.")
    profile.preferred_language = lang_code
    db.commit()
    return LanguageUpdateResponse(
        session_id=session_id,
        preferred_language=lang_code,
        language_name=SUPPORTED_LANGUAGES[lang_code]["name"],
    )
