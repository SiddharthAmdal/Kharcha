from typing import Optional

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.seed import ensure_session_seeded


class APIError(Exception):
    def __init__(self, status_code: int, error: str, message: str):
        self.status_code = status_code
        self.error = error
        self.message = message
        super().__init__(message)


def get_session_id(
    x_demo_session: Optional[str] = Header(default=None, alias="X-Demo-Session"),
    db: Session = Depends(get_db),
) -> str:
    session_id = (x_demo_session or "").strip() or "default_demo"
    ensure_session_seeded(db, session_id)
    return session_id
