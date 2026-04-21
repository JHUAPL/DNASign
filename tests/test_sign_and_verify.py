import pytest
from sequencer.signers import (
    sign_fastq_inline,
    sign_fasta_inline,
    sign_genomic_file_inline,
)
from repository.verifiers import (
    verify_fastq_inline,
    verify_fasta_inline,
    verify_genomic_file_inline,
)

# -----------------------------------------------------------------------------
# SECTION 1: Basic Sign & Verify - Default Granularity (1)
# -----------------------------------------------------------------------------


def test_sign_and_verify_fastq_inline(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    """
    Verifies that signing and verifying a FASTQ file works correctly
    with default granularity (1 signature per record).
    """
    fastq_file_path = sample_data_dir / "SRA_mini.fastq"
    signed_fastq_file_path = f"{fastq_file_path}_produced.inline.sig"

    sign_fastq_inline(
        str(fastq_file_path), nacl_signing_key, str(signed_fastq_file_path)
    )
    total, verified, failed = verify_fastq_inline(
        str(signed_fastq_file_path), nacl_verify_key
    )

    assert total == 25
    assert verified == total
    assert failed == 0


def test_sign_and_verify_fasta_inline(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    """
    Verifies that signing and verifying a FASTA file works correctly
    with default granularity (1 signature per header).
    """
    fasta_file_path = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    signed_fasta_file_path = f"{fasta_file_path}_produced.inline.sig"

    sign_fasta_inline(
        str(fasta_file_path), nacl_signing_key, str(signed_fasta_file_path)
    )
    total, verified, failed = verify_fasta_inline(
        str(signed_fasta_file_path), nacl_verify_key
    )

    assert total == 7
    assert verified == total
    assert failed == 0


# -----------------------------------------------------------------------------
# SECTION 2: Generic Verifier Compatibility
# -----------------------------------------------------------------------------


def test_generic_verifier_on_fasta(sample_data_dir, nacl_signing_key, nacl_verify_key):
    """
    Tests the generic verifier on a FASTA file signed with default granularity.
    """
    fasta_file_path = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    signed_path = f"{fasta_file_path}_produced.inline.sig"

    sign_genomic_file_inline(
        str(fasta_file_path), nacl_signing_key, str(signed_path)
    )
    total, verified, failed = verify_genomic_file_inline(
        str(signed_path), nacl_verify_key
    )

    assert total == 7
    assert verified == total
    assert failed == 0


def test_generic_verifier_on_fastq(sample_data_dir, nacl_signing_key, nacl_verify_key):
    """
    Tests the generic verifier on a FASTQ file signed with default granularity.
    """
    fastq_file_path = sample_data_dir / "SRA_mini.fastq"
    signed_path = f"{fastq_file_path}_produced.inline.sig"

    sign_genomic_file_inline(
        str(fastq_file_path), nacl_signing_key, str(signed_path)
    )
    total, verified, failed = verify_genomic_file_inline(
        str(signed_path), nacl_verify_key
    )

    assert total == 25
    assert verified == total
    assert failed == 0


# -----------------------------------------------------------------------------
# SECTION 3: Combined Format Tests (FASTA and FASTQ)
# -----------------------------------------------------------------------------


def test_sign_and_verify_genomic_data_file(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    """
    End-to-end test of both FASTA and FASTQ signing and verification using both
    format-specific and generic verifiers.
    """
    fasta_file_path = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    fastq_file_path = sample_data_dir / "SRA_mini.fastq"

    signed_fasta_file_path = f"{fasta_file_path}_produced.inline.sig"
    signed_fastq_file_path = f"{fastq_file_path}_produced.inline.sig"

    # === FASTA ===
    sign_genomic_file_inline(
        str(fasta_file_path), nacl_signing_key, str(signed_fasta_file_path)
    )

    total_fasta, verified_fasta, failed_fasta = verify_fasta_inline(
        str(signed_fasta_file_path), nacl_verify_key
    )
    assert (total_fasta, verified_fasta, failed_fasta) == (7, 7, 0)

    total_fasta_g, verified_fasta_g, failed_fasta_g = verify_genomic_file_inline(
        str(signed_fasta_file_path), nacl_verify_key
    )
    assert (total_fasta_g, verified_fasta_g, failed_fasta_g) == (7, 7, 0)

    # === FASTQ ===
    sign_genomic_file_inline(
        str(fastq_file_path), nacl_signing_key, str(signed_fastq_file_path)
    )

    total_fastq, verified_fastq, failed_fastq = verify_fastq_inline(
        str(signed_fastq_file_path), nacl_verify_key
    )
    assert (total_fastq, verified_fastq, failed_fastq) == (25, 25, 0)

    total_fastq_g, verified_fastq_g, failed_fastq_g = verify_genomic_file_inline(
        str(signed_fastq_file_path), nacl_verify_key
    )
    assert (total_fastq_g, verified_fastq_g, failed_fastq_g) == (25, 25, 0)


# -----------------------------------------------------------------------------
# SECTION 4: Granularity-Based Group Signing
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("granularity,expected_sigs", [(1, 25), (5, 5), (25, 1)])
def test_fastq_with_various_granularities(
    sample_data_dir, nacl_signing_key, nacl_verify_key, granularity, expected_sigs
):
    """
    Tests that FASTQ signing and verification work correctly for various granularities.
    """
    fastq_file_path = sample_data_dir / "SRA_mini.fastq"
    signed_file = f"{fastq_file_path}_g{granularity}.sig"

    sign_fastq_inline(
        str(fastq_file_path),
        nacl_signing_key,
        str(signed_file),
        granularity=granularity,
    )
    total, verified, failed = verify_fastq_inline(str(signed_file), nacl_verify_key)

    assert total == expected_sigs
    assert verified == expected_sigs
    assert failed == 0


@pytest.mark.parametrize("granularity,expected_sigs", [(1, 7), (2, 4), (7, 1)])
def test_fasta_with_various_granularities(
    sample_data_dir, nacl_signing_key, nacl_verify_key, granularity, expected_sigs
):
    """
    Tests that FASTA signing and verification work correctly for various granularities.
    """
    fasta_file_path = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    signed_file = f"{fasta_file_path}_g{granularity}.sig"

    sign_fasta_inline(
        str(fasta_file_path),
        nacl_signing_key,
        str(signed_file),
        granularity=granularity,
    )
    total, verified, failed = verify_fasta_inline(str(signed_file), nacl_verify_key)

    assert total == expected_sigs
    assert verified == expected_sigs
    assert failed == 0


# -----------------------------------------------------------------------------
# SECTION 5: Edge Cases
# -----------------------------------------------------------------------------


def test_fasta_granularity_exceeds_record_count(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    """
    Tests that FASTA signing and verifying works when granularity exceeds total record count.
    Should result in 1 signature over all records.
    """
    fasta_file_path = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    signed_path = f"{fasta_file_path}_granularity_large.sig"

    sign_fasta_inline(
        str(fasta_file_path), nacl_signing_key, str(signed_path), granularity=999
    )
    total, verified, failed = verify_fasta_inline(str(signed_path), nacl_verify_key)

    assert total == 1
    assert verified == 1
    assert failed == 0


def test_fastq_granularity_exceeds_record_count(
    sample_data_dir, nacl_signing_key, nacl_verify_key
):
    """
    Tests that FASTQ signing and verifying works when granularity exceeds total record count.
    Should result in 1 signature over all records.
    """
    fastq_file_path = sample_data_dir / "SRA_mini.fastq"
    signed_path = f"{fastq_file_path}_granularity_large.sig"

    sign_fastq_inline(
        str(fastq_file_path), nacl_signing_key, str(signed_path), granularity=999
    )
    total, verified, failed = verify_fastq_inline(str(signed_path), nacl_verify_key)

    assert total == 1
    assert verified == 1
    assert failed == 0


# -----------------------------------------------------------------------------
# SECTION 6: Single-Signature Mode
# -----------------------------------------------------------------------------


def test_single_signature_fastq(sample_data_dir, nacl_signing_key, nacl_verify_key):
    """
    Tests FASTQ signing with single_signature=True, ensuring the first header
    contains a valid signature covering all sequences.
    """
    fastq_file_path = sample_data_dir / "SRA_mini.fastq"
    signed_path = f"{fastq_file_path}_single_signature.sig"

    sign_fastq_inline(
        str(fastq_file_path), nacl_signing_key, str(signed_path), single_signature=True
    )
    total, verified, failed = verify_fastq_inline(str(signed_path), nacl_verify_key)

    assert total == 1
    assert verified == 1
    assert failed == 0


def test_single_signature_fasta(sample_data_dir, nacl_signing_key, nacl_verify_key):
    """
    Tests FASTA signing with single_signature=True, ensuring the first header
    contains a valid signature covering all sequences.
    """
    fasta_file_path = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    signed_path = f"{fasta_file_path}_single_signature.sig"

    sign_fasta_inline(
        str(fasta_file_path), nacl_signing_key, str(signed_path), single_signature=True
    )
    total, verified, failed = verify_fasta_inline(str(signed_path), nacl_verify_key)

    assert total == 1
    assert verified == 1
    assert failed == 0
