import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock

os.environ["DATABASE_URL"] = "sqlite:///unused-auth-test.db"
os.environ["SECRET_KEY"] = "auth-test-key-only"

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_player
from app.api.endpoints.auth_api import login
from app.api.endpoints.players_api import register_player
from app.api.endpoints.email_verification_api import request_confirmation, confirm_email, EmailConfirmation
from app.api.endpoints import games_api
from app.core import security, rate_limit
from app.db import bootstrap, set_credentials
from app.models.models import Base, Player
from app.schemas.schemas import LoginRequest, PlayerRegisterRequest


class ReviewRegressionTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.payload = dict(name="Player", username="player", password="correct-password",
                            email="player@example.com", age_group="20-25")
        self.seed = SimpleNamespace(ADMIN_USERNAME="admin", ADMIN_PASSWORD="configured-password",
                                    ADMIN_EMAIL="admin@example.com", ADMIN_NAME="Admin")

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def register(self):
        return register_player(PlayerRegisterRequest(**self.payload), self.db)

    def seed_account(self):
        with patch.object(bootstrap, "settings", self.seed), patch.object(
            bootstrap, "SessionLocal", side_effect=lambda: Session(self.engine)
        ):
            bootstrap.ensure_admin_user()

    def test_seed_requires_explicit_password(self):
        self.seed.ADMIN_PASSWORD = None
        self.seed_account()
        self.assertEqual(self.db.query(Player).count(), 0)

    def test_seed_does_not_adopt_email_or_username(self):
        for field in ("email", "username"):
            with self.subTest(field=field):
                self.db.query(Player).delete()
                player = Player(name=None, age_group=None, email="other@example.com", username="other", is_verified=False)
                setattr(player, field, getattr(self.seed, "ADMIN_" + field.upper()))
                self.db.add(player)
                self.db.commit()
                snapshot = (player.username, player.email, player.hashed_password, player.is_verified)
                self.seed_account()
                self.db.refresh(player)
                self.assertEqual(snapshot, (player.username, player.email, player.hashed_password, player.is_verified))
                self.assertEqual(self.db.query(Player).count(), 1)

    def test_seed_creation_is_idempotent_and_unconfirmed(self):
        self.seed_account()
        self.seed_account()
        player = self.db.query(Player).one()
        self.assertTrue(security.verify_password(self.seed.ADMIN_PASSWORD, player.hashed_password))
        self.assertFalse(player.email_verified)

    def test_seed_unique_race_is_rolled_back(self):
        self.seed_account()
        # Both workers saw no account before one committed: reproduce the stale read.
        with patch("sqlalchemy.orm.Query.first", return_value=None):
            self.seed_account()
        self.assertEqual(self.db.query(Player).count(), 1)

    def test_invalid_seed_password_has_clear_error_without_secret(self):
        self.seed.ADMIN_PASSWORD = "界" * 25
        with self.assertRaisesRegex(ValueError, "ADMIN_USERNAME/ADMIN_PASSWORD") as error:
            self.seed_account()
        self.assertNotIn(self.seed.ADMIN_PASSWORD, str(error.exception))
        self.assertEqual(self.db.query(Player).count(), 0)

    def test_registration_unique_race_returns_conflict_and_recovers_session(self):
        self.register()
        player = self.db.query(Player).one()
        with patch("app.repository.player_repo.get_by_email", side_effect=[None, player]), patch(
            "app.repository.player_repo.get_by_username", return_value=None
        ):
            with self.assertRaises(HTTPException) as error:
                self.register()
        self.assertEqual((error.exception.status_code, error.exception.detail), (400, "Email already registered"))
        self.assertEqual(self.db.query(Player).count(), 1)

    def test_password_reset_revokes_old_token_and_handles_nullable_profile(self):
        token = self.register()["access_token"]
        player = get_current_player(token, self.db)
        player.name = None
        player.age_group = None
        self.db.commit()
        with patch("sys.argv", ["set_credentials", str(player.id), "player"]), patch.object(
            set_credentials, "getpass", return_value="new-password"
        ), patch.object(set_credentials, "SessionLocal", side_effect=lambda: Session(self.engine)):
            set_credentials.main()
        self.db.expire_all()
        with self.assertRaises(HTTPException) as error:
            get_current_player(token, self.db)
        self.assertEqual(error.exception.status_code, 401)
        fresh = login(LoginRequest(username="player", password="new-password"), self.db)
        self.assertEqual(get_current_player(fresh["access_token"], self.db).id, player.id)
        self.assertFalse(player.email_verified)

    def test_unknown_and_inactive_accounts_have_same_failure_and_bcrypt_work(self):
        self.register()
        self.db.query(Player).update({"is_verified": False})
        self.db.commit()
        for username in ("missing", "player"):
            with patch.object(security.bcrypt, "checkpw", wraps=security.bcrypt.checkpw) as check:
                with self.assertRaises(HTTPException) as error:
                    login(LoginRequest(username=username, password="correct-password"), self.db)
                self.assertEqual((error.exception.status_code, error.exception.detail), (401, "Incorrect username or password"))
                check.assert_called_once()

    def test_shared_throttle_expires_and_isolates_keys(self):
        with patch.object(rate_limit.time, "time", return_value=600):
            rate_limit.enforce_limit(self.db, "account:a", 1)
            with Session(self.engine) as other_worker:
                with self.assertRaises(HTTPException) as error:
                    rate_limit.enforce_limit(other_worker, "account:a", 1)
            self.assertEqual(error.exception.status_code, 429)
            self.assertEqual(error.exception.headers["Retry-After"], "300")
            rate_limit.enforce_limit(self.db, "account:b", 1)
        with patch.object(rate_limit.time, "time", return_value=900):
            rate_limit.enforce_limit(self.db, "account:a", 1)

    def test_login_is_throttled_before_password_check(self):
        with patch.object(security, "verify_password", return_value=False) as check:
            for _ in range(10):
                with self.assertRaises(HTTPException):
                    login(LoginRequest(username="missing", password="guess"), self.db)
            with self.assertRaises(HTTPException) as error:
                login(LoginRequest(username="missing", password="guess"), self.db)
            self.assertEqual(error.exception.status_code, 429)
            self.assertEqual(check.call_count, 10)

    def test_report_email_confirmation_is_separate_and_single_use(self):
        token = self.register()["access_token"]
        player = get_current_player(token, self.db)
        self.assertFalse(player.email_verified)
        with patch("app.services.email_service.send_report_email_confirmation", return_value=True) as send:
            request_confirmation(self.db, player)
        code = send.call_args.args[1]
        self.assertNotEqual(player.email_code_hash, code)
        confirm_email(EmailConfirmation(code=code), self.db, player)
        self.db.refresh(player)
        self.assertTrue(player.email_verified)
        with self.assertRaises(HTTPException):
            confirm_email(EmailConfirmation(code=code), self.db, player)

    def test_report_confirmation_rejects_expired_wrong_and_replaced_codes(self):
        self.register()
        player = self.db.query(Player).one()
        with patch("app.services.email_service.send_report_email_confirmation", return_value=True), patch(
            "app.api.endpoints.email_verification_api.secrets.randbelow", side_effect=[123456, 654321]
        ):
            request_confirmation(self.db, player)
            request_confirmation(self.db, player)
        for code in ("123456", "000000"):
            with self.assertRaises(HTTPException):
                confirm_email(EmailConfirmation(code=code), self.db, player)
        player.email_code_expires_at = int(time.time()) - 1
        self.db.commit()
        with self.assertRaises(HTTPException):
            confirm_email(EmailConfirmation(code="654321"), self.db, player)
        self.assertFalse(player.email_verified)

    def test_unconfirmed_report_stops_before_generation_or_email(self):
        self.register()
        player = self.db.query(Player).one()
        with patch.object(games_api, "__generate_ai_report") as generate, patch.object(
            games_api.email_service, "send_summary_report"
        ) as send:
            with self.assertRaises(HTTPException) as error:
                games_api.generate_and_email_ai_report("session", self.db, player)
            self.assertEqual(error.exception.status_code, 403)
            generate.assert_not_called()
            send.assert_not_called()

    def test_confirmation_email_failure_and_resend_limit(self):
        self.register()
        player = self.db.query(Player).one()
        with patch("app.services.email_service.send_report_email_confirmation", return_value=False) as send:
            for _ in range(3):
                with self.assertRaises(HTTPException) as error:
                    request_confirmation(self.db, player)
                self.assertEqual(error.exception.status_code, 503)
            with self.assertRaises(HTTPException) as error:
                request_confirmation(self.db, player)
            self.assertEqual(error.exception.status_code, 429)
            self.assertEqual(send.call_count, 3)


if __name__ == "__main__":
    unittest.main()
