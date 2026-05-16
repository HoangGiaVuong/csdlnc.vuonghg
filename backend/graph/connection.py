"""
Neo4j driver lifecycle — one shared driver per process (HLD §6.4).

Usage
-----
  from graph.connection import get_driver, close_driver

  driver = get_driver()           # returns (or lazily creates) the singleton
  close_driver()                  # called at application shutdown
  # See apps.py for the AppConfig shutdown signal that calls close_driver().

Credentials and URI are read from Django settings, which in turn read the
environment variables NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD (see settings.py).
No credentials appear in source (HLD §8, .env.example contract).
"""

from __future__ import annotations

import logging

from django.conf import settings
from neo4j import Driver, GraphDatabase
from neo4j.exceptions import ServiceUnavailable

from graph.errors import GraphUnavailableError

logger = logging.getLogger(__name__)

_driver: Driver | None = None


def get_driver() -> Driver:
    """Return the process-wide Neo4j Driver, creating it on first call."""
    global _driver
    if _driver is None:
        try:
            _driver = GraphDatabase.driver(
                settings.NEO4J_URI,
                auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
            )
            # Verify connectivity immediately so misconfiguration is surfaced at startup.
            _driver.verify_connectivity()
            logger.info("Neo4j driver initialised (URI: %s)", settings.NEO4J_URI)
        except ServiceUnavailable as exc:
            _driver = None
            raise GraphUnavailableError(
                "Cannot connect to Neo4j — check NEO4J_URI/USER/PASSWORD"
            ) from exc
    return _driver


def close_driver() -> None:
    """Close the process-wide driver.  Safe to call if never initialised."""
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None
        logger.info("Neo4j driver closed")
