"""
AuthService — passwordless username-only auth business logic (HLD §5.1, §6.1).

Owns the following auth business rules:
  - Validate the username per HLD §5.1 rule (trim; non-empty; 1–64 chars;
    charset [A-Za-z0-9._-]).  Failure → ServiceValidationError (→ 400).
  - Call UserIdentityRepository.get_or_create_by_username — idempotent,
    returns userId.  Unknown username is auto-provisioned, not rejected.
  - Return userId and username for token issuance by the API layer.

No HTTP, no JWT, no Cypher, no password, no hashing, no credential check here.
All persistence is delegated to UserIdentityRepository.

SECURITY CAVEAT (HLD §5.1, NFR-6, dev/demo ONLY):
  Passwordless login performs NO authentication of identity.  Any well-formed
  username is accepted and immediately provisioned/matched.  MUST NOT be
  deployed to production, staging, or any publicly accessible environment.
"""

from __future__ import annotations

import logging
import re

from graph.repositories import UserIdentityRepository
from services.errors import ServiceValidationError

logger = logging.getLogger(__name__)

# HLD §5.1 username validation rule
_USERNAME_MAX_LEN = 64
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


class AuthService:
    """
    Public interface:
      login(username) -> {userId, username}
      register(username) -> {userId, username}  (alias of login)
    """

    def __init__(
        self,
        user_identity_repo: UserIdentityRepository | None = None,
    ) -> None:
        self._identity = user_identity_repo or UserIdentityRepository()

    # ------------------------------------------------------------------
    # login — passwordless username-only (HLD §5.1)
    # ------------------------------------------------------------------

    def login(self, username: str) -> dict:
        """
        Passwordless username-only login.

        Validates the username per HLD §5.1, then calls the Graph Service
        get-or-create-by-username.  An unknown username is auto-provisioned;
        an existing username simply matches its node — both return the same
        response shape.

        Parameters
        ----------
        username : str  — raw username from the request (may need trimming)

        Returns
        -------
        dict with keys {userId: int, username: str}

        Raises
        ------
        ServiceValidationError  if the username is missing, blank, too long,
                                or contains disallowed characters (→ 400).
        GraphError subclasses   propagate unchanged for graph failures (→ 500).

        SECURITY NOTE (HLD §5.1, NFR-6): no credential is checked.  Any
        well-formed username is accepted.  Dev/demo only.
        """
        username = self._validate_username(username)

        result = self._identity.get_or_create_by_username(username)

        if result["created"]:
            logger.info(
                "AuthService.login: new user provisioned — userId=%d username=%s",
                result["userId"],
                result["username"],
            )
        else:
            logger.info(
                "AuthService.login: existing user matched — userId=%d username=%s",
                result["userId"],
                result["username"],
            )

        return {
            "userId": result["userId"],
            "username": result["username"],
        }

    # ------------------------------------------------------------------
    # register — alias of login (HLD §5.1, compatibility no-op)
    # ------------------------------------------------------------------

    def register(self, username: str) -> dict:
        """
        Compatibility alias of login.

        POST /api/v1/auth/register/ is retained only as a behavioural alias
        of login — identical behaviour, identical request/response (HLD §5.1).
        There is no distinct registration flow; first username-only login
        implicitly establishes the account.

        Parameters
        ----------
        username : str  — raw username from the request

        Returns
        -------
        dict with keys {userId: int, username: str}

        Raises
        ------
        ServiceValidationError  for invalid usernames.
        GraphError subclasses   for graph failures.
        """
        return self.login(username)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_username(username: str) -> str:
        """
        Validate and coerce the username per HLD §5.1 rule.

        1. Trim surrounding whitespace.
        2. After trim: must be non-empty.
        3. Length must be 1–64 characters.
        4. Charset: ^[A-Za-z0-9._-]+$

        Returns the trimmed username on success.
        Raises ServiceValidationError on any violation.
        """
        if not isinstance(username, str):
            raise ServiceValidationError(
                "username: must be a non-empty string."
            )

        trimmed = username.strip()

        if not trimmed:
            raise ServiceValidationError(
                "username: must not be blank after trimming whitespace."
            )

        if len(trimmed) > _USERNAME_MAX_LEN:
            raise ServiceValidationError(
                f"username: must be at most {_USERNAME_MAX_LEN} characters."
            )

        if not _USERNAME_PATTERN.match(trimmed):
            raise ServiceValidationError(
                "username: only alphanumerics, dots, underscores, and hyphens are allowed "
                "(^[A-Za-z0-9._-]+$)."
            )

        return trimmed
