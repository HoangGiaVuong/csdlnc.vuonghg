"""
Django AppConfig for the graph package.

Wires the driver shutdown hook to the process-exit signal so the neo4j
driver is cleanly closed when the Django server stops (HLD §6.4).

Also performs idempotent backend startup steps (HLD §5.1, §6.1):
  (a) Ensures the C5 UNIQUE constraint on User.username is present so that
      any subsequent MERGE (u:User {username:$username}) is race-safe.
  (b) Ensures the devuser User node exists via get-or-create-by-username —
      no password, no credential.  Equivalent to anyone logging in as devuser.
  (c) DEV/DEMO (NFR-6): assigns username = 'giavuong<i>' to dataset User
      nodes with userId 1..24 if they exist and have no username yet.
      Idempotent; never overwrites an existing username.

NOTE: GDS precompute (formerly step d) has been moved to the
``precompute_similarity`` management command which runs ONCE in a single
process before gunicorn forks workers (HLD §6.5.4).  Running it in ready()
caused an 8-way race with --workers 8 (concurrent DROP/CREATE on 'recGraph').
The lazy-rebuild path in RecommendationRepository.ensure_precomputed_or_build()
remains as a safety net for the first optimized recommendation request
if the startup command was somehow skipped (HLD §10.11).

All steps tolerate Neo4j unavailability at startup: errors are caught and
logged as WARNING so gunicorn is not blocked.  On the next restart the steps
will be re-attempted.

SECURITY CAVEAT (HLD §5.1, NFR-6): devuser and giavuong1..24 are
credential-free dev/demo accounts.  They MUST NOT be deployed to production
or publicly accessible environments.
"""

import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)

_DEV_USERNAME = "devuser"


class GraphConfig(AppConfig):
    name = "graph"
    verbose_name = "Graph Service"

    def ready(self) -> None:
        import atexit
        from graph.connection import close_driver

        atexit.register(close_driver)

        # Backend startup steps (HLD §5.1):
        # (a) Ensure C5 UNIQUE constraint on User.username exists.
        # (b) Ensure devuser node exists (credential-free get-or-create).
        # (c) Ensure giavuong1..24 dataset usernames are set (DEV/DEMO, NFR-6).
        # All are no-ops if already applied.  Errors are tolerated so that
        # gunicorn starts even when Neo4j is not yet available.
        try:
            from graph.repositories import UserIdentityRepository

            repo = UserIdentityRepository()

            # (a) Ensure C5 UNIQUE constraint
            repo.ensure_username_unique_constraint()
            logger.info(
                "graph.apps: user_username_unique constraint ensured on Neo4j."
            )

            # (b) Ensure devuser node exists (passwordless get-or-create)
            result = repo.get_or_create_by_username(_DEV_USERNAME)
            if result["created"]:
                logger.info(
                    "graph.apps: devuser provisioned in Neo4j (userId=%d).",
                    result["userId"],
                )
            else:
                logger.info(
                    "graph.apps: devuser already exists in Neo4j (userId=%d).",
                    result["userId"],
                )

            # (c) DEV/DEMO convenience — NFR-6.
            # Assigns 'giavuong<i>' to dataset User nodes with userId 1..24
            # where no username is set yet.  Idempotent; never overwrites an
            # existing username.  No-op if ETL has not loaded the dataset yet.
            updated = repo.ensure_demo_usernames()
            if updated > 0:
                logger.info(
                    "graph.apps: assigned giavuong1..24 demo usernames "
                    "to %d dataset user node(s).",
                    updated,
                )
            else:
                logger.info(
                    "graph.apps: giavuong1..24 demo usernames already set "
                    "(or dataset not loaded yet) — no update needed."
                )

        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "graph.apps: could not complete backend startup step "
                "(Neo4j may not be ready yet — will retry on next restart). "
                "Error: %s",
                exc,
            )
