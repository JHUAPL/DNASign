#! /home/administrator/Desktop/dnasign/.venv/bin/python

import os
import base64
from pathlib import Path
from typing import Tuple, List

# === added for OTEL metrics ===
import time
import tracemalloc
from common.otel_setup import tracer, logger
# ==============================

from nacl.signing import VerifyKey
from nacl.exceptions import BadSignatureError

from common.utils import load_key
from common.verify_file_formats import get_file_format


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
        with open(input_file, "r") as infile:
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
        with open(input_file, "r") as infile:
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


def verify_genomic_file_inline(
    input_file: str | Path, public_key: str | Path
) -> Tuple[int, int, int]:
    """Verify inline signatures for FASTA/FASTQ using the simpler reference verifier.

    Detects file format, verifies groups, and emits OTEL spans and logs with values
    rounded to four decimal places for consistency.
    """
    if not os.path.isfile(input_file):
        raise FileNotFoundError(f"File not found: {input_file}")

    file_format = get_file_format(input_file)

    # Metrics preamble
    file_size_mb = os.path.getsize(input_file) / (1024 * 1024)
    tracemalloc.start()
    t0 = time.perf_counter()

    with tracer.start_as_current_span("simple_verify_genomic_data_file_inline") as span:
        if file_format == "fastq":
            total, verified, failed = verify_fastq_inline(input_file, public_key)
        elif file_format == "fasta":
            total, verified, failed = verify_fasta_inline(input_file, public_key)
        else:
            _, _peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            raise ValueError(
                "Unsupported or unrecognized file format (expected FASTA or FASTQ)"
            )

        # Finalize metrics
        elapsed = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        peak_mb = peak / (1024 * 1024)

        # Round once to 4 decimals; reuse for spans and logs
        elapsed_4 = round(elapsed, 4)
        file_size_mb_4 = round(file_size_mb, 4)
        peak_mb_4 = round(peak_mb, 4)

        # Spans
        span.set_attribute("file_size_mb", file_size_mb_4)
        span.set_attribute("groups_total", int(total))
        span.set_attribute("groups_verified", int(verified))
        span.set_attribute("groups_failed", int(failed))
        span.set_attribute("peak_mem_mb", peak_mb_4)
        span.set_attribute("elapsed_sec", elapsed_4)

        # Logs
        logger.info(
            f"[SIMPLE_VERIFY] file={os.path.basename(input_file)} size={file_size_mb_4:.4f}MB "
            f"groups={total} ok={verified} fail={failed} "
            f"time={elapsed_4:.4f}s peak_mem={peak_mb_4:.4f}MB"
        )

    return total, verified, failed
