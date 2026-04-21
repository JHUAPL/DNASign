# tests/test_key_manager.py
from __future__ import annotations
import base64
import json
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import pytest
from nacl.signing import SigningKey

from common.keymgmt.base import KeyManager, UserRecord
from common.keymgmt.json_manager import MemoryJsonKeyManager
from common.keymgmt.factory import get_key_manager


# ---------- Helpers ----------


def _decode_priv_to_pub_b64(priv_b64: str) -> str:
    """Derive base64 verify key from base64 private key for Ed25519."""
    sk = SigningKey(base64.b64decode(priv_b64))
    vk = sk.verify_key
    return base64.b64encode(vk.encode()).decode()


# ---------- Contract / Interface Tests (against MemoryJsonKeyManager) ----------


def test_generate_and_register_returns_private_key_and_persists(
    new_manager: KeyManager, fresh_keys_json, keys_json_path: Path
):
    record, priv_b64 = new_manager.generate_and_register(
        username="Alice", institution="APL"
    )

    # contract: types and fields
    assert isinstance(record, UserRecord)
    assert record.user_id and isinstance(record.user_id, str)
    assert record.username == "Alice"
    assert record.institution == "APL"
    assert record.public_key and isinstance(record.public_key, str)
    assert record.created and isinstance(record.created, str)
    assert record.revoked is False

    # private key returned exactly once here; not stored
    assert isinstance(priv_b64, str) and len(priv_b64) > 0

    # verify the derived pub key matches stored pub key
    derived_pub_b64 = _decode_priv_to_pub_b64(priv_b64)
    assert derived_pub_b64 == record.public_key

    # persisted on disk
    assert keys_json_path.exists()
    content = keys_json_path.read_text()
    assert record.user_id in content

    # ensure private key material is NOT persisted
    assert priv_b64 not in content


def test_get_public_key_b64_and_get_user(new_manager: KeyManager, fresh_keys_json):
    record, priv_b64 = new_manager.generate_and_register(
        username="Bob", institution="APL"
    )

    b64 = new_manager.get_public_key_b64(record.user_id)
    assert b64 == record.public_key

    fetched = new_manager.get_user(record.user_id)
    assert fetched == record


def test_list_users_returns_snapshot(new_manager: KeyManager, fresh_keys_json):
    r1, _ = new_manager.generate_and_register(username="U1", institution="X")
    r2, _ = new_manager.generate_and_register(username="U2", institution="Y")

    users = new_manager.list_users()
    assert isinstance(users, dict)
    assert set(users.keys()) == {r1.user_id, r2.user_id}
    assert users[r1.user_id] == r1

    # mutate returned mapping shouldn't affect manager's internal state
    users.pop(r1.user_id)
    users2 = new_manager.list_users()
    assert r1.user_id in users2


def test_revoke_is_idempotent_and_persistent(
    new_manager: KeyManager, keys_json_path: Path, fresh_keys_json
):
    record, _ = new_manager.generate_and_register(username="Carol", institution="APL")
    new_manager.revoke(record.user_id)
    # second time is idempotent
    new_manager.revoke(record.user_id)

    fetched = new_manager.get_user(record.user_id)
    assert fetched.revoked is True

    # persisted to disk
    data = json.loads(keys_json_path.read_text())
    assert data[record.user_id]["revoked"] is True


def test_register_existing_public_key(new_manager: KeyManager, fresh_keys_json):
    # Generate a keypair externally and register only the public key
    sk = SigningKey.generate()
    vk_b64 = base64.b64encode(sk.verify_key.encode()).decode()

    rec = new_manager.register_existing_public_key(
        username="Dana", institution="ORG", public_key_b64="  " + vk_b64 + "\n"
    )
    assert rec.public_key == vk_b64  # stripped
    assert new_manager.get_public_key_b64(rec.user_id) == vk_b64


def test_unknown_user_errors(new_manager: KeyManager, fresh_keys_json):
    with pytest.raises(KeyError):
        new_manager.get_public_key_b64("does-not-exist")
    with pytest.raises(KeyError):
        new_manager.get_user("does-not-exist")


def test_persistence_across_instances(keys_json_path: Path, fresh_keys_json):
    km1 = MemoryJsonKeyManager(keys_json_path)
    r1, _ = km1.generate_and_register(username="Eve", institution="APL")
    km1.close()

    # New instance reading same file
    km2 = MemoryJsonKeyManager(keys_json_path)
    try:
        r2 = km2.get_user(r1.user_id)
        assert r2.user_id == r1.user_id
        assert r2.public_key == r1.public_key
    finally:
        km2.close()


def test_concurrent_generation_unique_ids(keys_json_path: Path, fresh_keys_json):
    km = MemoryJsonKeyManager(keys_json_path)
    try:
        N = 16
        results: list[tuple[str, str]] = []

        def worker(idx: int):
            rec, _ = km.generate_and_register(username=f"user{idx}", institution="APL")
            results.append((rec.user_id, rec.public_key))

        with ThreadPoolExecutor(max_workers=8) as ex:
            wait([ex.submit(worker, i) for i in range(N)])

        # All user_ids should be unique
        user_ids = [u for (u, _) in results]
        assert len(set(user_ids)) == N

        # Manager should list exactly N users
        listed = km.list_users()
        assert len(listed) == N
    finally:
        km.close()


# ---------- Factory wiring tests ----------


def test_factory_default_env(tmp_path: Path, env_isolated):
    """
    With only DATA_DIR set by env_isolated, factory should default to json_manager
    at <DATA_DIR>/keys.json.
    """
    from os import getenv

    data_dir = Path(getenv("DATA_DIR"))
    assert data_dir.exists()

    km = get_key_manager()
    try:
        rec, priv = km.generate_and_register(username="FactoryUser", institution="Z")
        # sanity: persisted where expected
        expected = data_dir / "keys.json"
        assert expected.exists()
        assert rec.user_id in expected.read_text()
    finally:
        km.close()


def test_factory_explicit_paths(tmp_path: Path, env_isolated):
    custom_dir = tmp_path / "custom"
    custom_dir.mkdir()
    custom_path = custom_dir / "custom_keys.json"

    km = get_key_manager(data_dir=custom_dir, keys_json_path=custom_path)
    try:
        rec, _ = km.generate_and_register(username="Pathy", institution="Org")
        assert custom_path.exists()
        assert rec.user_id in custom_path.read_text()
    finally:
        km.close()
