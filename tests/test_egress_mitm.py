# tests/test_egress_mitm.py
import pytest
import requests
from pathlib import Path
from sequencer.signers import sign_genomic_file_inline


@pytest.mark.egress
def test_egress_corrupt(sample_data_dir, data_dir, tmp_path, egress_base_url):
    # Register & upload direct
    reg = requests.post(
        egress_base_url["register"], json={"username": "Alice", "institution": "APL"}
    )
    reg.raise_for_status()
    uid, pkey = reg.json()["user_id"], reg.json()["private_key"]

    src = sample_data_dir / "SRA_mini.fastq"
    sig = tmp_path / "signed.fastq.sig"
    sign_genomic_file_inline(src, pkey, sig)

    with sig.open("rb") as f:
        upl = requests.post(
            egress_base_url["upload"],
            data={"user_id": uid},
            files={"sequence_file": (sig.name, f)},
        )
    upl.raise_for_status()
    name = upl.json()["sequence_file_name"]
    clean = (Path(data_dir) / "uploads" / name).read_bytes()

    # Download via MITM
    dl = requests.get(
        egress_base_url["download"], params={"user_id": uid, "sequence_file_name": name}
    )
    dl.raise_for_status()
    # banner = b"*** CORRUPTED BY MITM EGRESS ***\n"
    tam = dl.content
    assert tam != clean
    # assert tam.startswith(banner)
    # assert tam[len(banner):] == clean
