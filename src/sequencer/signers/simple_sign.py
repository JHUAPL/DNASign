"""
DNA Signature Inserter: FASTA and FASTQ Inline Signing

This module provides functionality to sign genomic sequence files (FASTA or FASTQ)
by inserting digital signatures inline — directly into the headers.

Each signature cryptographically binds a sequence (or group of sequences) to the
signing key, making tampering detectable. You can choose to:
- Sign every sequence (high precision, large file size)
- Sign the entire file once (low precision, small file size)
- Sign every Nth sequence (something in between)

This is useful for:
- Data integrity verification
- Tamper detection across sequence pipelines
- Lightweight provenance tagging for genomic data

Usage:
    sign_genomic_data_file_inline(
        input_file="my_sequences.fasta",
        private_key="my_private.key",
        granularity=5,              # Sign every 5 records together
        single_signature=False      # Or set to True to sign the full file once
    )
"""

import os
import base64
from pathlib import Path
from typing import Optional, List

# === added for OTEL metrics ===
import time
import tracemalloc
from common.otel_setup import tracer, logger
# ==============================

from nacl.signing import SigningKey
from nacl.exceptions import CryptoError

from common.utils import load_key
from common.verify_file_formats import get_file_format


def sign_genomic_file_inline(
    input_file: str | Path,
    private_key: str | Path,
    output_file: Optional[str | Path] = None,
    granularity: int = 1,
    single_signature: bool = False,
) -> None:
    """Sign a FASTA/FASTQ file inline using the simpler reference implementation.

    Adds signatures to headers and writes a new file to disk. Emits OTEL spans and
    logs with values rounded to four decimal places for consistency.
    """
    if not os.path.isfile(input_file):
        raise FileNotFoundError(f"Input file not found: {input_file}")

    signing_key = load_key(private_key, SigningKey)
    output_file = output_file or os.path.join(
        os.getcwd(), os.path.basename(input_file) + ".inline.sig"
    )

    file_format = get_file_format(input_file)

    # Metrics preamble
    file_size_mb = os.path.getsize(input_file) / (1024 * 1024)
    tracemalloc.start()
    t0 = time.perf_counter()

    with tracer.start_as_current_span("simple_sign_genomic_data_file_inline") as span:
        if file_format == "fastq":
            sign_fastq_inline(
                input_file, signing_key, output_file, granularity, single_signature
            )
            records_processed = _count_fastq_records(input_file)
        elif file_format == "fasta":
            sign_fasta_inline(
                input_file, signing_key, output_file, granularity, single_signature
            )
            records_processed = _count_fasta_records(input_file)
        else:
            # Ensure tracemalloc is stopped before erroring
            _, _peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            raise ValueError("Unsupported file format: expected FASTA or FASTQ")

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
        span.set_attribute("records_processed", int(records_processed))
        span.set_attribute("peak_mem_mb", peak_mb_4)
        span.set_attribute("elapsed_sec", elapsed_4)

        # Logs
        logger.info(
            f"[SIMPLE SIGN] file={os.path.basename(input_file)} size={file_size_mb_4:.4f}MB "
            f"records={records_processed} time={elapsed_4:.4f}s peak_mem={peak_mb_4:.4f}MB"
        )


# ------------------------------------------------------------------------------
# FASTQ Handling
# ------------------------------------------------------------------------------


def sign_fastq_inline(
    input_file: str | Path,
    signing_key: SigningKey,
    output_file: str | Path,
    granularity: int = 1,
    single_signature: bool = False,
) -> None:
    """
    Adds inline signatures to a FASTQ file.

    Each FASTQ record consists of 4 lines: header, sequence, '+', and quality.
    This function appends a digital signature to select headers, covering
    the sequence content of one or more records.

    Parameters:
        input_file: Path to the .fastq file.
        signing_key: Ed25519 signing key.
        output_file: Destination path for signed output.
        granularity: Number of records per signature.
        single_signature: If True, signs all records with one signature.
    """
    if granularity <= 0:
        raise ValueError("Granularity must be positive")

    try:
        records = _read_fastq_records(input_file)

        if single_signature:
            signature = _sign_sequence(
                "".join(rec[1] for rec in records).encode(), signing_key
            )
            signed_lines = _emit_fastq_records(records, signature)
        else:
            signed_lines = _emit_fastq_granular(records, granularity, signing_key)

        with open(output_file, "w") as out:
            out.writelines(signed_lines)

        print(f"[+] Signed FASTQ (inline): {output_file}")

    except Exception as e:
        raise RuntimeError(f"Failed to sign FASTQ file: {e}") from e


def _read_fastq_records(file: str | Path) -> List[List[str]]:
    """Parses a FASTQ file into a list of 4-line records."""
    with open(file, "r") as f:
        lines = [line.strip() for line in f.readlines()]
    return [lines[i : i + 4] for i in range(0, len(lines), 4)]


def _emit_fastq_records(records: List[List[str]], signature: str) -> List[str]:
    """Returns FASTQ lines with signature added to the first record's header."""
    lines = []
    for i, record in enumerate(records):
        header = record[0] + (f" sig={signature}" if i == 0 else "")
        lines.extend([f"{header}\n", *[line + "\n" for line in record[1:]]])
    return lines


