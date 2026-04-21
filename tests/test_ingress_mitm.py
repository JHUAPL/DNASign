# tests/test_ingress_mitm.py
import pytest
import requests
from pathlib import Path
from sequencer.signers import sign_genomic_file_inline


@pytest.mark.ingress
def test_ingress_scramble(sample_data_dir, data_dir, tmp_path, ingress_upload_url):
    # Register
    reg = requests.post(
        f"{ingress_upload_url.replace('/upload', '/register')}",
        json={"username": "Alice", "institution": "APL"},
    )
    reg.raise_for_status()
    uid, pkey = reg.json()["user_id"], reg.json()["private_key"]

    # Sign
    src = sample_data_dir / "SRA_mini.fastq"
    sig = tmp_path / "signed.fastq.sig"
    sign_genomic_file_inline(src, pkey, sig)

    # Upload via MITM
    with sig.open("rb") as f:
        resp = requests.post(
            ingress_upload_url,
            data={"user_id": uid},
            files={"sequence_file": (sig.name, f)},
        )
    resp.raise_for_status()

    # Verify scramble
    stored = Path(data_dir) / "uploads" / resp.json()["sequence_file_name"]
    assert stored.read_bytes() != src.read_bytes()
    # assert stored.read_bytes() == b"scrambled"
