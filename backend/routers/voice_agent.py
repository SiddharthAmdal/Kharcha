import logging
import os
from pathlib import Path
from typing import Optional

import httpx
from dotenv import dotenv_values
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from backend.config import Settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Voice Agents"])

UPSTREAM_BASE = "https://apps.sarvam.ai/api/app-runtime"
PASSTHROUGH_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
ENV_FILE_PATH = Path(__file__).resolve().parents[2] / ".env"


def _clean_key(raw: Optional[str]) -> str:
    if not raw:
        return ""
    return raw.strip().strip("\"'").strip()


def _resolve_voice_agents_api_key() -> str:
    # Read freshly from .env / environment so edits take effect immediately without stale lru_cache
    env_vals = dotenv_values(ENV_FILE_PATH) if ENV_FILE_PATH.exists() else {}
    voice_key = _clean_key(
        env_vals.get("SARVAM_VOICE_AGENTS_API_KEY")
        or os.getenv("SARVAM_VOICE_AGENTS_API_KEY")
    )
    if voice_key:
        return voice_key

    fresh_settings = Settings()
    settings_voice_key = _clean_key(fresh_settings.sarvam_voice_agents_api_key)
    if settings_voice_key:
        return settings_voice_key

    fallback_key = _clean_key(
        env_vals.get("SARVAM_API_KEY")
        or os.getenv("SARVAM_API_KEY")
        or fresh_settings.sarvam_api_key
    )
    if fallback_key:
        logger.warning(
            "SARVAM_VOICE_AGENTS_API_KEY is not set; falling back to SARVAM_API_KEY for Voice Agents."
        )
    return fallback_key


async def _forward_to_sarvam(request: Request, path: str = "") -> Response:
    api_key = _resolve_voice_agents_api_key()
    if not api_key:
        return JSONResponse(
            status_code=503,
            content={
                "error": "SARVAM_NOT_CONFIGURED",
                "message": "Sarvam API key is not configured for Voice Agents.",
            },
        )

    cleaned_path = path.lstrip("/")
    upstream_url = f"{UPSTREAM_BASE}/{cleaned_path}" if cleaned_path else f"{UPSTREAM_BASE}/"

    # Clean upstream headers: ONLY X-API-Key, plus Content-Type and Accept if present
    headers: dict[str, str] = {"X-API-Key": api_key}
    content_type: Optional[str] = request.headers.get("content-type")
    if content_type:
        headers["Content-Type"] = content_type
    accept: Optional[str] = request.headers.get("accept")
    if accept:
        headers["Accept"] = accept

    body = await request.body()
    query_params = list(request.query_params.multi_items())

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            upstream_resp = await client.request(
                method=request.method,
                url=upstream_url,
                params=query_params or None,
                content=body if body else None,
                headers=headers,
            )
    except httpx.RequestError:
        logger.warning(
            "Voice Agents proxy unreachable: method=%s path=%s query=%s",
            request.method,
            cleaned_path,
            query_params,
        )
        return JSONResponse(
            status_code=502,
            content={
                "error": "UPSTREAM_UNREACHABLE",
                "message": "Unable to reach Sarvam Voice Agents upstream service.",
            },
        )

    logger.info(
        "Voice Agents proxy: method=%s path=%s query=%s status=%s",
        request.method,
        cleaned_path,
        query_params,
        upstream_resp.status_code,
    )

    return Response(
        content=upstream_resp.content,
        status_code=upstream_resp.status_code,
        media_type=upstream_resp.headers.get("content-type"),
    )


@router.api_route("/api/sarvam/", methods=PASSTHROUGH_METHODS, include_in_schema=False)
async def sarvam_voice_agent_root_proxy(request: Request) -> Response:
    return await _forward_to_sarvam(request, "")


@router.api_route("/api/sarvam/{path:path}", methods=PASSTHROUGH_METHODS)
async def sarvam_voice_agent_proxy(path: str, request: Request) -> Response:
    return await _forward_to_sarvam(request, path)
