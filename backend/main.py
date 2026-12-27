from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import get_settings
from backend.database import DEMO_USER_ID, SessionLocal, init_db
from backend.dependencies import APIError
from backend.models import Transaction
from backend.routers import (
    assistant,
    auth,
    cash,
    cowork,
    dashboard,
    demo_profile,
    goals_simulate,
    ingest,
    insights_briefing,
    purchase,
    shield,
    splits,
    transactions,
    voice_agent,
    voice_clone,
    voice_tools,
)
from backend.schemas.common import HealthResponse
from backend.seed import ensure_session_seeded, reset_and_seed_session

settings = get_settings()
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        # Only auto-seed kharcha_demo_user when it has 0 transactions; never touch registered users
        demo_txn_count = (
            db.query(Transaction)
            .filter(Transaction.session_id == DEMO_USER_ID)
            .count()
        )
        if demo_txn_count == 0:
            reset_and_seed_session(db, DEMO_USER_ID)
        else:
            ensure_session_seeded(db, DEMO_USER_ID)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Kharcha API",
    description="AI-powered Personal Financial Reality-Check Companion & Spending Coach",
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(APIError)
async def api_error_handler(_request: Request, exc: APIError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.error, "message": exc.message},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    if errors:
        first = errors[0]
        loc = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        msg = f"Invalid field '{loc}': {first.get('msg', 'validation failed')}" if loc else first.get("msg", "Validation error")
    else:
        msg = "Request validation failed."
    return JSONResponse(
        status_code=422,
        content={"error": "VALIDATION_ERROR", "message": msg},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"error": "INTERNAL_ERROR", "message": "An unexpected server error occurred."},
    )


@app.get("/health", tags=["Health"])
def root_health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get(f"{settings.api_prefix}/health", response_model=HealthResponse, tags=["Health"])
def health_check() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        sarvam_configured=settings.sarvam_configured,
    )


app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(demo_profile.router, prefix=settings.api_prefix)
app.include_router(dashboard.router, prefix=settings.api_prefix)
app.include_router(transactions.router, prefix=settings.api_prefix)
app.include_router(ingest.router, prefix=settings.api_prefix)
app.include_router(cash.router, prefix=settings.api_prefix)
app.include_router(purchase.router, prefix=settings.api_prefix)
app.include_router(shield.router, prefix=settings.api_prefix)
app.include_router(shield.impulse_router, prefix=settings.api_prefix)
app.include_router(goals_simulate.router, prefix=settings.api_prefix)
app.include_router(assistant.router, prefix=settings.api_prefix)
app.include_router(voice_clone.router, prefix=settings.api_prefix)
app.include_router(splits.router, prefix=settings.api_prefix)
app.include_router(insights_briefing.router, prefix=settings.api_prefix)
app.include_router(cowork.router, prefix=settings.api_prefix)
app.include_router(voice_tools.router, prefix=settings.api_prefix)
app.include_router(voice_agent.router)


if FRONTEND_DIST_DIR.is_dir():
    _assets_dir = FRONTEND_DIST_DIR / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="frontend-assets")

    _dist_root = FRONTEND_DIST_DIR.resolve()
    _index_html = _dist_root / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        cleaned = full_path.lstrip("/")
        if (
            cleaned.startswith("api/")
            or cleaned in {"api", "health", "docs", "redoc", "openapi.json"}
        ):
            raise HTTPException(status_code=404, detail="Not found")

        if cleaned:
            candidate = (_dist_root / cleaned).resolve()
            if candidate.is_relative_to(_dist_root) and candidate.is_file():
                return FileResponse(str(candidate))

        if _index_html.is_file():
            return FileResponse(str(_index_html))
        raise HTTPException(status_code=404, detail="Frontend build not found")
