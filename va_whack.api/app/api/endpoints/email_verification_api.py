"""Confirm report delivery addresses independently of password login."""

import hashlib
import hmac
import secrets
import time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session
from ...core.config import settings
from ...core.rate_limit import enforce_limit
from ...db.session import get_db
from ...models.models import Player
from ...services import email_service
from ..dependencies import get_current_player

router = APIRouter()


class EmailConfirmation(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


def code_hash(player, code):
    value = f"report-email:{player.id}:{player.email}:{code}"
    return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


@router.get("/report-email")
def email_status(current_player: Player = Depends(get_current_player)):
    return {"email": current_player.email, "verified": current_player.email_verified}


@router.post("/report-email/request-confirmation")
def request_confirmation(db: Session = Depends(get_db), current_player: Player = Depends(get_current_player)):
    if current_player.email_verified:
        return {"message": "Report email already confirmed"}
    enforce_limit(db, f"email-send:{current_player.id}", limit=3, window_seconds=900)
    code = f"{secrets.randbelow(1000000):06d}"
    current_player.email_code_hash = code_hash(current_player, code)
    current_player.email_code_expires_at = int(time.time()) + 900
    db.commit()
    if not email_service.send_report_email_confirmation(current_player.email, code):
        raise HTTPException(status_code=503, detail="Could not send confirmation email. Please try again later.")
    return {"message": "Confirmation code sent. It expires in 15 minutes."}


@router.post("/report-email/confirm")
def confirm_email(request: EmailConfirmation, db: Session = Depends(get_db),
                  current_player: Player = Depends(get_current_player)):
    enforce_limit(db, f"email-confirm:{current_player.id}", limit=10, window_seconds=900)
    # Consume the code and mark the address confirmed atomically, including across workers.
    result = db.execute(update(Player).where(
        Player.id == current_player.id,
        Player.email == current_player.email,
        Player.email_code_hash == code_hash(current_player, request.code),
        Player.email_code_expires_at > int(time.time()),
    ).values(email_verified=True, email_code_hash=None, email_code_expires_at=None))
    db.commit()
    if result.rowcount != 1:
        raise HTTPException(status_code=400, detail="Invalid or expired confirmation code")
    return {"message": "Report email confirmed", "verified": True}
