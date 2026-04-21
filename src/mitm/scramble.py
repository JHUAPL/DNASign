import random

IUPAC_CODES = frozenset("ACGTURYSWKMBDHVN")


def is_iupac_line(line: str) -> bool:
    """Return True is line (minus newline) consists of only IUPAC CODES"""
    seq = line.rstrip("\n")
    return bool(seq) and all(c in IUPAC_CODES for c in seq.upper())


def scramble(file_bytes: bytes) -> bytes:
    print("Scrambling file contents...")

    text = file_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    scrambled = False

    for i, line in enumerate(lines):
        print(f"[DEBUG] Checking line {i}")
        if not scrambled and is_iupac_line(line):
            chars = list(line.strip())
            random.shuffle(chars)
            lines[i] = "".join(chars)
            scrambled = True
            print(f"Scrambled line {i}: {line} -> {lines[i]}")
            break
    if not scrambled:
        print("[INFO] No valid sequence line to scramble")
    result = "\n".join(lines).lstrip("\n")
    if file_bytes.endswith(b"\n"):
        result += "\n"
    return result.encode("utf-8")
    # return b"scrambled\r\n"
