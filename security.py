"""API Key authentication and Admin session cookie helpers."""

import hashlib
import hmac
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_KEY_HEADER_NAME = "X-API-Key"
ADMIN_COOKIE_NAME = "ita203_admin_session"
api_key_header = APIKeyHeader(name=API_KEY_HEADER_NAME, auto_error=False)


def get_expected_api_key() -> str:
    return os.getenv("API_KEY", "ita203-order-secret-key")


def get_admin_credentials() -> tuple[str, str]:
    username = os.getenv("ADMIN_USERNAME", "admin")
    password = os.getenv("ADMIN_PASSWORD", "admin123")
    return username, password


def _get_session_secret() -> bytes:
    secret = os.getenv("SESSION_SECRET") or get_expected_api_key()
    return secret.encode("utf-8")


def verify_admin_credentials(username: str, password: str) -> bool:
    expected_user, expected_pass = get_admin_credentials()
    return secrets.compare_digest(username.strip(), expected_user) and secrets.compare_digest(
        password, expected_pass
    )


def create_admin_session_token(username: str) -> str:
    signature = hmac.new(_get_session_secret(), username.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{username}:{signature}"


def verify_admin_session_token(token: str | None) -> str | None:
    if not token or ":" not in token:
        return None
    username, provided_sig = token.split(":", 1)
    expected_user, _ = get_admin_credentials()
    if not secrets.compare_digest(username, expected_user):
        return None
    expected_sig = hmac.new(_get_session_secret(), username.encode("utf-8"), hashlib.sha256).hexdigest()
    if secrets.compare_digest(provided_sig, expected_sig):
        return username
    return None


def get_current_admin(request: Request) -> str | None:
    token = request.cookies.get(ADMIN_COOKIE_NAME)
    return verify_admin_session_token(token)


def get_api_key(api_key: str | None = Depends(api_key_header)) -> str:
    expected = get_expected_api_key()
    if not api_key or api_key != expected:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: invalid or missing X-API-Key",
        )
    return api_key
