# common/keymgmt/json_manager.py
from __future__ import annotations
import base64
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Mapping

from nacl.signing import SigningKey
from common.keymgmt.base import KeyManager, UserRecord


class MemoryJsonKeyManager(KeyManager):
    """
    JSON file on disk. Thread-safe via a simple RLock; suitable for single-process FastAPI.
    """

    def __init__(self, json_path: Path):
        self._path = Path(json_path)
        self._lock = RLock()
        self._db: dict[str, dict] = {}
        if self._path.exists():
            self._db = json.loads(self._path.read_text())

    # ---------- internal helpers ----------

    def _save(self) -> None:
        # atomic-ish write
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._db, indent=2))
        tmp.replace(self._path)

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _to_record(self, raw: dict) -> UserRecord:
        return UserRecord(
            user_id=raw["user_id"],
            username=raw["username"],
            institution=raw["institution"],
            public_key=raw["public_key"],
            created=raw["created"],
            revoked=raw.get("revoked", False),
        )

    # ---------- interface implementation ----------

    def generate_and_register(
        self, *, username: str, institution: str
    ) -> tuple[UserRecord, str]:
        with self._lock:
            user_id = str(uuid.uuid4())

            # Generate Ed25519 keypair
            sk = SigningKey.generate()
            vk = sk.verify_key

            priv_b64 = base64.b64encode(sk.encode()).decode()
            pub_b64 = base64.b64encode(vk.encode()).decode()

            # Persist public key & metadata (never store private key)
            self._db[user_id] = {
                "username": username,
                "institution": institution,
                "user_id": user_id,
                "public_key": pub_b64,
                "created": self._now(),
                "revoked": False,
            }
            self._save()

            return self._to_record(self._db[user_id]), priv_b64

    def register_existing_public_key(
        self, *, username: str, institution: str, public_key_b64: str
    ) -> UserRecord:
        with self._lock:
            user_id = str(uuid.uuid4())
            self._db[user_id] = {
                "username": username,
                "institution": institution,
                "user_id": user_id,
                "public_key": public_key_b64.strip(),
                "created": self._now(),
                "revoked": False,
            }
            self._save()
            return self._to_record(self._db[user_id])

    def get_public_key_b64(self, user_id: str) -> str:
        with self._lock:
            if user_id not in self._db:
                raise KeyError(user_id)
            return self._db[user_id]["public_key"]

    def revoke(self, user_id: str) -> None:
        with self._lock:
            if user_id in self._db:
                self._db[user_id]["revoked"] = True
                self._save()

    def get_user(self, user_id: str) -> UserRecord:
        with self._lock:
            if user_id not in self._db:
                raise KeyError(user_id)
            return self._to_record(self._db[user_id])

    def list_users(self) -> Mapping[str, UserRecord]:
        with self._lock:
            return {uid: self._to_record(v) for uid, v in self._db.items()}