def _emit_fastq_granular(
    records: List[List[str]], granularity: int, signing_key: SigningKey
) -> List[str]:
    """Signs FASTQ records in groups of N and adds signature to first header of each group."""
    lines = []
    for i in range(0, len(records), granularity):
        group = records[i : i + granularity]
        sequence = "".join(rec[1] for rec in group)
        sig = _sign_sequence(sequence.encode(), signing_key)
        lines.extend(_emit_fastq_records(group, sig))
    return lines


# ------------------------------------------------------------------------------
# FASTA Handling
# ------------------------------------------------------------------------------


def sign_fasta_inline(
    input_file: str | Path,
    signing_key: SigningKey,
    output_file: str | Path,
    granularity: int = 1,
    single_signature: bool = False,
) -> List[str]:
    """
    Signs a FASTA file inline by adding digital signatures to headers.

    Parameters:
        input_file: Path to .fasta file.
        signing_key: Ed25519 signing key.
        output_file: Destination for signed file.
        granularity: Number of records per signature.
        single_signature: If True, signs the entire file once.

    Returns:
        List of all output lines (signed FASTA content).
    """
    if granularity <= 0:
        raise ValueError("Granularity must be positive")

    try:
        with open(input_file, "r") as infile:
            all_lines = infile.readlines()

        if single_signature:
            signed_lines = _sign_fasta_single_signature(all_lines, signing_key)
        else:
            signed_lines = _sign_fasta_granular(all_lines, signing_key, granularity)

        with open(output_file, "w") as outfile:
            outfile.writelines(signed_lines)

        print(f"[+] Signed FASTA (inline): {output_file}")
        return signed_lines

    except (OSError, ValueError, CryptoError) as e:
        raise RuntimeError(f"Failed to sign FASTA file: {e}") from e


def _sign_fasta_single_signature(
    all_lines: List[str], signing_key: SigningKey
) -> List[str]:
    """Signs all FASTA records as a single unit and embeds the signature in the first header."""
    headers, sequences = [], []
    current_header, current_seq_lines = None, []

    for line in all_lines:
        if line.startswith(">"):
            if current_header:
                headers.append(current_header)
                sequences.append("".join(current_seq_lines))
            current_header = line.strip()
            current_seq_lines = []
        elif line.strip():
            current_seq_lines.append(line.strip())

    if current_header:
        headers.append(current_header)
        sequences.append("".join(current_seq_lines))

    full_sequence = "".join(sequences)
    signature = _sign_sequence(full_sequence.encode(), signing_key)

    result = []
    for i, (header, seq) in enumerate(zip(headers, sequences)):
        result.append(f"{header} sig={signature}\n" if i == 0 else f"{header}\n")
        result.extend(_wrap_sequence(seq))
    return result


def _sign_fasta_granular(
    all_lines: List[str], signing_key: SigningKey, granularity: int
) -> List[str]:
    """Signs FASTA sequences in groups of N and adds signature to the first header of each group."""
    result_lines = []
    group_headers, group_sequences, group_content = [], [], []

    for line in all_lines:
        if line.startswith(">"):
            if group_headers and len(group_headers) == granularity:
                _sign_and_write_group_fasta(
                    group_headers,
                    group_sequences,
                    group_content,
                    result_lines,
                    signing_key,
                )
                group_headers.clear()
                group_sequences.clear()
                group_content.clear()
            group_headers.append(line)
        else:
            if line.strip():
                group_sequences.append(line.strip())
        group_content.append(line)

    if group_headers:
        _sign_and_write_group_fasta(
            group_headers, group_sequences, group_content, result_lines, signing_key
        )

    return result_lines


def _wrap_sequence(seq: str, width: int = 60) -> List[str]:
    """Wraps a DNA sequence string to standard FASTA line width."""
    return [seq[i : i + width] + "\n" for i in range(0, len(seq), width)]


def _sign_and_write_group_fasta(
    headers: List[str],
    sequence_lines: List[str],
    content_lines: List[str],
    result_lines: List[str],
    signing_key: SigningKey,
) -> None:
    """Signs a group of FASTA records and inserts signature on the first header."""
    sequence = "".join(sequence_lines)
    if not sequence:
        raise ValueError(f"No sequence data found for header: {headers[0].strip()}")
    signature = _sign_sequence(sequence.encode(), signing_key)

    signed = False
    for line in content_lines:
        if line.startswith(">") and not signed:
            result_lines.append(line.rstrip() + f" sig={signature}\n")
            signed = True
        else:
            result_lines.append(line)


# ------------------------------------------------------------------------------
# Digital Signature Utility
# ------------------------------------------------------------------------------


def _sign_sequence(sequence: bytes, signing_key: SigningKey) -> str:
    """
    Signs a byte sequence using Ed25519 and encodes the signature in base64.

    Returns:
        A string like "ed25519:BASE64_SIGNATURE"
    """
    try:
        signed = signing_key.sign(sequence)
        return f"ed25519:{base64.b64encode(signed.signature).decode('utf-8')}"
    except CryptoError as e:
        raise ValueError("Failed to sign sequence") from e


# === OTEL metrics helpers (metrics-only; no behavior change) ===
def _count_fastq_records(path: str | Path) -> int:
    with open(path, "r") as f:
        return sum(1 for _ in f) // 4


def _count_fasta_records(path: str | Path) -> int:
    with open(path, "r") as f:
        return sum(1 for line in f if line.startswith(">"))
