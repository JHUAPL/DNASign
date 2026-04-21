import os
import io
import pytest

from sequencer.signers import hyper_sign_genomic_file_inline
from repository.verifiers.hyper_verify import hyper_verify_genomic_file_inline


FASTA_NAME = "GCF_000001735.4_TAIR10.1_genomic.fna"
FASTQ_NAME = "SRA_mini.fastq"

FASTA_RECORDS = 7
FASTQ_RECORDS = 25


# ---------------------------------------------------------------------------------------------
# Helpers for tests
# ---------------------------------------------------------------------------------------------


def _corrupt_first_sequence_byte_inline_sig(path: str | os.PathLike) -> None:
    """
    Open a signed inline file and flip one nucleotide in the FIRST record's sequence.
    Works for both FASTA and FASTQ inline formats written by our signers.

    Strategy:
      - FASTA: find the first header line (starts with '>'), then mutate the first non-newline,
        non-CR byte that follows (i.e., in the sequence span).
      - FASTQ: find the first '@' header line, then mutate the first non-newline byte on the
        next line (sequence line).
    """
    with open(path, "rb+") as f:
        head = f.read(1)
        if not head:
            return
        f.seek(0)

        if head == b">":
            # FASTA
            # read the first header line completely
            header = f.readline()  # includes trailing newline
            # The sequence starts right after this line.
            # Walk forward and flip the first base that is not CR/LF.
            pos = f.tell()
            while True:
                b = f.read(1)
                if not b:
                    break
                if b not in (b"\n", b"\r"):
                    # flip A<->C as a simple deterministic change; otherwise set to 'A'
                    new = b"A" if b != b"A" else b"C"
                    f.seek(-1, io.SEEK_CUR)
                    f.write(new)
                    break
            return

        elif head == b"@":
            # FASTQ
            # header line
            f.readline()
            # we're now at the sequence line start; flip first non-newline byte
            pos = f.tell()
            while True:
                b = f.read(1)
                if not b:
                    break
                if b == b"\n":
                    # empty sequence line? unusual but bail
                    break
                if b != b"\r":
                    new = b"A" if b != b"A" else b"C"
                    f.seek(-1, io.SEEK_CUR)
                    f.write(new)
                    break
            return

        # If file doesn't start with '>' or '@', do nothing (not our format).


# ---------------------------------------------------------------------------------------------
# SECTION 1: Basic Sign & Verify - Default Granularity (1)
# ---------------------------------------------------------------------------------------------


def test_sign_and_verify_fastq_generic_default(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    fastq = sample_data_dir / FASTQ_NAME
    signed = f"{fastq}_produced.inline.sig"

    out_path = hyper_sign_genomic_file_inline(fastq, nacl_signing_key, signed)
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key
    )

    assert total == FASTQ_RECORDS
    assert verified == total
    assert failed == 0


def test_sign_and_verify_fasta_generic_default(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    fasta = sample_data_dir / FASTA_NAME
    signed = f"{fasta}_produced.inline.sig"

    out_path = hyper_sign_genomic_file_inline(fasta, nacl_signing_key, signed)
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key
    )

    assert total == FASTA_RECORDS
    assert verified == total
    assert failed == 0


# ---------------------------------------------------------------------------------------------
# SECTION 2: Chunk size knob should not change correctness
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "chunk_bytes", [64 * 1024, 2 * 1024 * 1024, 8 * 1024 * 1024]
)  # 64KiB, 2MiB, 8MiB
def test_chunk_size_does_not_affect_correctness_fastq(
    sample_data_dir, nacl_signing_key, nacl_verify_key, chunk_bytes
):
    fastq = sample_data_dir / FASTQ_NAME
    signed = f"{fastq}_chunk{chunk_bytes}.sig"

    out_path = hyper_sign_genomic_file_inline(
        fastq, nacl_signing_key, signed, sequence_chunk_bytes=chunk_bytes
    )
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key, sequence_chunk_bytes=chunk_bytes
    )

    assert total == FASTQ_RECORDS
    assert verified == total
    assert failed == 0


