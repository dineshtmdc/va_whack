# ==============================================================================
# This file contains data access logic for the Player model.
# The repository pattern separates database interaction from business logic.
# va_whack.api\app\repository\player_repo.py
# ==============================================================================

from sqlalchemy.orm import Session
from ..models import models
from ..schemas import schemas
from ..core import security


def is_unique_violation(error):
    original = error.orig
    return (getattr(original, "sqlstate", None) == "23505"
            or getattr(original, "pgcode", None) == "23505"
            or getattr(original, "sqlite_errorcode", None) in (1555, 2067))

# Retrieves a player from the database by their email address.
def get_by_email(db: Session, email: str):
    return db.query(models.Player).filter(models.Player.email == email).first()

# Retrieves a player from the database by their username, which is what they log in with.
def get_by_username(db: Session, username: str):
    return db.query(models.Player).filter(models.Player.username == username).first()

# Retrieves a player from the database by their unique ID.
def get_by_id(db: Session, player_id: int):
    return db.query(models.Player).filter(models.Player.id == player_id).first()

# Creates a new player record in the database.
#
# The password is hashed here and the plain text discarded, and the account is created ready to use: there is
# no emailed PIN left to confirm, so leaving is_verified False would lock every new player out.
def create(db: Session, player: schemas.PlayerRegisterRequest):
    fields = player.model_dump()
    password = fields.pop("password")

    db_player = models.Player(**fields, hashed_password=security.hash_password(password), is_verified=True)
    db.add(db_player)
    db.commit()
    # Refresh the object to get the ID assigned by the database
    db.refresh(db_player)
    return db_player

# Updates a player's status to verified.
def verify(db: Session, player: models.Player):
    player.is_verified = True
    db.commit()
    db.refresh(player)
    return player
