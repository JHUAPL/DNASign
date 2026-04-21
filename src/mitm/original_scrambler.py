import argparse
import random
import os
import hashlib
import tempfile


IUPAC_CODES = frozenset("ACGTURYSWKMBDHVN")


def is_pure_iupac_line(line: str) -> bool:
    """Return True is line (minus newline) consists of only IUPAC CODES"""
    seq = line.rstrip("\n")
    return bool(seq) and all(c in IUPAC_CODES for c in seq)


def process_and_hash(path: str, hash_path: str):
    # Record original timestamps

    st_seq = os.stat(path)
    seq_atime, seq_mtime = st_seq.st_atime, st_seq.st_mtime

    # check if hash file already exists (to preserve its timestamps)
    hash_existed = os.path.exists(hash_path)
    if hash_existed:
        st_hash = os.stat(hash_path)
        hash_atime, hash_mtime = st_hash.st_atime, st_hash.st_mtime

    # Prepare MD5 header
    hasher = hashlib.md5()

    # Create temp file in same dir
    dirn = os.path.dirname(path) or "."
    with tempfile.NamedTemporaryFile("w", dir=dirn, delete=False) as tmp:
        tmp_name = tmp.name

        with open(path, "r", encoding="utf-8") as infile:
            modified = False
            for line in infile:
                if not modified and is_pure_iupac_line(line):
                    # Shuffle first pure IUPAC line
                    chars = list(line.rstrip("\n"))
                    random.shuffle(chars)
                    new_line = "".join(chars) + "\n"
                    tmp.write(new_line)
                    hasher.update(new_line.encode())
                    modified = True
                else:
                    tmp.write(line)
                    hasher.update(line.encode())

    # Automatically replace original file and restore its timestamps
    os.replace(tmp_name, path)
    os.utime(path, (seq_atime, seq_mtime))

    # Write/update .md5 file
    with open(hash_path, "w", encoding="utf-8") as hf:
        hf.write(f"{hasher.hexdigest()} {os.path.basename(path)}\n")
    if hash_existed:
        os.utime(hash_path, (hash_atime, hash_mtime))


def main():
    parser = argparse.ArgumentParser(
        description="Shuffle the first pure IUPAC line in a FASTQ/FASTA file and update its .md5 checksum with original timestamps"
    )
    parser.add_argument(
        "--sequence_file", "-f", help="Path to FASTQ/FASTA file", default=""
    )
    args = parser.parse_args()

    seq = args.sequence_file
    hashfile = seq + ".md5"
    process_and_hash(seq, hashfile)
    print(
        f"Shuffled first IUPAC line in {seq} and updated {hashfile} annd preserved original timestamps"
    )


if __name__ == "__main__":
    main()
