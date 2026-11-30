# ==============================================================================
# This file defines the API endpoints related to player management.
# This includes registration, which now creates an account that can sign in immediately.
# va_whack.api\app\api\endpoints\players_api.py
# ==============================================================================

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from datetime import timedelta

from ...schemas import schemas
from ...repository import player_repo
from ...db.session import get_db
from ...core.config import settings
from ...core import security

router = APIRouter()


@router.post("/register", response_model=schemas.Token, status_code=201)
def register_player(player_in: schemas.PlayerRegisterRequest, db: Session = Depends(get_db)):
    """Create an account and sign it straight in.

    Registration used to email a PIN, which /players/verify then exchanged for a token. With login moved to a
    username and password there is nothing for that PIN to prove, so the account is usable at once and this
    returns the token /players/verify used to return. That endpoint is gone.
    """
    if player_repo.get_by_email(db, email=player_in.email):
        raise HTTPException(status_code=400, detail="Email already registered")

    if player_repo.get_by_username(db, username=player_in.username):
        raise HTTPException(status_code=400, detail="Username already taken")

    try:
        new_player = player_repo.create(db=db, player=player_in)
    except IntegrityError as error:
        db.rollback()
        if not player_repo.is_unique_violation(error):
            raise
        if player_repo.get_by_email(db, email=player_in.email):
            raise HTTPException(status_code=400, detail="Email already registered") from None
        raise HTTPException(status_code=400, detail="Username already taken") from None

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = security.create_access_token(
        data={"sub": str(new_player.id), "pwd": security.password_version(new_player.hashed_password)}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "name": new_player.name, "email": new_player.email, "ageGroup": new_player.age_group}
