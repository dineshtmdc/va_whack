"""Run with python -m unittest discover -s tests. No external database or mail required."""

import os
import unittest

os.environ["DATABASE_URL"] = "sqlite:///unused-auth-test.db"
os.environ["SECRET_KEY"] = "auth-test-key-only"

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.endpoints.auth_api import login
from app.api.endpoints.players_api import register_player
from app.core import security
from app.models.models import Base, Player
from app.schemas.schemas import LoginRequest, PlayerRegisterRequest, Token


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.payload = dict(name="Test Player", username="player", password="correct-password",
                            email="reports@example.com", age_group="20-25")

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def register(self, **changes):
        return register_player(PlayerRegisterRequest(**(self.payload | changes)), self.db)

    def test_registration_and_login_preserve_report_email(self):
        registered = Token(**self.register(username=" player "))
        player = self.db.query(Player).one()
        self.assertNotEqual(player.hashed_password, self.payload["password"])
        self.assertTrue(security.verify_password(self.payload["password"], player.hashed_password))
        signed_in = Token(**login(LoginRequest(username=" player ", password=self.payload["password"]), self.db))
        self.assertEqual(signed_in.email, "reports@example.com")
        self.assertEqual(registered.email, signed_in.email)
        claims = security.jwt.decode(signed_in.access_token, security.settings.SECRET_KEY,
                                     algorithms=[security.settings.ALGORITHM])
        self.assertEqual(claims["sub"], str(player.id))

    def test_bad_credentials_and_email_cannot_sign_in(self):
        self.register()
        for username, password in [("missing", "correct-password"), ("player", "wrong"),
                                   ("reports@example.com", "correct-password")]:
            with self.assertRaises(HTTPException) as error:
                login(LoginRequest(username=username, password=password), self.db)
            self.assertEqual(error.exception.status_code, 401)
            self.assertEqual(error.exception.detail, "Incorrect username or password")

    def test_duplicate_username_rejected(self):
        self.register()
        with self.assertRaises(HTTPException) as error:
            self.register(email="another@example.com")
        self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(self.db.query(Player).count(), 1)

    def test_registration_validation(self):
        for changes in [dict(username=" "), dict(username="x" * 101), dict(password="short"),
                        dict(password="x" * 73), dict(password="界" * 25), dict(email="invalid")]:
            with self.assertRaises(ValidationError):
                PlayerRegisterRequest(**(self.payload | changes))

    def test_legacy_and_invalid_hashes_fail_closed(self):
        self.assertFalse(security.verify_password("password", None))
        self.assertFalse(security.verify_password("password", "invalid"))
        hashed = security.hash_password("x" * 72)
        self.assertFalse(security.verify_password("x" * 73, hashed))
        self.db.add(Player(name="Legacy", email="legacy@example.com", username="legacy", is_verified=True))
        self.db.commit()
        with self.assertRaises(HTTPException) as error:
            login(LoginRequest(username="legacy", password="password"), self.db)
        self.assertEqual(error.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
