from pathlib import Path

import requests

from sequencer.signers import sign_genomic_file_inline


def test_upload_is_scrambled_through_mitm(sample_data_dir, tmp_path):
    """
    Sends a signed FASTQ file through the mitmproxy to /upload.
    Asserts that the uploaded content is replaced with "scrambled".
    """
    # Step 1: Register user via live repo service
    register_resp = requests.post(
        "http://localhost:8000/register",
        json={"username": "Alice", "institution": "APL"},
    )
    assert register_resp.status_code == 200
    user_info = register_resp.json()
    user_id = user_info["user_id"]
    private_key = user_info["private_key"]

    # Step 2: Sign a file
    input_file = sample_data_dir / "SRA_mini.fastq"
    signed_file = tmp_path / "SRA_mini.fastq.sig"
    sign_genomic_file_inline(input_file, private_key, signed_file)

    # Step 3: Upload through MITM (proxy listens on port 8081)
    with open(signed_file, "rb") as f:
        files = {"sequence_file": (signed_file.name, f, "application/octet-stream")}
        data = {"user_id": user_id}
        upload_resp = requests.post(
            "http://localhost:8081/upload", data=data, files=files
        )

    assert upload_resp.status_code == 200
    uploaded_name = upload_resp.json()["sequence_file_name"]
    uploaded_path = Path("data/uploads") / uploaded_name

    assert uploaded_path.exists(), f"File not found: {uploaded_path}"

    # Step 4: Check file contents on disk
    assert uploaded_path.exists()
    with open(uploaded_path, "rb") as f:
        content = f.read()

    assert content == b"scrambled", (
        "Expected content to be 'scrambled' by the MITM proxy"
    )
