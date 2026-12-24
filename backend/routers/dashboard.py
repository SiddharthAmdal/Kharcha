from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_session_id
from backend.schemas.dashboard import DashboardResponse
from backend.services.finance_engine import build_dashboard_response

router = APIRouter(tags=["Dashboard"])


@router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    return build_dashboard_response(db, session_id)
