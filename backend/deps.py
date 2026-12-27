from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import jwt
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import DEMO_USER_ID, get_db
from backend.models.user import User

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_DAYS = 7
PBKDF2_ITERATIONS = 120_000


class APIError(Exception):
    def __init__(self, status_code: int, error: str, message: str):
        self.status_code = status_code
        self.error = error
        self.message = message
        super().__init__(message)


def _get_jwt_secret() -> str:
    env_val = (os.getenv("JWT_SECRET_KEY") or "").strip()
    if env_val:
        return env_val
    return get_settings().jwt_secret_key


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def create_access_token(user_id: str, email: str, expires_days: int = JWT_EXPIRE_DAYS) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=expires_days)).timestamp()),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, _get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise APIError(401, "TOKEN_EXPIRED", "Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise APIError(401, "INVALID_TOKEN", "Invalid authentication token.") from exc

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise APIError(401, "INVALID_TOKEN", "Authentication token is missing subject.")
    return payload


def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization or not authorization.strip():
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise APIError(401, "INVALID_TOKEN", "Authorization header must use Bearer token format.")
    return parts[1].strip()


def get_current_user_id(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> str:
    """
    Zero-friction auth dependency:
      - If `Authorization: Bearer <jwt>` is present: validate JWT & confirm user exists -> return user.id (401 on error).
      - If no `Authorization` header is present: return 'kharcha_demo_user' so visitors land on Aarav's demo ledger.
    """
    token = extract_bearer_token(authorization)
    if token is None:
        return DEMO_USER_ID

    payload = decode_access_token(token)
    user_id = str(payload["sub"]).strip()
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise APIError(401, "UNAUTHORIZED", "User account no longer exists.")
    return user.id


def require_authenticated_user(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> User:
    token = extract_bearer_token(authorization)
    if token is None:
        raise APIError(401, "UNAUTHORIZED", "Authentication required.")
    payload = decode_access_token(token)
    user_id = str(payload["sub"]).strip()
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise APIError(401, "UNAUTHORIZED", "User account not found.")
    return user
