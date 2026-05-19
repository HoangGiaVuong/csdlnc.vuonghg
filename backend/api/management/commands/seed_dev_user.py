"""
Management command: seed_dev_user

Idempotently ensures the developer test account (username='devuser') exists
as a Neo4j User node at backend startup.  Also assigns 'giavuong<i>'
usernames to dataset User nodes with userId 1..24 (DEV/DEMO, NFR-6).
No password, no credential.

Design notes
------------
- Passwordless: the User node carries only userId and username — no
  passwordHash is stored, set, or hashed anywhere in this command.
- Fully idempotent: uses UserIdentityRepository.get_or_create_by_username()
  (MERGE semantics: no-op if the user already exists).  Safe to run on every
  container start.
- Neo4j unavailability at seed time is tolerated: the exception is caught,
  a warning is logged, and the command exits cleanly so that gunicorn is
  not blocked.  On the next restart the seed will be re-attempted.
- Redundant with graph.apps.GraphConfig.ready() which already performs this
  step at startup (HLD §5.1).  This command is kept so the Dockerfile CMD
  continues to work unchanged and provides an explicit, visible idempotent
  no-op when devuser is already present.
- The giavuong1..24 seed (ensure_demo_usernames) is equally idempotent:
  it only sets username where the node exists and username is currently NULL,
  so it never clobbers an existing username (C5 safety).

SECURITY NOTE FOR REVIEWER (HLD §5.1, NFR-6)
----------------------------------------------
The devuser and giavuong1..24 accounts are credential-free dev/demo
conveniences.  They carry NO password and NO hash.  Anyone can log in as
these usernames because login is passwordless.  This MUST NOT be deployed to
production, staging, or any publicly accessible environment.
"""

from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from graph.errors import GraphError
from graph.repositories import UserIdentityRepository

logger = logging.getLogger(__name__)

_DEV_USERNAME = "devuser"


class Command(BaseCommand):
    help = (
        "Idempotently ensures the credential-free devuser account exists in Neo4j "
        "and assigns giavuong1..24 demo usernames to dataset users 1..24."
    )

    def handle(self, *args, **options) -> None:
        repo = UserIdentityRepository()

        try:
            # Ensure devuser node (existing behaviour — unchanged)
            result = repo.get_or_create_by_username(_DEV_USERNAME)

            if result["created"]:
                self.stdout.write(
                    f"seed_dev_user: created '{_DEV_USERNAME}' in Neo4j "
                    f"(userId={result['userId']})."
                )
            else:
                self.stdout.write(
                    f"seed_dev_user: '{_DEV_USERNAME}' already exists in Neo4j "
                    f"(userId={result['userId']}) — skipped."
                )

            # DEV/DEMO convenience — NFR-6.
            # Assign 'giavuong<i>' to dataset User nodes with userId 1..24
            # where no username is set yet.  Idempotent; never overwrites.
            updated = repo.ensure_demo_usernames()
            if updated > 0:
                self.stdout.write(
                    f"seed_dev_user: assigned giavuong1..24 demo usernames "
                    f"to {updated} dataset user node(s)."
                )
            else:
                self.stdout.write(
                    "seed_dev_user: giavuong1..24 demo usernames already set "
                    "(or dataset not loaded yet) — no update needed."
                )

        except GraphError as exc:
            logger.warning(
                "seed_dev_user: could not complete seed in Neo4j (Neo4j may "
                "not be ready yet). Skipping. Error: %s",
                exc,
            )
            self.stdout.write(
                self.style.WARNING(
                    f"seed_dev_user: Neo4j unavailable at startup — seed deferred. ({exc})"
                )
            )