@pytest.mark.parametrize(
    "chunk_bytes", [64 * 1024, 2 * 1024 * 1024, 8 * 1024 * 1024]
)  # 64KiB, 2MiB, 8MiB
def test_chunk_size_does_not_affect_correctness_fasta(
    sample_data_dir, nacl_signing_key, nacl_verify_key, chunk_bytes
):
    fasta = sample_data_dir / FASTA_NAME
    signed = f"{fasta}_chunk{chunk_bytes}.sig"

    out_path = hyper_sign_genomic_file_inline(
        fasta, nacl_signing_key, signed, sequence_chunk_bytes=chunk_bytes
    )
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key, sequence_chunk_bytes=chunk_bytes
    )

    assert total == FASTA_RECORDS
    assert verified == total
    assert failed == 0


# ---------------------------------------------------------------------------------------------
# SECTION 3: Granularity-Based Group Signing
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "granularity,expected_groups", [(1, FASTQ_RECORDS), (5, 5), (FASTQ_RECORDS, 1)]
)
def test_fastq_with_various_granularities_generic(
    sample_data_dir, nacl_signing_key, nacl_verify_key, granularity, expected_groups
):
    fastq = sample_data_dir / FASTQ_NAME
    signed = f"{fastq}_g{granularity}.sig"

    out_path = hyper_sign_genomic_file_inline(
        fastq, nacl_signing_key, signed, granularity=granularity
    )
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key
    )

    print("HERE - /////////////////////////////////////////////////////////////")
    print(
        f"granularity = {granularity}; total = {total} (expected: {expected_groups}); verified = {verified} (expected: {expected_groups}); failed = {failed} (expected: 0)"
    )
    print("HERE - /////////////////////////////////////////////////////////////")

    assert total == expected_groups
    assert verified == expected_groups
    assert failed == 0


@pytest.mark.parametrize(
    "granularity,expected_groups", [(1, FASTA_RECORDS), (2, 4), (FASTA_RECORDS, 1)]
)
def test_fasta_with_various_granularities_generic(
    sample_data_dir, nacl_signing_key, nacl_verify_key, granularity, expected_groups
):
    fasta = sample_data_dir / FASTA_NAME
    signed = f"{fasta}_g{granularity}.sig"

    out_path = hyper_sign_genomic_file_inline(
        fasta, nacl_signing_key, signed, granularity=granularity
    )
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key
    )

    assert total == expected_groups
    assert verified == expected_groups
    assert failed == 0


# ---------------------------------------------------------------------------------------------
# SECTION 4: Single-Signature Mode
# ---------------------------------------------------------------------------------------------


def test_single_signature_fastq_generic(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    fastq = sample_data_dir / FASTQ_NAME
    signed = f"{fastq}_single_signature.sig"

    out_path = hyper_sign_genomic_file_inline(
        fastq, nacl_signing_key, signed, single_signature=True
    )
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key, single_signature=True
    )

    assert total == 1
    assert verified == 1
    assert failed == 0


def test_single_signature_fasta_generic(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    fasta = sample_data_dir / FASTA_NAME
    signed = f"{fasta}_single_signature.sig"

    out_path = hyper_sign_genomic_file_inline(
        fasta, nacl_signing_key, signed, single_signature=True
    )
    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key, single_signature=True
    )

    assert total == 1
    assert verified == 1
    assert failed == 0


# ---------------------------------------------------------------------------------------------
# SECTION 5: Tamper detection (should fail verification)
# ---------------------------------------------------------------------------------------------


def test_fasta_tamper_detection(
    sample_data_dir, nacl_signing_key, nacl_verify_key, tmp_path
):
    fasta = sample_data_dir / FASTA_NAME
    signed = tmp_path / "tampered_fasta.inline.sig"

    out_path = hyper_sign_genomic_file_inline(fasta, nacl_signing_key, signed)
    _corrupt_first_sequence_byte_inline_sig(out_path)

    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key
    )

    # We expect exactly one group to fail (the first), all others still verify.
    assert total == FASTA_RECORDS
    assert verified + failed == FASTA_RECORDS
    assert failed >= 1


def test_fastq_tamper_detection(
    sample_data_dir, nacl_signing_key, nacl_verify_key, tmp_path
):
    fastq = sample_data_dir / FASTQ_NAME
    signed = tmp_path / "tampered_fastq.inline.sig"

    out_path = hyper_sign_genomic_file_inline(fastq, nacl_signing_key, signed)
    _corrupt_first_sequence_byte_inline_sig(out_path)

    total, verified, failed = hyper_verify_genomic_file_inline(
        out_path, nacl_verify_key
    )

    assert total == FASTQ_RECORDS
    assert verified + failed == FASTQ_RECORDS
    assert failed >= 1
