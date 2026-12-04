"""Email-based password recovery, including onboarding of legacy PIN-only accounts."""

import hashlib
import hmac
import logging
import secrets
import time
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import delete
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from ...core import security
from ...core.config import settings
from ...core.rate_limit import enforce_limit
from ...db.session import get_db, SessionLocal
from ...models.models import PasswordReset, Player
from ...repository import player_repo
from ...schemas.schemas import CredentialsRequest
from ...services import email_service

router = APIRouter()
logger = logging.getLogger(__name__)
REQUEST_MESSAGE = "If an eligible account uses this email, a reset code will be sent. Check your inbox and spam folder."


class ResetRequest(BaseModel):
    email: EmailStr


class ResetComplete(ResetRequest):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    password: str = Field(min_length=8)
    username: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("password")
    @classmethod
    def password_bytes(cls, value):
        return CredentialsRequest.validate_password_bytes(value)

    @field_validator("username", mode="before")
    @classmethod
    def trim_username(cls, value):
        return value.strip() if isinstance(value, str) else value


def digest(value):
    return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def challenge_id(challenge):
    return hashlib.sha256(challenge.encode()).hexdigest()


def credential_version(player):
    return security.password_version(player.hashed_password) if player.hashed_password else ""


def eligible(player):
    # Never reactivate an inactive password account. Legacy unconfirmed PIN users
    # can establish credentials after proving control of their registered email.
    return player is not None and (player.is_verified or not player.hashed_password)


def send_reset_email(email, identifier, code):
    """Resolve eligibility and snapshot credentials only after the generic response.

    A player lock serializes the snapshot with password updates. Separate challenge
    rows mean overlapping requests never replace one another's emailed codes.
    """
    try:
        with SessionLocal() as db:
            player = db.query(Player).filter(Player.email == email).with_for_update().first()
            reset = db.query(PasswordReset).filter_by(id=identifier).with_for_update().first()
            if (not eligible(player) or not reset or reset.expires_at <= int(time.time())
                    or reset.credential_version is not None):
                return
            reset.player_id = player.id
            reset.credential_version = credential_version(player)
            db.commit()
        if not email_service.send_password_reset(email, code, identifier[:8]):
            logger.warning("Password reset email delivery failed")
    except Exception:
        logger.warning("Password reset email preparation or delivery failed")


def throttle(db, request, email, action, account_limit, client_limit):
    client = request.client.host if request and request.client else "unknown"
    enforce_limit(db, f"reset-{action}-client:{client}", client_limit, 900)
    # A caller cannot spend another client's email allowance.
    enforce_limit(db, f"reset-{action}-email-client:{client}:{email.lower()}", account_limit, 900)


@router.post("/password-reset/request")
def request_reset(payload: ResetRequest, background_tasks: BackgroundTasks,
                  db: Session = Depends(get_db), client_request: Request = None):
    throttle(db, client_request, payload.email, "send", 3, 20)
    challenge = secrets.token_urlsafe(32)
    identifier = challenge_id(challenge)
    code = secrets.token_urlsafe(24)
    # Identical foreground work for every email, including unknown/inactive users.
    db.execute(delete(PasswordReset).where(PasswordReset.expires_at <= int(time.time())))
    db.add(PasswordReset(id=identifier, email_hash=digest(payload.email),
                         code_hash=digest(f"{identifier}:{code}"), expires_at=int(time.time()) + 900))
    db.commit()
    background_tasks.add_task(send_reset_email, payload.email, identifier, code)
    return {"message": REQUEST_MESSAGE, "challenge": challenge, "reference": identifier[:8]}


@router.post("/password-reset/complete")
def complete_reset(payload: ResetComplete, db: Session = Depends(get_db), client_request: Request = None):
    client = client_request.client.host if client_request and client_request.client else "unknown"
    enforce_limit(db, f"reset-verify-client:{client}", 50, 900)
    identifier = challenge_id(payload.challenge)
    enforce_limit(db, f"reset-verify-challenge:{identifier}", 10, 900)
    invalid = HTTPException(status_code=400, detail="Invalid or expired reset code")
    # Lock the player before the code record: an operator reset and two concurrent
    # completions must not both win. The credential snapshot also invalidates old codes.
    player = db.query(Player).filter(Player.email == payload.email).with_for_update().first()
    reset = db.query(PasswordReset).filter_by(id=identifier, player_id=player.id).with_for_update().first() if player else None
    if (not eligible(player) or not reset or reset.expires_at <= int(time.time())
            or not hmac.compare_digest(reset.code_hash, digest(f"{identifier}:{payload.code}"))
            or not hmac.compare_digest(reset.email_hash, digest(payload.email))
            or reset.credential_version != credential_version(player)):
        db.rollback()
        raise invalid

    username = player.username or payload.username
    if not username:
        db.rollback()
        raise HTTPException(status_code=400, detail="Choose a username for your existing account")
    owner = player_repo.get_by_username(db, username)
    if owner is not None and owner.id != player.id:
        db.rollback()
        raise HTTPException(status_code=400, detail="Username already taken. Please choose another.")

    player.username = username
    player.hashed_password = security.hash_password(payload.password)
    player.is_verified = True
    db.delete(reset)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if player_repo.is_unique_violation(error):
            raise HTTPException(status_code=400, detail="Username already taken. Please choose another.") from None
        raise
    return {"message": "Password saved. Sign in with your username and new password.", "username": username}
