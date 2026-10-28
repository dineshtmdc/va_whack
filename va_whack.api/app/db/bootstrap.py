# ==============================================================================
# Startup steps that get an existing database ready for username and password login,
# and make sure the seed administrator exists.
# va_whack.api\app\db\bootstrap.py
# ==============================================================================

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from ..core import security
from ..core.config import settings
from ..models import models
from .session import SessionLocal


def ensure_login_columns(engine: Engine) -> None:
    """Add the credential columns to an existing players table.

    Base.metadata.create_all creates missing tables but never missing columns, so a database that predates
    username and password login keeps a players table without them, and every login fails on a column that is
    not there. These statements are idempotent, so running them on every startup is harmless, and on a fresh
    database create_all has already made the columns and each one is a no-op.

    This is the job of a migration tool. The project has no Alembic setup, and adding one is a larger change
    than this; if Alembic arrives later, these two columns belong in the first revision and this can go.
    """
    if not inspect(engine).has_table("players"):
        return

    statements = (
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS username VARCHAR(100)",
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS hashed_password VARCHAR(255)",
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_players_username ON players (username)",
    )

    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


def ensure_admin_user() -> None:
    """Create the seed administrator, or give an existing one a password if it has none.

    Note there is no role or permission system in this application, so "administrator" means an ordinary
    account that happens to be called admin. It carries no extra privileges.
    """
    db = SessionLocal()

    try:
        existing = db.query(models.Player).filter(models.Player.username == settings.ADMIN_USERNAME).first()

        if existing:
            # A row can exist without a password: one created before login moved to a password, or a partially
            # seeded row. Filling it in is what makes the account usable, and leaves everything else alone.
            if not existing.hashed_password:
                existing.hashed_password = security.hash_password(settings.ADMIN_PASSWORD)
                existing.is_verified = True
                db.commit()
            return

        # The email column is unique and required, so a row already holding the seed address has to be adopted
        # rather than duplicated, or the insert fails.
        by_email = db.query(models.Player).filter(models.Player.email == settings.ADMIN_EMAIL).first()

        if by_email:
            by_email.username = settings.ADMIN_USERNAME
            by_email.hashed_password = security.hash_password(settings.ADMIN_PASSWORD)
            by_email.is_verified = True
            db.commit()
            return

        db.add(
            models.Player(
                name=settings.ADMIN_NAME,
                username=settings.ADMIN_USERNAME,
                email=settings.ADMIN_EMAIL,
                age_group="",
                is_verified=True,
                hashed_password=security.hash_password(settings.ADMIN_PASSWORD),
            )
        )
        db.commit()
    finally:
        db.close()
