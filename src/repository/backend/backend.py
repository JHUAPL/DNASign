# repository/backend/backend.py

import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, UploadFile, File, Form, status, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from repository.verifiers.simple_verify import verify_genomic_file_inline
from common.keymgmt.factory import get_key_manager

# -----------------------------------------------------------------------------
# Constants and Directories
# -----------------------------------------------------------------------------
BASE_DIR = Path(os.getenv("DATA_DIR", "./data"))
UPLOAD_DIR = BASE_DIR / "uploads"
KEY_REG_PATH = BASE_DIR / "keys.json"  # default location for MemoryJsonKeyManager

BASE_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Genomic Repository")

# -----------------------------------------------------------------------------
# Key Manager initialization (pluggable)
# -----------------------------------------------------------------------------
key_manager = get_key_manager(data_dir=BASE_DIR, keys_json_path=KEY_REG_PATH)

# -----------------------------------------------------------------------------
# Data Models
# -----------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    username: str
    institution: str


class RegisterResponse(BaseModel):
    user_id: str
    public_key: str
    private_key: str
    message: str


class UploadSequenceResponse(BaseModel):
    message: str
    sequence_file_name: str


class SignatureVerificationResponse(BaseModel):
    is_fully_valid: bool
    total: Optional[int] = None
    verified: Optional[int] = None
    failed: Optional[int] = None


# -----------------------------------------------------------------------------
# Helper Functions
# -----------------------------------------------------------------------------


def get_verification_key_for_user(user_id: str) -> str:
    try:
        return key_manager.get_public_key_b64(user_id)
    except KeyError:
        raise HTTPException(status_code=400, detail="Unknown user ID")


# -----------------------------------------------------------------------------
# Routes
# -----------------------------------------------------------------------------


@app.post("/register", response_model=RegisterResponse)
def register_user(req: RegisterRequest) -> RegisterResponse:
    # Delegate generation & persistence to the key manager
    record, private_key_b64 = key_manager.generate_and_register(
        username=req.username,
        institution=req.institution,
    )
    return RegisterResponse(
        user_id=record.user_id,
        public_key=record.public_key,
        private_key=private_key_b64,
        message="Store this private key securely. It will not be shown again.",
    )


@app.post("/upload", response_model=UploadSequenceResponse)
def upload_sequence(
    user_id: str = Form(...),
    sequence_file: UploadFile = File(...),
) -> UploadSequenceResponse:
    # Validate user
    _ = get_verification_key_for_user(user_id)

    # Ensure file read-pointer is at start
    sequence_file.file.seek(0)

    # Write uploaded file to disk
    destination = UPLOAD_DIR / sequence_file.filename
    with open(destination, "wb") as out_file:
        shutil.copyfileobj(sequence_file.file, out_file)

    return UploadSequenceResponse(
        message="File successfully uploaded",
        sequence_file_name=sequence_file.filename,
    )


@app.post("/verify", response_model=SignatureVerificationResponse)
def verify_data_with_signature(
    user_id: str = Form(...),
    sequence_file: UploadFile = File(...),
) -> SignatureVerificationResponse:
    verification_key = get_verification_key_for_user(user_id)

    with tempfile.TemporaryDirectory() as tmpdir:
        temp_seq_path = Path(tmpdir) / sequence_file.filename
        with open(temp_seq_path, "wb") as f:
            shutil.copyfileobj(sequence_file.file, f)

        total, verified, failed = verify_genomic_file_inline(
            temp_seq_path, verification_key
        )
        return SignatureVerificationResponse(
            is_fully_valid=(failed == 0),
            total=total,
            verified=verified,
            failed=failed,
        )


@app.get("/download", response_class=FileResponse)
def download_signed_data(
    user_id: str,
    sequence_file_name: str,
    allow_unverified: bool = Query(
        False, description="Allow download even if signatures fail"
    ),
):
    file_path = UPLOAD_DIR / sequence_file_name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    verification_key = get_verification_key_for_user(user_id)
    total, verified, failed = verify_genomic_file_inline(file_path, verification_key)

    integrity_status = "passed" if verified == total else "failed"

    if verified != total and not allow_unverified:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"File integrity check failed: {verified}/{total} signatures correct",
        )

    return FileResponse(
        path=file_path,
        filename=sequence_file_name,
        headers={
            "Content-Disposition": f"attachment; filename={sequence_file_name}",
            "X-Integrity-Status": integrity_status,
        },
    )
