import re
from pathlib import Path


def is_valid_fastq(path_to_fastq: str | Path, verbose: bool = True) -> bool:
    """
    Validates the structure of a FASTQ file.
    Each record should have 4 lines:
        1. '@' header line
        2. nucleotide sequence (ACTGN)
        3. '+' separator line
        4. ASCII quality string (same length as sequence)

    Returns True if the file is structurally valid, False otherwise.
    """
    path = Path(path_to_fastq)
    valid_nucleotides = set("ACTGN")

    try:
        with path.open("r") as f:
            lines: list[str] = []
            for line_num, line in enumerate(f, 1):
                lines.append(line.rstrip("\n"))

                if len(lines) == 4:
                    id_line, seq_line, plus_line, qual_line = lines

                    if not id_line.startswith("@"):
                        if verbose:
                            print(
                                f"[FASTQ] Line {line_num - 3}: Header does not start with '@'"
                            )
                        return False

                    if not all(base in valid_nucleotides for base in seq_line.upper()):
                        if verbose:
                            print(
                                f"[FASTQ] Line {line_num - 2}: Invalid sequence: {seq_line}"
                            )
                        return False

                    if not plus_line.startswith("+"):
                        if verbose:
                            print(f"[FASTQ] Line {line_num - 1}: '+' line missing")
                        return False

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

                    lines.clear()

            if lines:
                if verbose:
                    print(f"[FASTQ] Incomplete final record. Remaining lines: {lines}")
                return False

        return True

    except FileNotFoundError:
        if verbose:
            print(f"[FASTQ] File not found: {path}")
        return False
    except Exception as e:
        if verbose:
            print(f"[FASTQ] Unexpected error: {e}")
        return False


def is_valid_fasta(path_to_fasta: str | Path, verbose: bool = True) -> bool:
    """
    Validates the structure of a FASTA file.
    Each record should start with a '>' header line, followed by one or more sequence lines
    containing only letters (A-Z, a-z).

    Returns True if structurally valid, False otherwise.
    """
    path = Path(path_to_fasta)
    header_pattern = re.compile(r"^>(\S.*)$")
    in_sequence = False
    seq_lines: list[str] = []

    try:
        with path.open("r") as f:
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
                    seq_lines.clear()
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

        return bool(in_sequence)

    except FileNotFoundError:
        if verbose:
            print(f"[FASTA] File not found: {path}")
        return False
    except Exception as e:
        if verbose:
            print(f"[FASTA] Unexpected error: {e}")
        return False


def get_file_format(file_path: str | Path, verbose: bool = True) -> str | None:
    """
    Detects whether the file is FASTA or FASTQ.
    Returns 'fastq', 'fasta', or None.
    """
    path = Path(file_path)

    if is_valid_fastq(path, verbose=verbose):
        return "fastq"
    if is_valid_fasta(path, verbose=verbose):
        return "fasta"

    if verbose:
        print("[FORMAT] Unknown or unsupported file format")
    return None
