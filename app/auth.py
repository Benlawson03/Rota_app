"""
Authentication: stdlib HMAC-SHA256 JWT + passlib pbkdf2_sha256 password hashing.

We avoid python-jose and bcrypt because the cryptography/cffi C-extension stack
may not be available in all environments. This implementation uses only Python
stdlib (hmac, hashlib, base64, json) for JWT and passlib's pure-Python
pbkdf2_sha256 for password hashing.
"""

import base64
import hashlib
import hmac
import json
import time
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.user import User
from app.schemas.user import TokenData

settings = get_settings()
pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")


# ── Password utilities ────────────────────────────────────────────────────────

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


# ── JWT utilities (HMAC-SHA256, no external deps) ─────────────────────────────

def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64_decode(s: str) -> bytes:
    # Re-add padding
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s)


def create_access_token(data: dict, expires_delta_seconds: Optional[int] = None) -> str:
    expire = int(time.time()) + (
        expires_delta_seconds if expires_delta_seconds is not None
        else settings.access_token_expire_minutes * 60
    )
    payload = {**data, "exp": expire, "iat": int(time.time())}

    header_b64 = _b64_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload_b64 = _b64_encode(json.dumps(payload, separators=(",", ":")).encode())

    sig_input = f"{header_b64}.{payload_b64}".encode()
    sig = hmac.new(settings.secret_key.encode(), sig_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64_encode(sig)}"


def decode_access_token(token: str) -> dict:
    """Decode and verify an access token. Raises ValueError on failure."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Invalid token format")
        header_b64, payload_b64, sig_b64 = parts

        # Verify signature
        sig_input = f"{header_b64}.{payload_b64}".encode()
        expected_sig = hmac.new(
            settings.secret_key.encode(), sig_input, hashlib.sha256
        ).digest()
        actual_sig = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid signature")

        payload = json.loads(_b64_decode(payload_b64))

        # Check expiry
        if "exp" in payload and payload["exp"] < int(time.time()):
            raise ValueError("Token has expired")

        return payload
    except (ValueError, KeyError, json.JSONDecodeError) as e:
        raise ValueError(f"Token decode failed: {e}") from e


# ── FastAPI dependencies ───────────────────────────────────────────────────────

def authenticate_user(db: Session, username: str, password: str) -> Optional[User]:
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.hashed_password):
        return None
    return user


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        username: Optional[str] = payload.get("sub")
        if not username:
            raise credentials_exc
    except ValueError:
        raise credentials_exc

    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active:
        raise credentials_exc
    return user


async def require_manager(current_user: User = Depends(get_current_user)) -> User:
    if not (current_user.is_manager or current_user.is_admin):
        raise HTTPException(status_code=403, detail="Manager or admin access required")
    return current_user


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user
