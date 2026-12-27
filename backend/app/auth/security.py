"""Supabase Auth ES256 JWT verification via public JWKS endpoint.

Verified against this project's active Supabase Auth signing configuration:
- Asymmetric EC key (curve P-256), algorithm ES256, served from
  `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`.

Security guarantees:
- Validates signature, expiry (`exp`), issuer (`iss`), audience (`aud`), and
  canonical UUID subject (`sub`).
- Never trusts any user_id / owner_id passed in request bodies or query params.
- Fails closed with HTTP 401 whenever `AUTH_ENABLED=true` and credentials are
  missing, malformed, expired, or invalid.
- Never logs or prints raw JWTs, signing keys, or credentials.
- Keeps local development compatible when `AUTH_ENABLED=false` (returns `None`).
"""

import threading
import uuid
from dataclasses import dataclass
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientError

from app.config import settings

ALLOWED_JWT_ALGORITHMS = ["ES256"]
EXPECTED_JWT_AUDIENCE = "authenticated"

_bearer_scheme = HTTPBearer(auto_error=False)
_jwks_lock = threading.Lock()
_jwks_client: Optional[PyJWKClient] = None
_jwks_client_url: Optional[str] = None


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified user identity extracted exclusively from a validated Supabase JWT."""

    user_id: str
    email: Optional[str] = None
    role: str = "authenticated"


def _get_jwks_client(jwks_url: Optional[str] = None) -> PyJWKClient:
    """Return a cached, thread-safe PyJWKClient pointing at Supabase's JWKS endpoint."""
    global _jwks_client, _jwks_client_url
    target_url = (jwks_url or settings.resolved_jwks_url).strip()
    if not target_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication JWKS endpoint is not configured.",
        )

    with _jwks_lock:
        if _jwks_client is None or _jwks_client_url != target_url:
            _jwks_client = PyJWKClient(
                target_url,
                cache_keys=True,
                lifespan=300,
                timeout=10,
            )
            _jwks_client_url = target_url
        return _jwks_client


def reset_jwks_client() -> None:
    """Clear the cached JWKS client (primarily for isolated unit tests)."""
    global _jwks_client, _jwks_client_url
    with _jwks_lock:
        _jwks_client = None
        _jwks_client_url = None


def verify_supabase_jwt(
    token: str,
    *,
    jwks_client: Optional[PyJWKClient] = None,
    issuer: Optional[str] = None,
    audience: str = EXPECTED_JWT_AUDIENCE,
) -> AuthenticatedUser:
    """Verify a Supabase ES256 access token strictly and return AuthenticatedUser."""
    cleaned = (token or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expected_issuer = (issuer if issuer is not None else settings.resolved_jwt_issuer).strip()
    if not expected_issuer:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication issuer is not configured.",
        )

    client = jwks_client if jwks_client is not None else _get_jwks_client()

    try:
        signing_key = client.get_signing_key_from_jwt(cleaned)
        payload = jwt.decode(
            cleaned,
            signing_key.key,
            algorithms=ALLOWED_JWT_ALGORITHMS,
            issuer=expected_issuer,
            audience=audience,
            options={
                "require": ["exp", "sub", "iss", "aud"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except PyJWKClientError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unable to verify authentication token signing key.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token validation failed.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    raw_sub = payload.get("sub")
    try:
        verified_user_id = str(uuid.UUID(str(raw_sub).strip()))
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token subject is not a valid user UUID.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    raw_email = payload.get("email")
    email = str(raw_email).strip() if isinstance(raw_email, str) and raw_email.strip() else None
    raw_role = payload.get("role")
    role = str(raw_role).strip() if isinstance(raw_role, str) and raw_role.strip() else "authenticated"

    return AuthenticatedUser(user_id=verified_user_id, email=email, role=role)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> Optional[AuthenticatedUser]:
    """FastAPI dependency enforcing auth when AUTH_ENABLED=true.

    - Returns `None` when `AUTH_ENABLED=false` (local dev & pre-Phase-7C transition).
    - When `AUTH_ENABLED=true`, fails closed with HTTP 401 if Bearer token is
      missing, malformed, expired, or fails ES256/issuer/audience/UUID checks.
    """
    if not settings.auth_enabled:
        return None

    if (
        credentials is None
        or (credentials.scheme or "").lower() != "bearer"
        or not (credentials.credentials or "").strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return verify_supabase_jwt(credentials.credentials)
