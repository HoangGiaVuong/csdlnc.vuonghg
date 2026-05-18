"""
Django AppConfig for the graph package.

Wires the driver shutdown hook to the process-exit signal so the neo4j
driver is cleanly closed when the Django server stops (HLD §6.4).

Also ensures the C5 UNIQUE constraint on User.username is present at
startup so persisted/upgraded volumes that pre-date phase_0_schema.cypher
get the constraint applied (TERTIARY fix for duplicate-username integrity).
"""

import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class GraphConfig(AppConfig):
    name = "graph"
    verbose_name = "Graph Service"

    def ready(self) -> None:
        import atexit
        from graph.connection import close_driver

        atexit.register(close_driver)

        # TERTIARY FIX: idempotently apply the C5 UNIQUE constraint on
        # User.username so volumes that were never initialised with
        # phase_0_schema.cypher still get the DB-level uniqueness backstop.
        # Errors are caught and logged as WARNING — a Neo4j-unavailable error
        # at startup must NOT prevent gunicorn from starting (mirrors the
        # tolerance pattern used by the seed_dev_user management command).
        try:
            from graph.repositories import CredentialRepository

            CredentialRepository().ensure_username_unique_constraint()
            logger.info(
                "graph.apps: user_username_unique constraint ensured on Neo4j."
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "graph.apps: could not ensure user_username_unique constraint "
                "(Neo4j may not be ready yet — constraint will be applied on "
                "next restart). Error: %s",
                exc,
            )
