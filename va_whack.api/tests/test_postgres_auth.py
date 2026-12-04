"""Opt-in PostgreSQL checks. Set RUN_LOCAL_POSTGRES_TESTS=1 and run from va_whack.api.

Uses the local .env database in a temporary schema; never touches application tables.
"""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from dotenv import dotenv_values
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from app.core.rate_limit import enforce_limit
from app.db import bootstrap
from app.models.models import Base, Player
from app.api.endpoints.password_reset_api import request_reset, complete_reset, ResetRequest, ResetComplete
from fastapi import BackgroundTasks


@unittest.skipUnless(os.getenv("RUN_LOCAL_POSTGRES_TESTS") == "1", "Opt-in local PostgreSQL test")
class PostgreSQLAuthenticationTests(unittest.TestCase):
    def test_migration_and_concurrent_workers(self):
        url = make_url(dotenv_values(".env")["DATABASE_URL"])
        self.assertIn(url.host, ("localhost", "127.0.0.1"), "Only local test databases are allowed")
        admin = create_engine(url, connect_args={"connect_timeout": 5})
        schema = "auth_review_" + uuid4().hex
        with admin.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {schema}"))
        engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}", "connect_timeout": 5})
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE players (id SERIAL PRIMARY KEY, name VARCHAR(100), email VARCHAR(320) UNIQUE NOT NULL, age_group VARCHAR(50), is_verified BOOLEAN NOT NULL DEFAULT FALSE)"))
                connection.execute(text("INSERT INTO players (name, email) VALUES ('Legacy', 'legacy@example.com')"))
            bootstrap.ensure_login_columns(engine)
            bootstrap.ensure_login_columns(engine)
            Base.metadata.create_all(engine)
            with Session(engine) as db:
                player = db.query(Player).one()
                self.assertEqual(player.email, "legacy@example.com")
                self.assertFalse(player.email_verified)

            def attempt(_):
                with Session(engine) as db:
                    try:
                        enforce_limit(db, "concurrency-check", 10)
                        return 200
                    except HTTPException as error:
                        return error.status_code

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(attempt, range(20)))
            self.assertEqual(results.count(200), 10)
            self.assertEqual(results.count(429), 10)
            seed = SimpleNamespace(ADMIN_USERNAME="seed", ADMIN_PASSWORD="test-seed-password",
                                   ADMIN_EMAIL="seed@example.com", ADMIN_NAME="Seed")
            with patch.object(bootstrap, "settings", seed), patch.object(
                bootstrap, "SessionLocal", side_effect=lambda: Session(engine)
            ):
                with ThreadPoolExecutor(max_workers=4) as pool:
                    list(pool.map(lambda _: bootstrap.ensure_admin_user(), range(4)))
            with Session(engine) as db:
                self.assertEqual(db.query(Player).filter_by(username="seed").count(), 1)

            with Session(engine) as db:
                tasks = BackgroundTasks()
                response = request_reset(ResetRequest(email="legacy@example.com"), tasks, db)
            with patch("app.api.endpoints.password_reset_api.SessionLocal", side_effect=lambda: Session(engine)), patch(
                "app.services.email_service.send_password_reset", return_value=True
            ):
                import asyncio
                asyncio.run(tasks())
            code = tasks.tasks[0].args[2]

            def reset_once(_):
                with Session(engine) as db:
                    try:
                        complete_reset(ResetComplete(email="legacy@example.com", code=code, challenge=response["challenge"],
                                                     password="new-password", username="legacy"), db)
                        return 200
                    except HTTPException as error:
                        return error.status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(reset_once, range(2)))
            self.assertEqual(sorted(results), [200, 400])
        finally:
            engine.dispose()
            with admin.begin() as connection:
                connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            admin.dispose()
