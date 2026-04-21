# hyper_verify.py
"""
Unified, streaming inline Ed25519 verifiers for FASTA/FASTQ produced by hyper_sign.py.

Key behavior:
- **Auto-detects group boundaries** by the presence of a signature marker on headers.
  The first header of each signed group contains the fixed prefix `SIG_PREFIX` and an
  88-byte base64 signature. Verification finalizes a group when the *next* signature
  header is encountered (or at EOF for the last group). This makes verification
  independent of any caller-provided `granularity` and matches files produced by the signer.
- Bounded memory with block/chunk streaming; only a single BLAKE3 state is kept in memory.
- OTEL span attributes and logs are rounded to 4 decimals, consistent across the stack.

Returns: (total_groups, verified_groups, failed_groups).
"""

from __future__ import annotations

import base64
import time
import tracemalloc
from pathlib import Path
from typing import Optional, Tuple

from blake3 import blake3
from nacl.signing import VerifyKey
from nacl.exceptions import BadSignatureError

from common.utils import load_key
from common.verify_file_formats import get_file_format
from common.otel_setup import tracer, logger

from common.inline_sig_common import (
    DEFAULT_SEQUENCE_CHUNK,
    DEFAULT_IO_BUFFER,
    iter_line_chunks,
    SIG_PREFIX,
    SIG_B64_LEN,
)


# ===== helpers ================================================================================


def _extract_sig_b64_from_header(header_without_marker: bytes) -> bytes:
    """Return 88B base64 signature that immediately follows SIG_PREFIX, or b'' if absent."""
    pos = header_without_marker.find(SIG_PREFIX)
    if pos == -1:
        return b""
    start = pos + len(SIG_PREFIX)
    end = start + SIG_B64_LEN
    if end > len(header_without_marker):
        return b""
    return header_without_marker[start:end]


def _verify_signature_b64(digest: bytes, sig_b64: bytes, verify_key: VerifyKey) -> bool:
    """Return True iff sig_b64 decodes and verifies against digest with verify_key."""
    try:
        if not sig_b64 or len(sig_b64) != SIG_B64_LEN:
            return False
        sig = base64.b64decode(sig_b64, validate=True)
        verify_key.verify(digest, sig)
        return True
    except (BadSignatureError, ValueError):
        return False


def _hash_span_strip_crlf(hasher: blake3, data: bytes, max_chunk: int) -> None:
    """
    Hash 'data' while removing CR/LF, in sub-chunks (<= max_chunk).
    Zero-copy for sub-chunks without CR/LF; one temporary per sub-chunk otherwise.
    """
    n = len(data)
    i = 0
    mv = memoryview(data)
    while i < n:
        j = min(i + max_chunk, n)
        # Fast path if no CR/LF in the subrange
        if (b"\n" not in data[i:j]) and (b"\r" not in data[i:j]):
            hasher.update(mv[i:j])
        else:
            cleaned = data[i:j].replace(b"\r", b"").replace(b"\n", b"")
            if cleaned:
                hasher.update(cleaned)
        i = j


# ===== FASTA verification (block-scanned; chunked hash per sequence span) =====================


