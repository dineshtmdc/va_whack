"""Assign credentials to an existing player without changing their reports or history."""

import argparse
from getpass import getpass

from ..core.security import hash_password
from ..repository import player_repo
from ..schemas.schemas import CredentialsRequest
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from .session import SessionLocal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("player_id", type=int)
    parser.add_argument("username")
    args = parser.parse_args()
    password = getpass("New password: ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")

    try:
        credentials = CredentialsRequest(username=args.username, password=password)
    except ValidationError as error:
        parser.error("; ".join(item["msg"] for item in error.errors(include_input=False)))

    with SessionLocal() as db:
        player = player_repo.get_by_id(db, args.player_id)
        if player is None:
            parser.error("Player not found")
        owner = player_repo.get_by_username(db, credentials.username)
        if owner is not None and owner.id != player.id:
            parser.error("Username already taken")
        player.username = credentials.username
        player.hashed_password = hash_password(credentials.password)
        player.is_verified = True
        try:
            db.commit()
        except IntegrityError as error:
            db.rollback()
            if player_repo.is_unique_violation(error):
                parser.error("Username already taken")
            raise
    print("Credentials saved. The player can now sign in.")


if __name__ == "__main__":
    main()
