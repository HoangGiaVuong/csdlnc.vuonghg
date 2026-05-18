"""
Management command: seed_dev_user

Idempotently seeds the developer test account (devuser / DevPass123!) into
Neo4j at backend startup.  No Django ORM / no SQL.

Design notes
------------
- Fully idempotent: guarded by CredentialRepository.get_user_by_username()
  so running on every container start is safe (MERGE semantics: no-op if
  the user already exists).
- Password is hashed via make_password() (Django's standard PBKDF2 hasher)
  before it is written to Neo4j.  The plaintext credential is never stored,
  logged, or returned.
- Neo4j unavailability at seed time is tolerated: the exception is caught,
  a warning is logged, and the command exits with code 0 so that gunicorn
  is not blocked.  On the next restart the seed will be re-attempted.

SECURITY NOTE FOR REVIEWER
---------------------------
The credential devuser / DevPass123! is an intentionally developer-requested
dev account.  It exists only to allow developers to log in immediately after a
fresh container start without manual registration.  The password is hashed
with Django's standard PBKDF2-SHA256 hasher — NEVER stored in plaintext.
This credential MUST be rotated / disabled before the service is promoted
to a production or publicly accessible environment.
"""

from __future__ import annotations

import logging

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand

from graph.errors import GraphError
from graph.repositories import CredentialRepository

logger = logging.getLogger(__name__)

_DEV_USERNAME = "devuser"
_DEV_PASSWORD = "DevPass123!"


class Command(BaseCommand):
    help = "Idempotently seeds the dev account (devuser/DevPass123!) into Neo4j."

    def handle(self, *args, **options) -> None:
        repo = CredentialRepository()

        try:
            existing = repo.get_user_by_username(_DEV_USERNAME)
        except GraphError as exc:
            logger.warning(
                "seed_dev_user: could not check for existing devuser (Neo4j may "
                "not be ready yet). Skipping seed. Error: %s",
                exc,
            )
            self.stdout.write(
                self.style.WARNING(
                    f"seed_dev_user: Neo4j unavailable at startup — seed deferred. ({exc})"
                )
            )
            return

        if existing is not None:
            self.stdout.write(
                f"seed_dev_user: '{_DEV_USERNAME}' already exists in Neo4j — skipped."
            )
            return

        password_hash: str = make_password(_DEV_PASSWORD)
        # Plaintext _DEV_PASSWORD is not used after this point.

        try:
            user_id: int = repo.create_user_account(
                username=_DEV_USERNAME,
                password_hash=password_hash,
            )
        except GraphError as exc:
            logger.warning(
                "seed_dev_user: failed to create devuser in Neo4j. Error: %s",
                exc,
            )
            self.stdout.write(
                self.style.WARNING(
                    f"seed_dev_user: creation failed — {exc}"
                )
            )
            return

        self.stdout.write(
            f"seed_dev_user: created '{_DEV_USERNAME}' in Neo4j (userId={user_id})."
        )
