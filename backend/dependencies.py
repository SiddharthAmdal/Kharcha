from typing import Optional

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from backend.database import DEMO_USER_ID, get_db
from backend.deps import APIError, get_current_user_id
from backend.models.profile import UserProfile
from backend.seed import ensure_session_seeded

__all__ = ["APIError", "get_session_id", "get_current_user_id", "DEMO_USER_ID"]


def get_session_id(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_demo_session: Optional[str] = Header(default=None, alias="X-Demo-Session"),
    db: Session = Depends(get_db),
) -> str:
    # 1. Authenticated JWT takes strict precedence -> scoped strictly to user.id
    if authorization and authorization.strip():
        user_id = get_current_user_id(authorization=authorization, db=db)
        ensure_session_seeded(db, user_id)
        return user_id

    # 2. Explicit demo session header (keeps existing multi-session tests isolated)
    demo_header = (x_demo_session or "").strip()
    if demo_header:
        ensure_session_seeded(db, demo_header)
        return demo_header

    # 3. Default demo fallback: prefer kharcha_demo_user; honor pre-seeded default_demo in existing tests
    if db.query(UserProfile.session_id).filter(UserProfile.session_id == DEMO_USER_ID).first() is not None:
        return DEMO_USER_ID
    if db.query(UserProfile.session_id).filter(UserProfile.session_id == "default_demo").first() is not None:
        return "default_demo"

    ensure_session_seeded(db, DEMO_USER_ID)
    return DEMO_USER_ID
