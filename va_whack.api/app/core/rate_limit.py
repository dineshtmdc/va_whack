"""Database-backed counters, shared across workers and retained across restarts."""

import hashlib
import time
from fastapi import HTTPException
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from ..models.models import AuthRateLimit


def enforce_limit(db, identifier: str, limit: int, window_seconds: int = 300):
    now = int(time.time())
    window = now - now % window_seconds
    key = hashlib.sha256(identifier.encode()).hexdigest()
    table = AuthRateLimit.__table__
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
    statement = insert(table).values(key=key, window_start=window, attempts=1)
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.key],
        set_={"window_start": window, "attempts": case(
            (table.c.window_start == window, table.c.attempts + 1), else_=1,
        )},
    ).returning(table.c.attempts)
    try:
        # All callers use windows <= one hour. Remove inactive keys to bound storage.
        db.execute(delete(table).where(table.c.window_start < now - 86400))
        attempts = db.execute(statement).scalar_one()
        db.commit()
    except Exception:
        db.rollback()
        raise
    if attempts > limit:
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.",
                            headers={"Retry-After": str(window + window_seconds - now)})
