import re
from typing import Optional


def is_valid_fastq(path_to_fastq: str, verbose: bool = True) -> bool:
    """
    Validates the structure of a FASTQ file.
    Each record should have 4 lines:
        1. '@' header line
        2. nucleotide sequence (ACTGN)
        3. '+' separator line
        4. ASCII quality string (same length as sequence)

    Returns True if the file is structurally valid, False otherwise.
    """
    valid_nucleotides = set("ACTGN")

    try:
        with open(path_to_fastq, "r", encoding="utf-8") as f:
            lines = []
            for line_num, line in enumerate(f, 1):
                lines.append(line.rstrip("\n"))

                if len(lines) == 4:
                    id_line, seq_line, plus_line, qual_line = lines

                    # Line 1: Header
                    if not id_line.startswith("@"):
                        if verbose:
                            print(
                                f"[FASTQ] Line {line_num - 3}: Header does not start with '@'"
                            )
                        return False

                    # Line 2: Sequence
                    if not all(base in valid_nucleotides for base in seq_line.upper()):
                        if verbose:
                            print(
                                f"[FASTQ] Line {line_num - 2}: Invalid sequence: {seq_line}"
                            )
                        return False

                    # Line 3: Plus separator
                    if not plus_line.startswith("+"):
                        if verbose:
                            print(f"[FASTQ] Line {line_num - 1}: '+' line missing")
                        return False

                    # Line 4: Quality
                    if len(qual_line) != len(seq_line):
                        if verbose:
                            print(
                                f"[FASTQ] Line {line_num}: Quality line length mismatch"
                            )
                        return False

                    if not qual_line.isprintable():
                        if verbose:
                            print(
                                f"[FASTQ] Line {line_num}: Quality line contains non-printable characters"
                            )
                        return False

                    lines = []

            if lines:
                if verbose:
                    print(f"[FASTQ] Incomplete final record. Remaining lines: {lines}")
                return False

        return True

    except FileNotFoundError:
        if verbose:
            print(f"[FASTQ] File not found: {path_to_fastq}")
        return False
    except Exception as e:
        if verbose:
            print(f"[FASTQ] Unexpected error: {e}")
        return False


def is_valid_fasta(path_to_fasta: str, verbose: bool = True) -> bool:
    """
    Validates the structure of a FASTA file.
    Each record should start with a '>' header line, followed by one or more sequence lines
    containing only letters (A-Z, a-z).

    Returns True if structurally valid, False otherwise.
    """
    header_pattern = re.compile(r"^>(\S.*)$")
    in_sequence = False
    seq_lines = []
    seq_found = False

    try:
        with open(path_to_fasta, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    if verbose:
                        print(f"[FASTA] Empty line at {line_num}")
                    return False

                if line.startswith(">"):
                    if not header_pattern.match(line):
                        if verbose:
                            print(
                                f"[FASTA] Invalid header format at line {line_num}: {line}"
                            )
                        return False

                    if in_sequence and not seq_lines:
                        if verbose:
                            print(
                                f"[FASTA] Header at line {line_num} has no sequence data"
                            )
                        return False

                    in_sequence = True
                    seq_lines = []
                else:
                    if not in_sequence:
                        if verbose:
                            print(f"[FASTA] Sequence without header at line {line_num}")
                        return False

                    if re.search(r"\s", line):
                        if verbose:
                            print(
                                f"[FASTA] Whitespace found in sequence at line {line_num}: {line}"
                            )
                        return False

                    if not re.match(r"^[A-Za-z]+$", line):
                        if verbose:
                            print(
                                f"[FASTA] Invalid sequence characters at line {line_num}: {line}"
                            )
                        return False

                    seq_lines.append(line)

            if in_sequence and not seq_lines:
                if verbose:
                    print("[FASTA] Final header has no sequence data")
                return False

        return True if in_sequence else False

    except FileNotFoundError:
        if verbose:
            print(f"[FASTA] File not found: {path_to_fasta}")
        return False
    except Exception as e:
        if verbose:
            print(f"[FASTA] Unexpected error: {e}")
        return False


def get_file_format(file_path: str, verbose: bool = True) -> Optional[str]:
    """
    Detects whether the file is FASTA or FASTQ.
    Returns 'fastq', 'fasta', or None.
    """
    if is_valid_fastq(file_path, verbose=verbose):
        return "fastq"
    elif is_valid_fasta(file_path, verbose=verbose):
        return "fasta"
    else:
        if verbose:
            print("[FORMAT] Unknown or unsupported file format")
        return None
