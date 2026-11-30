"""Explicit schema setup: run as schema owner during a maintenance window."""

import logging
from sqlalchemy import inspect, text, or_
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from pydantic import ValidationError

from ..core import security
from ..core.config import settings
from ..models import models
from ..schemas.schemas import CredentialsRequest
from ..repository.player_repo import is_unique_violation
from .session import SessionLocal, engine

logger = logging.getLogger(__name__)


def ensure_login_columns(engine: Engine) -> None:
    """Upgrade existing players. This takes table locks: never run in API startup."""
    if not inspect(engine).has_table("players"):
        return
    statements = (
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS username VARCHAR(100)",
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS hashed_password VARCHAR(255)",
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS email_code_hash VARCHAR(64)",
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS email_code_expires_at BIGINT",
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_players_username ON players (username)",
    )
    with engine.begin() as connection:
        # Bound the wait for locks. Operators can retry during a quieter window.
        connection.execute(text("SET LOCAL lock_timeout = '5s'"))
        for statement in statements:
            connection.execute(text(statement))


def ensure_admin_user() -> None:
    """Optionally create a seed account; never modify existing accounts."""
    if not settings.ADMIN_PASSWORD:
        return
    try:
        credentials = CredentialsRequest(username=settings.ADMIN_USERNAME, password=settings.ADMIN_PASSWORD)
    except ValidationError:
        raise ValueError("Invalid ADMIN_USERNAME/ADMIN_PASSWORD: username must be 1-100 characters; "
                         "password must be at least 8 characters and at most 72 UTF-8 bytes") from None
    with SessionLocal() as db:
        existing = db.query(models.Player).filter(or_(
            models.Player.username == credentials.username,
            models.Player.email == settings.ADMIN_EMAIL,
        )).first()
        if existing:
            return
        db.add(models.Player(
            name=settings.ADMIN_NAME, username=credentials.username,
            email=settings.ADMIN_EMAIL, age_group="", is_verified=True,
            hashed_password=security.hash_password(credentials.password),
        ))
        try:
            db.commit()
        except IntegrityError as error:
            db.rollback()
            if not is_unique_violation(error):
                raise
            logger.info("Seed account creation skipped because username or email already exists")


def main():
    # Run once per deployment with a schema-owner role, while API workers are stopped.
    ensure_login_columns(engine)
    models.Base.metadata.create_all(bind=engine)
    print("Schema ready. Start the API with its runtime database role.")


if __name__ == "__main__":
    main()
