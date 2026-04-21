# inline_sig_common.py
"""
Only truly shared constants and helpers for inline FASTA/FASTQ signing & verification.
"""

from __future__ import annotations

from typing import BinaryIO, Iterator

# ===== Inline signature encoding on headers (MUST match between sign and verify) ===============
SIG_PREFIX: bytes = b" sig=ed25519:"
SIG_B64_LEN: int = 88                   # base64 of 64-byte Ed25519 signature
SIG_PLACEHOLDER: bytes = b"x" * SIG_B64_LEN

# ===== Single performance knob + I/O buffer (fixed “big enough”) ===============================
DEFAULT_SEQUENCE_CHUNK: int =  1024 * 1024   # maximum size of a sequence data slice that will be read and hashed
DEFAULT_IO_BUFFER: int = 1024 * 1024  # how many bytes program asks the OS for in each syscall

# ===== Small shared utilities =================================================================
def clamp(value: int, lo: int, hi: int) -> int:
    """Clamp an integer to [lo, hi]."""
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value

def iter_line_chunks(fin: BinaryIO, chunk_size: int) -> Iterator[bytes]:
    """
    Yield one logical line from 'fin' in bounded pieces (<= chunk_size), including the piece
    that ends with the newline byte. Terminates when '\n' is seen OR EOF occurs.
    Used by BOTH signers and verifiers to stream huge FASTQ lines.
    """
    while True:
        piece = fin.readline(chunk_size)
        if not piece:
            return
        yield piece
        if piece.endswith(b"\n"):
            return
