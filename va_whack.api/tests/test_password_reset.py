import os
import time
import unittest
from unittest.mock import patch
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ["DATABASE_URL"] = "sqlite:///unused-auth-test.db"
os.environ["SECRET_KEY"] = "auth-test-key-only"

from app.models.models import Base, Player, PasswordReset
from app.core import security
from app.api.dependencies import get_current_player
from app.api.endpoints.auth_api import login
from app.api.endpoints.password_reset_api import (
    request_reset, complete_reset, ResetRequest, ResetComplete, send_reset_email,
)
from app.schemas.schemas import LoginRequest


class PasswordResetTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.player = Player(name="Existing", email="existing@example.com", username="existing",
                             hashed_password=security.hash_password("old-password"), age_group="20-25",
                             is_verified=True, email_verified=False)
        self.db.add(self.player)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def request_code(self, email=None, number=123456):
        tasks = BackgroundTasks()
        with patch("app.api.endpoints.password_reset_api.secrets.randbelow", return_value=number):
            response = request_reset(ResetRequest(email=email or self.player.email), tasks, self.db)
        return response, tasks

    def complete(self, **overrides):
        values = dict(email=self.player.email, code="123456", password="new-password") | overrides
        return complete_reset(ResetComplete(**values), self.db)

    def test_existing_account_keeps_username_and_invalidates_sessions(self):
        old_token = login(LoginRequest(username="existing", password="old-password"), self.db)["access_token"]
        self.request_code()
        self.assertNotEqual(self.db.query(PasswordReset).one().code_hash, "123456")
        result = self.complete(username="cannot-rename-existing")
        self.assertEqual(result["username"], "existing")
        self.assertTrue(security.verify_password("new-password", self.player.hashed_password))
        self.assertEqual(self.player.name, "Existing")
        self.assertFalse(self.player.email_verified)
        self.assertEqual(self.db.query(PasswordReset).count(), 0)
        with self.assertRaises(HTTPException):
            get_current_player(old_token, self.db)
        fresh = login(LoginRequest(username="existing", password="new-password"), self.db)
        self.assertEqual(get_current_player(fresh["access_token"], self.db).id, self.player.id)

    def test_legacy_account_can_choose_username_without_losing_identity(self):
        self.player.username = None
        self.player.hashed_password = None
        self.player.name = None
        self.player.age_group = None
        self.player.is_verified = False
        self.db.commit()
        original_id = self.player.id
        self.request_code()
        with self.assertRaises(HTTPException) as error:
            self.complete()
        self.assertIn("Choose a username", error.exception.detail)
        result = self.complete(username=" legacy-player ")
        self.assertEqual(result["username"], "legacy-player")
        self.assertEqual(self.player.id, original_id)
        self.assertIsNone(self.player.name)
        self.assertTrue(self.player.is_verified)
        self.assertEqual(self.db.query(Player).count(), 1)
        login(LoginRequest(username="legacy-player", password="new-password"), self.db)

    def test_taken_username_does_not_consume_code(self):
        self.player.username = None
        self.player.hashed_password = None
        self.db.add(Player(email="other@example.com", username="taken", is_verified=True))
        self.db.commit()
        self.request_code()
        with self.assertRaises(HTTPException) as error:
            self.complete(username="taken")
        self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(self.db.query(PasswordReset).count(), 1)
        self.complete(username="available")

    def test_unknown_and_disabled_accounts_have_same_request_response(self):
        known, tasks = self.request_code()
        unknown, unknown_tasks = self.request_code("missing@example.com")
        self.assertEqual(known, unknown)
        self.assertEqual(len(tasks.tasks), 1)
        self.assertEqual(len(unknown_tasks.tasks), 0)
        self.player.is_verified = False
        self.db.commit()
        disabled, disabled_tasks = self.request_code()
        self.assertEqual(known, disabled)
        self.assertEqual(len(disabled_tasks.tasks), 0)
        with self.assertRaises(HTTPException):
            self.complete()

    def test_wrong_expired_replaced_and_reused_codes(self):
        self.request_code()
        with self.assertRaises(HTTPException):
            self.complete(code="999999")
        self.request_code(number=654321)
        with self.assertRaises(HTTPException):
            self.complete()
        reset = self.db.query(PasswordReset).one()
        reset.expires_at = int(time.time()) - 1
        self.db.commit()
        with self.assertRaises(HTTPException):
            self.complete(code="654321")
        self.request_code()
        self.complete()
        with self.assertRaises(HTTPException):
            self.complete()

    def test_operator_password_change_invalidates_outstanding_code(self):
        self.request_code()
        self.player.hashed_password = security.hash_password("operator-password")
        self.db.commit()
        with self.assertRaises(HTTPException):
            self.complete()
        self.assertTrue(security.verify_password("operator-password", self.player.hashed_password))

    def test_request_and_verification_limits(self):
        for _ in range(3):
            self.request_code()
        with self.assertRaises(HTTPException) as error:
            self.request_code()
        self.assertEqual(error.exception.status_code, 429)
        for _ in range(10):
            with self.assertRaises(HTTPException) as error:
                self.complete(code="999999")
            self.assertEqual(error.exception.status_code, 400)
        with self.assertRaises(HTTPException) as error:
            self.complete()
        self.assertEqual(error.exception.status_code, 429)

    def test_reset_codes_cannot_confirm_report_email(self):
        from app.api.endpoints.email_verification_api import confirm_email, EmailConfirmation
        self.request_code()
        with self.assertRaises(HTTPException):
            confirm_email(EmailConfirmation(code="123456"), self.db, self.player)
        self.assertFalse(self.player.email_verified)

    def test_email_delivery_failures_do_not_raise_or_change_password(self):
        original = self.player.hashed_password
        self.request_code()
        with patch("app.services.email_service.send_password_reset", side_effect=RuntimeError("transport failed")):
            send_reset_email(self.player.email, "123456")
        self.assertEqual(self.player.hashed_password, original)

    def test_payload_password_validation(self):
        for password in ("short", "界" * 25, "😀" * 4):
            with self.assertRaises(ValidationError):
                ResetComplete(email=self.player.email, code="123456", password=password)


if __name__ == "__main__":
    unittest.main()
