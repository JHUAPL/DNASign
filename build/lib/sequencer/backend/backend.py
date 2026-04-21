import base64

from fastapi import FastAPI, APIRouter, UploadFile, File, Form, Request, HTTPException
from fastapi.responses import FileResponse
from nacl.signing import SigningKey
from pathlib import Path
import shutil
import uuid

from sequencer.signers.simple_sign import sign_genomic_file_inline

UPLOAD_DIR = Path("uploads")
SIGNED_DIR = Path("signed")
UPLOAD_DIR.mkdir(exist_ok=True)
SIGNED_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Genomic Sequencer")


@app.post("/sign", response_class=FileResponse)
def sign_fastq(
    request: Request,
    private_key: UploadFile = File(...),
    fastq_file: UploadFile = File(...),
    granularity: int = Form(1),
    single_signature: bool = Form(False)
):
    fastq_path = UPLOAD_DIR / fastq_file.filename
    with open(fastq_path, "wb") as f:
        shutil.copyfileobj(fastq_file.file, f)

    try:
        key_bytes = base64.b64decode(private_key.file.read())
        signing_key = SigningKey(key_bytes)
    except Exception as e:
        raise HTTPException(status_code=400, detail="Invalid private key")

    signed_filename = f"{uuid.uuid4().hex}.inline.signed.fastq"
    signed_path = SIGNED_DIR / signed_filename

    try:
        sign_genomic_file_inline(
            input_file=fastq_path,
            private_key=signing_key,
            output_file=signed_path,
            granularity=granularity,
            single_signature=single_signature
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Signing failed: {e}")

    return FileResponse(
        path=signed_path,
        filename=signed_filename,
        media_type="application/octet-stream"
    )