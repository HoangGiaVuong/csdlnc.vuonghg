"""
AuthService — registration and authentication business logic (HLD §6.1, §5.1).

Owns the following auth business rules:
  - Hash the password with Django's make_password before storing.
  - Verify a supplied password with check_password against the stored hash.
  - Map GraphDuplicateUsernameError → ConflictError (409).
  - Map missing user or wrong password → AuthenticationError (401), always
    with the same generic message so username enumeration is impossible.
  - Return the userId for token issuance by the caller (API layer or seed).

No HTTP, no JWT, no Cypher here.  All persistence is delegated to
CredentialRepository.  make_password / check_password require only
SECRET_KEY + PASSWORD_HASHERS — no database.

SECURITY NOTE:
  make_password produces a salted PBKDF2-SHA256 hash by default (Django's
  PASSWORD_HASHERS default).  The plaintext password is NEVER stored, logged,
  or returned.  check_password performs a constant-time comparison against the
  stored hash.  The authenticate() method raises the same AuthenticationError
  whether the username is unknown or the password is wrong — this prevents
  user enumeration (HLD §5.1, §6.3).
"""

from __future__ import annotations

import logging

from django.contrib.auth.hashers import check_password, make_password

from graph.errors import GraphDuplicateUsernameError
from graph.repositories import CredentialRepository
from services.errors import AuthenticationError, ConflictError

logger = logging.getLogger(__name__)


class AuthService:
    """
    Public interface:
      register(username, password_hash_input) -> {userId, username}
      authenticate(username, password) -> {userId, username}
    """

    def __init__(
        self,
        credential_repo: CredentialRepository | None = None,
    ) -> None:
        self._credentials = credential_repo or CredentialRepository()

    # ------------------------------------------------------------------
    # register
    # ------------------------------------------------------------------

    def register(self, username: str, password: str) -> dict:
        """
        Create a new user account.

        Hashes the supplied password with Django's make_password (PBKDF2-SHA256
        with a random salt) before persisting.  The plaintext password is
        discarded after hashing — it is never stored, logged, or returned.

        Parameters
        ----------
        username : str  — validated login handle (uniqueness enforced by Neo4j C5)
        password : str  — plaintext password supplied by the caller; hashed here;
                          MUST NOT be passed to the repository or stored anywhere

        Returns
        -------
        dict with keys {userId: int, username: str}

        Raises
        ------
        ConflictError          if the username is already taken.
        GraphError subclasses  propagate unchanged for any other graph failure.
        """
        password_hash: str = make_password(password)
        # plaintext password is no longer needed after this line
        del password

        try:
            user_id: int = self._credentials.create_user_account(
                username=username,
                password_hash=password_hash,
            )
        except GraphDuplicateUsernameError as exc:
            raise ConflictError(
                f"Username '{username}' is already taken."
            ) from exc

        logger.info("Registered new account: userId=%d username=%s", user_id, username)
        return {"userId": user_id, "username": username}

    # ------------------------------------------------------------------
    # authenticate
    # ------------------------------------------------------------------

    def authenticate(self, username: str, password: str) -> dict:
        """
        Verify credentials and return the userId on success.

        Fetches the User node by username (index-backed via C5), then runs
        check_password against the stored hash.  On either failure (unknown
        username or wrong password) raises AuthenticationError with the SAME
        generic message — this is intentional to prevent user enumeration.

        Parameters
        ----------
        username : str  — login handle supplied by the client
        password : str  — plaintext password supplied by the client;
                          compared against hash only; never stored or logged

        Returns
        -------
        dict with keys {userId: int, username: str}

        Raises
        ------
        AuthenticationError    on unknown username or wrong password
                               (indistinguishable to the caller — HLD §5.1).
        GraphError subclasses  propagate unchanged for graph failures.
        """
        user_row = self._credentials.get_user_by_username(username)

        if user_row is None:
            # User not found — same path as wrong password to prevent enumeration.
            raise AuthenticationError("Invalid username or password.")

        stored_hash: str = user_row["passwordHash"]
        if not check_password(password, stored_hash):
            raise AuthenticationError("Invalid username or password.")

        return {
            "userId": user_row["userId"],
            "username": user_row["username"],
        }
