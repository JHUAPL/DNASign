import os
from typing import Optional

import pytest
from fastapi.testclient import TestClient
from requests import Response

from sequencer.signers import sign_genomic_file_inline
from repository.backend.backend import (
    app,
    RegisterResponse,
    SignatureVerificationResponse,
    UploadSequenceResponse,
    UPLOAD_DIR,
)
from tests.utils import is_keypair_valid, is_valid_uuid4

client = TestClient(app)

# Store the full registered user info (including private key)
registered_user: Optional[RegisterResponse] = None


@pytest.fixture(scope="module", autouse=True)
def setup():
    """
    Automatically registers a test user before all tests in the module.
    """
    global registered_user
    _, model = register()
    registered_user = model


# ////////// ENDPOINT TESTS //////////


def register() -> tuple[Response, RegisterResponse]:
    """
    Helper function to register a user.
    """
    response = client.post("/register", json={"username": "Bob", "institution": "APL"})
    model = RegisterResponse(**response.json())
    return response, model


def get_registered_user_private_key() -> str:
    """
    Returns the private key of the registered user for signing.
    """
    if not registered_user:
        raise RuntimeError("Registered user not initialized")
    return registered_user.private_key


def send_data_files_request(
    route: str,
    sequence_file_path: str,
    signature_file_path: Optional[str] = None,
    user_id_override: Optional[str] = None,
) -> Response:
    """
    Sends sequence (and optional signature) file to a given route.
    Can override user_id for negative test cases.
    """
    user_id = user_id_override or (registered_user.user_id if registered_user else None)
    if not user_id:
        raise ValueError("User ID must be set")

    files = {}
    sequence_name = os.path.basename(sequence_file_path)

    if signature_file_path:
        signature_name = os.path.basename(signature_file_path)
        with (
            open(sequence_file_path, "rb") as seq_file,
            open(signature_file_path, "rb") as sig_file,
        ):
            files = {
                "sequence_file": (sequence_name, seq_file, "application/octet-stream"),
                "signature_file": (
                    signature_name,
                    sig_file,
                    "application/octet-stream",
                ),
            }
            return client.post(route, data={"user_id": user_id}, files=files)

    with open(sequence_file_path, "rb") as seq_file:
        files["sequence_file"] = (sequence_name, seq_file, "application/octet-stream")
        return client.post(route, data={"user_id": user_id}, files=files)


def test_register_user():
    """
    Validates that a user can be registered and receives a valid keypair and UUID.
    """
    response, model = register()

    assert response.status_code == 200
    assert is_valid_uuid4(model.user_id)
    assert is_keypair_valid(model.private_key, model.public_key)
    assert "securely" in model.message


def test_upload(sample_data_dir):
    """
    Uploads a FASTQ file with inline signatures and confirms upload success.
    """
    path = sample_data_dir / "SRA_mini2.fastq.inline.sig"
    response = send_data_files_request("/upload", str(path))
    model = UploadSequenceResponse(**response.json())

    assert response.status_code == 200
    assert (UPLOAD_DIR / model.sequence_file_name).exists()
    assert "successfully" in model.message


def test_verify_sequence_with_inline_signatures(sample_data_dir):
    """
    Verifies a FASTQ file with inline signatures.
    Should return partial validity since the sample file is mostly invalid.
    """
    path = sample_data_dir / "SRA_mini2.fastq.inline.sig"
    response = send_data_files_request("/verify", str(path))
    model = SignatureVerificationResponse(**response.json())

    assert response.status_code == 200
    assert not model.is_fully_valid
    assert model.failed == 25
    assert not model.verified


def test_upload_and_download_sequence(sample_data_dir, tmp_path):
    """
    Signs a raw FASTQ file using the registered user's private key,
    uploads it, and verifies successful download of the exact content.
    """
    # Paths for the unsigned and signed versions
    input_file = sample_data_dir / "SRA_mini.fastq"
    signed_file = tmp_path / "SRA_mini.fastq.sig"
    signed_file_name = signed_file.name

    # Sign the file using registered user's private key
    signing_key = get_registered_user_private_key()
    sign_genomic_file_inline(input_file, signing_key, signed_file)

    # Upload the signed file
    upload_response = send_data_files_request("/upload", str(signed_file))
    assert upload_response.status_code == 200

    # Download the same file
    download_response = client.get(
        "/download",
        params={
            "user_id": registered_user.user_id,
            "sequence_file_name": signed_file_name,
        },
    )

    # Expect success since signature is valid
    assert download_response.status_code == 200

    # Check that downloaded content matches what was signed and uploaded
    with open(signed_file, "rb") as f:
        original = f.read()

    assert download_response.content == original

    # Download a different file not signed by same user
    download_response = client.get(
        "/download",
        params={
            "user_id": registered_user.user_id,
            "sequence_file_name": "SRA_mini2.fastq.inline.sig",
        },
    )

    # Expect failure since signature is invalid
    assert download_response.status_code == 422


def test_verify_invalid_user(sample_data_dir):
    """
    Attempts to verify a file using a bogus user ID.
    Should return HTTP 400 error.
    """
    path = sample_data_dir / "SRA_mini2.fastq.inline.sig"
    fake_user_id = "123e4567-e89b-12d3-a456-426614174000"  # not in registry

    response = send_data_files_request(
        "/verify", str(path), user_id_override=fake_user_id
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown user ID"
