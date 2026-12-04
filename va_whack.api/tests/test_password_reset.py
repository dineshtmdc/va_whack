import os
import asyncio
import secrets
import hashlib
import time
import unittest
from unittest.mock import patch
from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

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
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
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

    def request_code(self, email=None, number=123456, run=True, client=None):
        tasks = BackgroundTasks()
        with patch("app.api.endpoints.password_reset_api.secrets.token_urlsafe", side_effect=[secrets.token_urlsafe(32), str(number).ljust(32, "A")]):
            response = request_reset(ResetRequest(email=email or self.player.email), tasks, self.db, client)
        self.challenge = response["challenge"]
        if run:
            with patch("app.api.endpoints.password_reset_api.SessionLocal", side_effect=lambda: Session(self.engine)), patch(
                "app.services.email_service.send_password_reset", return_value=True
            ):
                asyncio.run(tasks())
        self.db.expire_all()
        return response, tasks

    def complete(self, **overrides):
        values = dict(email=self.player.email, code="123456".ljust(32, "A"), password="new-password", challenge=self.challenge) | overrides
        values["code"] = values["code"].ljust(32, "A")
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
        self.assertEqual(known["message"], unknown["message"])
        self.assertEqual(len(tasks.tasks), 1)
        self.assertEqual(len(unknown_tasks.tasks), 1)
        self.player.is_verified = False
        self.db.commit()
        disabled, disabled_tasks = self.request_code()
        self.assertEqual(known["message"], disabled["message"])
        self.assertEqual(len(disabled_tasks.tasks), 1)
        with self.assertRaises(HTTPException):
            self.complete()

    def test_wrong_expired_mismatched_and_reused_codes(self):
        self.request_code()
        with self.assertRaises(HTTPException):
            self.complete(code="999999")
        self.request_code(number=654321)
        with self.assertRaises(HTTPException):
            self.complete()
        reset = self.db.query(PasswordReset).filter_by(id=hashlib.sha256(self.challenge.encode()).hexdigest()).one()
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

    def test_queued_sender_is_executed_and_failures_are_logged(self):
        original = self.player.hashed_password
        response, tasks = self.request_code(run=False)
        task = tasks.tasks[0]
        self.assertIs(task.func, send_reset_email)
        self.assertEqual(task.args[0], self.player.email)
        self.assertEqual(task.args[2], "123456".ljust(32, "A"))
        with patch("app.api.endpoints.password_reset_api.SessionLocal", side_effect=lambda: Session(self.engine)), patch(
            "app.services.email_service.send_password_reset", side_effect=RuntimeError("transport failed")
        ) as sender, self.assertLogs("app.api.endpoints.password_reset_api", level="WARNING"):
            asyncio.run(tasks())
        sender.assert_called_once_with(self.player.email, task.args[2], response["reference"])
        self.db.refresh(self.player)
        self.assertEqual(self.player.hashed_password, original)

    def test_other_clients_cannot_exhaust_victim_request_quota(self):
        attacker = Request({"type": "http", "client": ("192.0.2.1", 1234)})
        victim = Request({"type": "http", "client": ("192.0.2.2", 1234)})
        for _ in range(3):
            self.request_code(client=attacker)
        with self.assertRaises(HTTPException):
            self.request_code(client=attacker)
        self.request_code(client=victim)
        self.complete()

    def test_reversed_delivery_does_not_supersede_codes(self):
        first, first_tasks = self.request_code(run=False)
        second, second_tasks = self.request_code(number=654321, run=False)
        with patch("app.api.endpoints.password_reset_api.SessionLocal", side_effect=lambda: Session(self.engine)), patch(
            "app.services.email_service.send_password_reset", return_value=True
        ) as sender:
            asyncio.run(second_tasks())
            asyncio.run(first_tasks())
        self.assertEqual(sender.call_args_list[0].args[2], second["reference"])
        self.assertEqual(sender.call_args_list[1].args[2], first["reference"])
        self.complete(challenge=first["challenge"])
        with self.assertRaises(HTTPException):
            self.complete(challenge=second["challenge"], code="654321")

    def test_other_request_cannot_exhaust_victim_completion_quota(self):
        victim, _ = self.request_code()
        attacker, _ = self.request_code(number=654321)
        for _ in range(10):
            with self.assertRaises(HTTPException):
                self.complete(challenge=attacker["challenge"], code="999999")
        with self.assertRaises(HTTPException) as error:
            self.complete(challenge=attacker["challenge"], code="654321")
        self.assertEqual(error.exception.status_code, 429)
        self.complete(challenge=victim["challenge"])

    def test_snapshot_is_taken_when_background_task_locks_player(self):
        _, tasks = self.request_code(run=False)
        self.player.hashed_password = security.hash_password("changed-before-task")
        self.db.commit()
        with patch("app.api.endpoints.password_reset_api.SessionLocal", side_effect=lambda: Session(self.engine)), patch(
            "app.services.email_service.send_password_reset", return_value=True
        ):
            asyncio.run(tasks())
        self.complete()

    def test_foreground_work_is_identical_and_eligibility_is_deferred(self):
        with patch("app.api.endpoints.password_reset_api.eligible") as check:
            known, known_tasks = self.request_code(run=False)
            unknown, unknown_tasks = self.request_code("missing@example.com", run=False)
        check.assert_not_called()
        self.assertEqual(known.keys(), unknown.keys())
        self.assertEqual(len(known_tasks.tasks), len(unknown_tasks.tasks))
        self.assertEqual(self.db.query(PasswordReset).count(), 2)
        with patch("app.api.endpoints.password_reset_api.SessionLocal", side_effect=lambda: Session(self.engine)), patch(
            "app.services.email_service.send_password_reset", return_value=True
        ) as sender:
            asyncio.run(unknown_tasks())
            sender.assert_not_called()
            asyncio.run(known_tasks())
            sender.assert_called_once()

    def test_payload_password_validation(self):
        for password in ("short", "界" * 25, "😀" * 4):
            with self.assertRaises(ValidationError):
                ResetComplete(email=self.player.email, code="A" * 32, challenge="B" * 43, password=password)


if __name__ == "__main__":
    unittest.main()
