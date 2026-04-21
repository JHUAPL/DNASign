#! /home/administrator/Desktop/dnasign/.venv/bin/python

import os
import base64
from pathlib import Path
from typing import Tuple, List

from nacl.signing import VerifyKey
from nacl.exceptions import BadSignatureError

from common.utils import load_key
from repository.verifiers.verify_file_formats import get_file_format


def verify_sequence_signature(
    sequence: bytes, signature_b64: str, verify_key: VerifyKey
) -> bool:
    """
    Verifies a base64-encoded Ed25519 signature against a byte sequence.
    """
    try:
        signature_bytes = base64.b64decode(signature_b64)
        verify_key.verify(sequence, signature_bytes)
        return True
    except (BadSignatureError, ValueError):
        return False


def extract_signature_from_header(header: str) -> str:
    """
    Extracts a base64-encoded Ed25519 signature from a sequence header.
    """
    parts = header.strip().split("sig=ed25519:")
    if len(parts) == 2:
        return parts[1].strip()
    return ""


def verify_fastq_inline(
    input_file: str | Path, public_key: str | Path
) -> Tuple[int, int, int]:
    """
    Verifies inline Ed25519 signatures in FASTQ headers across arbitrary granularity.
    Only headers with signatures are used for verification of grouped sequences.
    """
    if not os.path.isfile(input_file):
        raise FileNotFoundError(f"File not found: {input_file}")

    verify_key = load_key(public_key, VerifyKey)

    total = 0  # Total signed groups
    verified = 0
    failed = 0

    try:
        with open(input_file, "r", encoding="utf-8") as infile:
            record_group = []  # List of (header, seq, plus, qual)
            sequence_accumulator = []
            header_with_signature = None
            current_signature = ""

            while True:
                lines = [infile.readline() for _ in range(4)]
                if not lines[0]:
                    break  # EOF
                if any(line == "" for line in lines):
                    raise ValueError("Incomplete FASTQ record encountered.")

                header, seq, plus, qual = [line.strip() for line in lines]

                if header.startswith("@") and "sig=ed25519:" in header:
                    # New signature found, verify previous group (if any)
                    if header_with_signature:
                        total += 1
                        full_seq = "".join(sequence_accumulator).encode()
                        if verify_sequence_signature(
                            full_seq, current_signature, verify_key
                        ):
                            verified += 1
                        else:
                            print(
                                f"Invalid signature at group starting with: {header_with_signature}"
                            )
                            failed += 1

                        sequence_accumulator.clear()
                        record_group.clear()

                    header_with_signature = header
                    current_signature = extract_signature_from_header(header)

                sequence_accumulator.append(seq)
                record_group.append((header, seq, plus, qual))

            # Final group
            if header_with_signature and sequence_accumulator:
                total += 1
                full_seq = "".join(sequence_accumulator).encode()
                if verify_sequence_signature(full_seq, current_signature, verify_key):
                    verified += 1
                else:
                    print(
                        f"Invalid signature at group starting with: {header_with_signature}"
                    )
                    failed += 1

    except (OSError, ValueError) as e:
        raise RuntimeError(f"Error processing FASTQ file: {e}") from e

    print("[+] Verification Summary:")
    print(f"\tTotal Signed Groups:\t{total}")
    print(f"\tVerified:\t{verified}")
    print(f"\tFailed/Invalid:\t{failed}")

    return total, verified, failed


def verify_fasta_inline(
    input_file: str | Path, public_key: str | Path
) -> Tuple[int, int, int]:
    """
    Verifies inline Ed25519 signatures in FASTA headers across arbitrary granularity.
    Only headers with signatures are used for grouped verification.
    """
    if not os.path.isfile(input_file):
        raise FileNotFoundError(f"File not found: {input_file}")

    verify_key = load_key(public_key, VerifyKey)

    total = 0  # Total signed groups
    verified = 0
    failed = 0

    try:
        with open(input_file, "r", encoding="utf-8") as infile:
            sequence_accumulator: List[str] = []
            current_signature = ""
            header_with_signature = None

            for line in infile:
                if line.startswith(">"):
                    if "sig=ed25519:" in line:
                        # Found new signature: verify previous group
                        if header_with_signature:
                            total += 1
                            full_seq = "".join(sequence_accumulator).encode()
                            if verify_sequence_signature(
                                full_seq, current_signature, verify_key
                            ):
                                verified += 1
                            else:
                                print(
                                    f"Invalid signature at group starting with: {header_with_signature}"
                                )
                                failed += 1

                        header_with_signature = line.strip()
                        current_signature = extract_signature_from_header(
                            header_with_signature
                        )
                        sequence_accumulator.clear()
                    continue

                if line.strip():
                    sequence_accumulator.append(line.strip())

            # Final group
            if header_with_signature and sequence_accumulator:
                total += 1
                full_seq = "".join(sequence_accumulator).encode()
                if verify_sequence_signature(full_seq, current_signature, verify_key):
                    verified += 1
                else:
                    print(f"Invalid signature at final group: {header_with_signature}")
                    failed += 1

    except (OSError, ValueError) as e:
        raise RuntimeError(f"Error processing FASTA file: {e}") from e

    print("[+] Verification Summary:")
    print(f"\tTotal Signed Groups:\t{total}")
    print(f"\tVerified:\t{verified}")
    print(f"\tFailed/Invalid:\t{failed}")

    return total, verified, failed


def verify_genomic_data_file_inline(
    input_file: str | Path, public_key: str | Path
) -> Tuple[int, int, int]:
    """
    Detects the format of the genomic file and verifies inline Ed25519 signatures accordingly.
    Supports FASTA and FASTQ.

    Returns:
        Tuple of (total records, verified count, failed count)

    Raises:
        FileNotFoundError: if the input file does not exist
        ValueError: if the file format is not recognized or supported
        RuntimeError: for I/O or parsing failures
    """
    if not os.path.isfile(input_file):
        raise FileNotFoundError(f"File not found: {input_file}")

    file_format = get_file_format(input_file)
    if file_format == "fastq":
        return verify_fastq_inline(input_file, public_key)
    elif file_format == "fasta":
        return verify_fasta_inline(input_file, public_key)
    else:
        raise ValueError(
            "Unsupported or unrecognized file format (expected FASTA or FASTQ)"
        )
