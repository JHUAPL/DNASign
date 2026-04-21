# conftest.py
from __future__ import annotations
import os
import typing as t
from pathlib import Path
import base64

import pytest
from fastapi.testclient import TestClient
from nacl.signing import SigningKey, VerifyKey

from common.keymgmt.factory import get_key_manager
from common.keymgmt.base import KeyManager, UserRecord
from common.keymgmt.json_manager import MemoryJsonKeyManager


# =============================================================================
# Project Directories & Environment
# =============================================================================
@pytest.fixture(scope="session")
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def data_dir(project_root: Path) -> Path:
    """
    Shared data directory used by the repository app and tests.
    Matches the default ./data layout in the repo.
    """
    d = project_root / "data"
    d.mkdir(parents=True, exist_ok=True)
    (d / "uploads").mkdir(parents=True, exist_ok=True)
    return d


@pytest.fixture(scope="session")
def sample_data_dir(data_dir: Path) -> Path:
    p = data_dir / "sample_data"
    p.mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture(scope="session")
def uploads_dir(data_dir: Path) -> Path:
    p = data_dir / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture(scope="session", autouse=True)
def env_for_app(data_dir: Path) -> None:
    """
    Ensure the repository app and factory read consistent paths.
    Must run before importing the FastAPI app.
    """
    os.environ.setdefault("DATA_DIR", str(data_dir))
    os.environ.setdefault("KEY_MANAGER", "json_manager")
    # Keep keys.json co-located with other repo data unless overridden
    os.environ.setdefault("KEYS_JSON_PATH", str(data_dir / "keys.json"))


# =============================================================================
# Pre-Test Cleanup (Preserve Allowed Inputs, Clear Test Artifacts)
# =============================================================================
ALLOWED_INPUT_FILES = {
    "SRA_mini.fastq.sig",
    "GCF_000001735.4_TAIR10.1_genomic_bad_format2.fna",
    "SRA_mini2.fastq.inline.sig.inline.sig",
    "GCF_000001735.4_TAIR10.1_genomic_bad_format1.fna",
    "SRA_mini_bad_format1.fastq",
    "SRA_mini2.fastq.inline.sig",
    "GCF_000001735.4_TAIR10.1_genomic.fna",
    "SRA_mini.fastq",
    "SRA_mini_bad_format2.fastq",
}


@pytest.fixture(scope="session", autouse=True)
def clean_dirs(sample_data_dir: Path, uploads_dir: Path) -> None:
    # Clean sample_data
    for f in sample_data_dir.iterdir():
        if f.is_file() and f.name not in ALLOWED_INPUT_FILES:
            f.unlink(missing_ok=True)
    # Clean uploads of prior tests
    if uploads_dir.exists():
        for f in uploads_dir.iterdir():
            if f.is_file() and f.name.startswith("mitm_"):
                f.unlink(missing_ok=True)


# =============================================================================
# Key Manager & Crypto Fixtures (All Keys via KeyManager)
# =============================================================================
@pytest.fixture(scope="session")
def keys_json_path(data_dir: Path) -> Path:
    return data_dir / "keys.json"


@pytest.fixture(scope="session")
def key_manager(keys_json_path: Path) -> t.Iterator[KeyManager]:
    """
    Session-scoped KeyManager so user records persist for tests that
    verify on-disk behavior. Uses env+factory (same as the app).
    """
    km = get_key_manager(keys_json_path=keys_json_path)
    try:
        yield km
    finally:
        km.close()


@pytest.fixture(scope="session")
def km_user(key_manager: KeyManager) -> dict[str, t.Any]:
    """
    Provision a canonical test user via the KeyManager (source of truth).
    Returns {record, private_key_b64}.
    """
    record, private_key_b64 = key_manager.generate_and_register(
        username="pytest-user",
        institution="pytest-org",
    )
    return {"record": record, "private_key_b64": private_key_b64}


@pytest.fixture(scope="session")
def user_record(km_user: dict) -> UserRecord:
    return t.cast(UserRecord, km_user["record"])


@pytest.fixture(scope="session")
def private_key_b64(km_user: dict) -> str:
    return t.cast(str, km_user["private_key_b64"])


@pytest.fixture(scope="session")
def verify_key_b64(user_record: UserRecord) -> str:
    return user_record.public_key


@pytest.fixture(scope="session")
def nacl_signing_key(private_key_b64: str) -> SigningKey:
    """
    Backward-compatible fixture: derive SigningKey from manager-issued private key.
    """
    return SigningKey(base64.b64decode(private_key_b64))


@pytest.fixture(scope="session")
def nacl_verify_key(verify_key_b64: str) -> VerifyKey:
    """
    Backward-compatible fixture: derive VerifyKey from manager-issued public key.
    """
    return VerifyKey(base64.b64decode(verify_key_b64))


@pytest.fixture()
def fresh_keys_json(keys_json_path: Path):
    """
    Ensure keys.json starts empty for a test (used by key-manager unit tests).
    Not removed after the test so persistence checks can read it.
    """
    if keys_json_path.exists():
        keys_json_path.unlink()
    yield
    # Do not delete after test; persistence tests rely on it.


@pytest.fixture()
def env_isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """
    Isolate environment variables for factory.get_key_manager during a test.

    - Sets DATA_DIR to a temporary directory
    - Removes KEY_MANAGER / KEYS_JSON_PATH unless explicitly set in the test
    """
    tmp_data = tmp_path / "env_data"
    tmp_data.mkdir()

    monkeypatch.setenv("DATA_DIR", str(tmp_data))
    monkeypatch.delenv("KEY_MANAGER", raising=False)
    monkeypatch.delenv("KEYS_JSON_PATH", raising=False)

    yield


@pytest.fixture()
def new_manager(
    keys_json_path: Path, fresh_keys_json
) -> t.Iterator[MemoryJsonKeyManager]:
    """
    Fresh MemoryJsonKeyManager instance per test, with an empty keys.json
    (thanks to fresh_keys_json). Ensures test isolation.
    """
    km = MemoryJsonKeyManager(keys_json_path)
    try:
        yield km
    finally:
        km.close()


# =============================================================================
# FastAPI Test Client (Import After Env Is Set)
# =============================================================================
@pytest.fixture(scope="session")
def client(env_for_app: None) -> TestClient:
    # Import the app lazily so it picks up env set above
    from repository.backend.backend import app

    return TestClient(app)


# =============================================================================
# MITM URL Fixtures
# =============================================================================
@pytest.fixture
def ingress_upload_url() -> str:
    return "http://localhost:8000/upload"


@pytest.fixture
def egress_base_url() -> dict[str, str]:
    return {
        "register": "http://localhost:8000/register",
        "upload": "http://localhost:8000/upload",
        "download": "http://localhost:8000/download",
    }


# =============================================================================
# Pytest CLI Option & Markers for MITM Modes
# =============================================================================
def pytest_addoption(parser):
    parser.addoption(
        "--mode",
        action="store",
        default=os.getenv("MODE", "none"),
        choices=["none", "ingress", "egress"],
        help="Which MITM mode to run tests for",
    )


def pytest_configure(config):
    # register markers so they’re known
    config.addinivalue_line("markers", "ingress: ingress-only tests")
    config.addinivalue_line("markers", "egress: egress-only tests")


def pytest_collection_modifyitems(config, items):
    mode = config.getoption("mode")
    skip = pytest.mark.skip(reason=f"skipped in {mode!r} mode")
    for item in items:
        if item.get_closest_marker("ingress") and mode != "ingress":
            item.add_marker(skip)
        elif item.get_closest_marker("egress") and mode != "egress":
            item.add_marker(skip)