def _verify_fasta_stream(
    input_path: Path,
    verify_key: VerifyKey,
    _granularity_ignored: int,
    _single_signature_ignored: bool,
    sequence_chunk_bytes: int,
    io_buffer_bytes: int,
) -> Tuple[int, int, int]:
    """
    Stream a FASTA file and verify groups by signature-bearing headers.

    Group rule:
      - The first header of a group includes SIG_PREFIX + 88B base64 sig.
      - Subsequent headers in the group do NOT include the prefix.
      - A new header WITH SIG_PREFIX ends the previous group and starts the next.
      - At EOF, the current group (if any) is finalized.

    Returns (total, verified, failed).
    """
    total = verified = failed = 0

    with input_path.open("rb", buffering=io_buffer_bytes) as fin:
        hasher: Optional[blake3] = None
        sig_b64_current: bytes = b""
        records_in_group = 0

        def start_group_first_header(header_bytes: bytes) -> None:
            nonlocal hasher, sig_b64_current, records_in_group
            hasher = blake3()
            sig_b64_current = _extract_sig_b64_from_header(header_bytes)
            records_in_group = 1

        def add_followup_header(_header_bytes: bytes) -> None:
            nonlocal records_in_group
            records_in_group += 1

        def finalize_group_if_open() -> None:
            nonlocal hasher, sig_b64_current, records_in_group, total, verified, failed
            if hasher is None:
                return
            total += 1
            ok = _verify_signature_b64(hasher.digest(), sig_b64_current, verify_key)
            if ok:
                verified += 1
            else:
                failed += 1
            hasher = None
            sig_b64_current = b""
            records_in_group = 0

        # Prime: seek first header
        line = fin.readline()
        while line and not line.startswith(b">"):
            line = fin.readline()
        if not line:
            return (0, 0, 0)

        # Start first group from the very first header in file
        header = line.rstrip(b"\n\r")[1:]  # without leading '>'
        start_group_first_header(header)

        last_was_nl = True
        header_fragment: Optional[bytes] = None
        mv_empty = memoryview(b"")

        while True:
            block = fin.read(sequence_chunk_bytes)
            if not block:
                # Complete split header at EOF if any
                if header_fragment is not None:
                    hdr = header_fragment[1:]  # drop '>'
                    if hdr.endswith(b"\r"):
                        hdr = hdr[:-1]
                    # New group boundary if this header carries a signature
                    if hdr.find(SIG_PREFIX) != -1:
                        finalize_group_if_open()
                        start_group_first_header(hdr)
                    else:
                        add_followup_header(hdr)
                    header_fragment = None
                # Finalize the last open group
                finalize_group_if_open()
                break

            mv = memoryview(block) if block else mv_empty
            i = 0
            n = len(block)

            # Complete split header if any
            if header_fragment is not None:
                nl = block.find(b"\n", i)
                if nl == -1:
                    header_fragment += block
                    last_was_nl = False
                    continue
                full_hdr = header_fragment + block[i:nl]  # includes leading '>'
                header_fragment = None
                hdr = full_hdr[1:]
                if hdr.endswith(b"\r"):
                    hdr = hdr[:-1]
                # If the header carries a signature, it begins a new group boundary
                if hdr.find(SIG_PREFIX) != -1:
                    finalize_group_if_open()
                    start_group_first_header(hdr)
                else:
                    add_followup_header(hdr)
                i = nl + 1
                last_was_nl = True

            # Scan this block
            while i < n:
                if last_was_nl and mv[i] == 62:  # '>'
                    # Found a header start at line-begin
                    nl = block.find(b"\n", i + 1)
                    if nl == -1:
                        header_fragment = block[i:]
                        i = n
                        last_was_nl = False
                        break
                    hdr = block[i + 1 : nl]
                    if hdr.endswith(b"\r"):
                        hdr = hdr[:-1]
                    # Before switching groups, hash the sequence preceding this header
                    # (handled below via span_end logic)
                    # New group boundary if this header carries a signature
                    if hdr.find(SIG_PREFIX) != -1:
                        finalize_group_if_open()
                        start_group_first_header(hdr)
                    else:
                        add_followup_header(hdr)
                    i = nl + 1
                    last_was_nl = True
                    continue

                # Hash sequence span up to boundary "\n>"
                boundary = block.find(b"\n>", i)
                span_end = boundary if boundary != -1 else n
                if span_end > i and hasher is not None:
                    _hash_span_strip_crlf(
                        hasher, block[i:span_end], sequence_chunk_bytes
                    )

                if boundary == -1:
                    last_was_nl = n > 0 and mv[n - 1] == 10  # '\n'
                    i = n
                else:
                    # Consume '\n' at boundary; next loop iteration will see '>'
                    i = boundary + 1
                    last_was_nl = True

    return (total, verified, failed)


# ===== FASTQ verification (bounded-slice hashing of the sequence line) ========================


