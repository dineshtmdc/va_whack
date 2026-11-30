# ==============================================================================
# This file defines the API endpoints for authentication (login).
# va_whack.api\app\api\endpoints\auth_api.py
# ==============================================================================
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from datetime import timedelta

from ...schemas import schemas
from ...repository import player_repo
from ...db.session import get_db
from ...core.config import settings
from ...core import security
from ...core.rate_limit import enforce_limit

router = APIRouter()


@router.post("/token", response_model=schemas.Token)
def login(request: schemas.LoginRequest, db: Session = Depends(get_db), client_request: Request = None):
    """Exchange a username and password for an access token.

    This replaced a two step flow: a PIN was generated, emailed, and then exchanged here for a token. Login is
    now a single request and a single factor, so signing in no longer depends on mail delivery.
    """
    client = client_request.client.host if client_request and client_request.client else "unknown"
    enforce_limit(db, "login-client:" + client, limit=50)
    enforce_limit(db, "login-account:" + request.username, limit=10)
    player = player_repo.get_by_username(db, username=request.username)

    # One message for every failure, deliberately. Distinguishing "no such user" from "wrong password" lets
    # anyone enumerate which usernames exist, and the caller can do nothing useful with the difference.
    invalid_credentials = HTTPException(status_code=401, detail="Incorrect username or password")

    password_valid = security.verify_password(request.password, player.hashed_password if player else None)
    if not player or not password_valid or not player.is_verified:
        raise invalid_credentials

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = security.create_access_token(
        data={"sub": str(player.id), "pwd": security.password_version(player.hashed_password)}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "name": player.name or "", "email": player.email, "ageGroup": player.age_group or ""}
