import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status

from app.config import settings
from app.repository import DataRepository, UserRecord, get_repository

PBKDF2_ITERATIONS = 600_000
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False

    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


def create_access_token(user_id: int, email: str, role: str) -> str:
    """Create a signed JWT token for an authenticated volunteer."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def _extract_token(request: Request) -> tuple[str | None, bool]:
    """Return (token, used_cookie_auth)."""
    auth_header = request.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip(), False

    cookie_token = request.cookies.get(settings.cookie_name)
    if cookie_token:
        return cookie_token, True
    return None, False


def get_current_user(
    request: Request,
    repo: DataRepository = Depends(get_repository),
) -> UserRecord:
    """Resolve and validate the currently authenticated volunteer via cookie or Bearer."""
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sessão inválida ou expirada. Faça login novamente.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    token, _ = _extract_token(request)
    if not token:
        raise credentials_error

    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise credentials_error

    user = repo.get_user_by_id(user_id)
    if user is None or not user.active:
        raise credentials_error
    return user


def verify_csrf_for_cookie_auth(request: Request) -> None:
    """Require X-Requested-With header on mutating requests authenticated via cookie."""
    _, used_cookie = _extract_token(request)
    if used_cookie and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if request.headers.get("x-requested-with") != "XMLHttpRequest":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Falha na verificação CSRF da requisição.",
            )


def require_admin(current_user: UserRecord = Depends(get_current_user)) -> UserRecord:
    """Restrict sensitive endpoints (export, delete, volunteer creation) to admins."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas coordenadores têm permissão para esta ação.",
        )
    return current_user
