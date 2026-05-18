"""
This module is no longer used.

Previously it held ensure_neo4j_user_node() which bridged the old
Django-ORM registration path to Neo4j.  The Neo4j-only, passwordless
re-architecture (HLD §2.7, §5, §6.1) replaces this with
UserIdentityRepository in graph/repositories.py and AuthService in
services/auth.py.

This file is retained only so that any stale import produces a clear
ImportError with a meaningful message rather than a silent failure.
"""

raise ImportError(
    "api.graph_helpers is deprecated and must not be imported. "
    "Use graph.repositories.UserIdentityRepository and services.auth.AuthService instead."
)
