# ==============================================================================
# This file handles all security-related logic, such as creating and verifying JWTs.
# va_whack.api\app\core\security.py
# ==============================================================================

from datetime import datetime, timedelta, timezone
from jose import JWTError, jwt
import bcrypt
import hashlib
import hmac
from .config import settings

BCRYPT_MAX_PASSWORD_BYTES = 72


def _encode(password: str) -> bytes:
    encoded = password.encode("utf-8")
    if len(encoded) > BCRYPT_MAX_PASSWORD_BYTES:
        raise ValueError("Password must be at most 72 UTF-8 bytes")
    return encoded


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_encode(password), bcrypt.gensalt()).decode("utf-8")


# Same cost as real credentials, used for unknown users and unusable stored hashes.
DUMMY_PASSWORD_HASH = hash_password("unused-dummy-password")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    usable = bool(hashed_password)
    candidate_hash = hashed_password or DUMMY_PASSWORD_HASH
    try:
        encoded = _encode(plain_password)
    except ValueError:
        encoded = b"invalid-overlength-password"
        usable = False
    try:
        matches = bcrypt.checkpw(encoded, candidate_hash.encode("utf-8"))
    except ValueError:
        bcrypt.checkpw(encoded, DUMMY_PASSWORD_HASH.encode("utf-8"))
        return False
    return bool(plain_password) and usable and matches


def password_version(hashed_password: str) -> str:
    """A non-reversible credential tag; changes on every password reset."""
    return hmac.new(settings.SECRET_KEY.encode(), hashed_password.encode(), hashlib.sha256).hexdigest()


def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt
