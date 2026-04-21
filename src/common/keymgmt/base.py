# common/keymgmt/base.py
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class UserRecord:
    user_id: str
    username: str
    institution: str
    public_key: str  # base64-encoded verify key
    created: str  # ISO8601 (UTC)
    revoked: bool


class KeyManager(ABC):
    """
    Minimal interface for pluggable key management.
    Implementations are responsible for persistence and concurrency.
    """

    # --- Creation / Registration ---

    @abstractmethod
    def generate_and_register(
        self, *, username: str, institution: str
    ) -> tuple[UserRecord, str]:
        """
        Create a new user with a fresh Ed25519 keypair.
        Persist the public key; return (UserRecord, private_key_b64) to caller.
        """
        raise NotImplementedError

    @abstractmethod
    def register_existing_public_key(
        self, *, username: str, institution: str, public_key_b64: str
    ) -> UserRecord:
        """
        Register a user with a caller-provided base64-encoded verify key.
        No private key is returned or stored.
        """
        raise NotImplementedError

    # --- Lookup / Lifecycle ---

    @abstractmethod
    def get_public_key_b64(self, user_id: str) -> str:
        """Return the base64-encoded verify key for the given user_id, or raise KeyError."""
        raise NotImplementedError

    @abstractmethod
    def revoke(self, user_id: str) -> None:
        """Mark a user as revoked (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def get_user(self, user_id: str) -> UserRecord:
        """Fetch a full user record, or raise KeyError."""
        raise NotImplementedError

    @abstractmethod
    def list_users(self) -> Mapping[str, UserRecord]:
        """Return a mapping of user_id -> UserRecord (read-only snapshot)."""
        raise NotImplementedError

    # --- Optional cleanup ---

    def close(self) -> None:
        """Optional cleanup for implementations that hold resources."""
        return
