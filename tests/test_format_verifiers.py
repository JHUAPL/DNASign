import pytest
from common.verify_file_formats import is_valid_fastq, is_valid_fasta, get_file_format


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("GCF_000001735.4_TAIR10.1_genomic.fna", False),  # Not a FASTQ
        ("SRA_mini_bad_format1.fastq", False),  # Invalid FASTQ
        ("SRA_mini2.fastq.inline.sig.inline.sig", False),  # Another invalid FASTQ
        ("SRA_mini_bad_format2.fastq", False),  # Another invalid FASTQ
        ("SRA_mini.fastq", True),  # Valid FASTQ
        ("SRA_mini2.fastq.inline.sig", True),  # Valid FASTQ with signatures
    ],
)
def test_is_valid_fastq(sample_data_dir, filename, expected):
    assert is_valid_fastq(sample_data_dir / filename) is expected


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("GCF_000001735.4_TAIR10.1_genomic_bad_format1.fna", False),  # Invalid FASTA
        ("GCF_000001735.4_TAIR10.1_genomic_bad_format2.fna", False),  # Invalid FASTA
        ("GCF_000001735.4_TAIR10.1_genomic.fna", True),  # Valid FASTA
    ],
)
def test_is_valid_fasta(sample_data_dir, filename, expected):
    assert is_valid_fasta(sample_data_dir / filename) is expected


@pytest.mark.parametrize(
    "filename,expected_format",
    [
        ("SRA_mini.fastq", "fastq"),
        ("SRA_mini2.fastq.inline.sig", "fastq"),
        ("GCF_000001735.4_TAIR10.1_genomic.fna", "fasta"),
        ("SRA_mini_bad_format2.fastq", None),  # Not identifiable as valid format
    ],
)
def test_get_file_format(sample_data_dir, filename, expected_format):
    assert get_file_format(sample_data_dir / filename) == expected_format