def _verify_fastq_stream(
    input_path: Path,
    verify_key: VerifyKey,
    _granularity_ignored: int,
    _single_signature_ignored: bool,
    sequence_chunk_bytes: int,
    io_buffer_bytes: int,
) -> Tuple[int, int, int]:
    """
    Stream a FASTQ file and verify groups by signature-bearing headers.

    Group rule:
      - The first header of a group includes SIG_PREFIX + 88B base64 sig.
      - Subsequent headers in the group do NOT include the prefix.
      - A new header WITH SIG_PREFIX ends the previous group and starts the next.
      - At EOF, the current group (if any) is finalized.

    Returns (total, verified, failed).
    """
    total = verified = failed = 0
    line_read_bytes = max(1, sequence_chunk_bytes)

    with input_path.open("rb", buffering=io_buffer_bytes) as fin:
        hasher: Optional[blake3] = None
        sig_b64_current: bytes = b""
        records_in_group = 0

        def start_group_first_header(header_body: bytes) -> None:
            nonlocal hasher, sig_b64_current, records_in_group
            hasher = blake3()
            sig_b64_current = _extract_sig_b64_from_header(header_body)
            records_in_group = 1

        def add_followup_header(_header_body: bytes) -> None:
            nonlocal records_in_group
            records_in_group += 1

        def finalize_group_if_open() -> None:
            nonlocal hasher, sig_b64_current, records_in_group, total, verified, failed
            if hasher is None:
                return
            total += 1
            ok = _verify_signature_b64(hasher.digest(), sig_b64_current, verify_key)
            if ok:
                verified += 1
            else:
                failed += 1
            hasher = None
            sig_b64_current = b""
            records_in_group = 0

        while True:
            header = fin.readline()
            if not header:
                break

            header = header.rstrip(b"\n\r")
            if not header.startswith(b"@"):
                # Robustness: skip malformed record (mirrors tolerant behavior of signer).
                continue
            header_body = header[1:]  # drop '@'

            # Group boundary detection by presence of SIG_PREFIX on the header
            if records_in_group == 0:
                start_group_first_header(header_body)
            elif header_body.find(SIG_PREFIX) != -1:
                finalize_group_if_open()
                start_group_first_header(header_body)
            else:
                add_followup_header(header_body)

            # Hash sequence line (exclude trailing '\n'; strip '\r')
            for piece in iter_line_chunks(fin, line_read_bytes):
                if piece.endswith(b"\n"):
                    data = piece[:-1].replace(b"\r", b"")
                    if data and hasher is not None:
                        hasher.update(data)
                    break  # end of sequence line
                else:
                    if hasher is not None:
                        hasher.update(piece.replace(b"\r", b""))

            # Read '+' line (not hashed)
            plus = fin.readline()
            if not plus:
                break  # truncated
            # Read quality line (not hashed), but still consume it
            for piece in iter_line_chunks(fin, line_read_bytes):
                if piece.endswith(b"\n"):
                    break

        # Finalize the last open group
        finalize_group_if_open()

    return (total, verified, failed)


# ===== Public API =============================================================================


def hyper_verify_genomic_file_inline(
    input_file: str | Path,
    pub_key: str | Path,
    granularity: int = 1,  # accepted for API compatibility; ignored for signed files
    single_signature: bool = False,  # accepted for API compatibility; ignored for signed files
    *,
    sequence_chunk_bytes: int = DEFAULT_SEQUENCE_CHUNK,
) -> Tuple[int, int, int]:
    """Verify inline signatures for FASTA/FASTQ produced by the hyper signer.

    - Auto-detects group boundaries by signature-bearing headers; the `granularity`
      and `single_signature` parameters are accepted for API compatibility but are
      not used for determining groups in signed files.
    - Emits OTEL spans and logs with values rounded to four decimals.
    """
    input_path = Path(input_file)
    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    verify_key = load_key(pub_key, VerifyKey)
    fmt = get_file_format(input_path)
    if fmt not in ("fastq", "fasta"):
        raise ValueError(f"Unsupported format: {fmt}")

    tracemalloc.start()
    t0 = time.perf_counter()
    with tracer.start_as_current_span("verify_genomic_file_inline") as span:
        io_buffer_bytes = DEFAULT_IO_BUFFER

        if fmt == "fasta":
            total, verified, failed = _verify_fasta_stream(
                input_path,
                verify_key,
                granularity,
                single_signature,
                sequence_chunk_bytes,
                io_buffer_bytes,
            )
        else:
            total, verified, failed = _verify_fastq_stream(
                input_path,
                verify_key,
                granularity,
                single_signature,
                sequence_chunk_bytes,
                io_buffer_bytes,
            )

        # Finalize metrics
        elapsed = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        file_size_mb = input_path.stat().st_size / (1024 * 1024)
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
            f"[HYPER VERIFY] file={input_path.name} size={file_size_mb_4:.4f}MB "
            f"groups={total} ok={verified} fail={failed} "
            f"time={elapsed_4:.4f}s peak_mem={peak_mb_4:.4f}MB"
        )

    return total, verified, failed
