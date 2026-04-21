# hyper_sign.py
"""
Unified, streaming inline Ed25519 signers for FASTA/FASTQ.

Single knob: `sequence_chunk_bytes` controls how many SEQUENCE bytes are processed
per hash/write step for BOTH formats (bounded memory; predictable perf).

FASTA:
  - Block-scan; for each record's sequence span (header → next header/EOF), hash/write
    in sub-chunks of at most `sequence_chunk_bytes`, stripping CR/LF per sub-chunk.
  - Write one logical sequence line per record, then newline.
  - Patch a fixed-width base64 signature into the first header of each group.

FASTQ:
  - Stream 4-line records; hash the sequence line in bounded pieces; '+' and quality not hashed.
"""

from __future__ import annotations

import base64
import time
import tracemalloc
from pathlib import Path
from typing import Optional

from blake3 import blake3
from nacl.exceptions import CryptoError
from nacl.signing import SigningKey

from common.utils import load_key
from common.verify_file_formats import get_file_format
from common.otel_setup import tracer, logger

from common.inline_sig_common import (
    SIG_PREFIX,
    SIG_PLACEHOLDER,
    DEFAULT_SEQUENCE_CHUNK,
    DEFAULT_IO_BUFFER,
    clamp,
    iter_line_chunks,
)


# ===== sign-only helpers ======================================================================
def _encode_signature_b64(digest: bytes, signing_key: SigningKey) -> bytes:
    """Sign the digest and return the fixed-length (88B) base64 signature."""
    try:
        return base64.b64encode(signing_key.sign(digest).signature)
    except CryptoError as e:
        raise ValueError("Failed to sign data") from e


def _patch_signature_in_place(fout, b64_pos: int, sig_b64: bytes) -> None:
    """Patch an 88B base64 signature into fout at byte offset b64_pos."""
    if len(sig_b64) != 88:
        raise ValueError(f"Unexpected base64 signature length {len(sig_b64)}")
    cur = fout.tell()
    fout.flush()
    fout.seek(b64_pos)
    fout.write(sig_b64)
    fout.seek(cur)


def _hash_and_write_span_strip_crlf(
    hasher: blake3, fout, data: bytes, max_chunk: int
) -> None:
    """
    Hash and write 'data' while removing CR/LF, in sub-chunks (<= max_chunk).
    Zero-copy for sub-chunks without CR/LF; one temporary per sub-chunk otherwise.
    """
    n = len(data)
    i = 0
    mv = memoryview(data)
    while i < n:
        j = min(i + max_chunk, n)
        # Fast path if no CR/LF
        if (b"\n" not in data[i:j]) and (b"\r" not in data[i:j]):
            seg = mv[i:j]
            hasher.update(seg)
            fout.write(seg)
        else:
            cleaned = data[i:j].replace(b"\r", b"").replace(b"\n", b"")
            if cleaned:
                hasher.update(cleaned)
                fout.write(cleaned)
        i = j


# ===== FASTA signing (block-scanned; chunked hash/write per sequence span) ====================
def _sign_fasta_stream(
    input_path: Path,
    output_path: Path,
    signing_key: SigningKey,
    granularity: int,
    single_signature: bool,
    sequence_chunk_bytes: int,
    io_buffer_bytes: int,
) -> int:
    # io_buffer_bytes      = clamp(io_buffer_bytes,      128, 8 * 1024 * 1024)
    # sequence_chunk_bytes = clamp(sequence_chunk_bytes,  128, 8 * 1024 * 1024)

    record_count = 0

    with (
        input_path.open("rb", buffering=io_buffer_bytes) as fin,
        output_path.open("w+b", buffering=io_buffer_bytes) as fout,
    ):
        write = fout.write
        hasher: Optional[blake3] = None
        sig_b64_offset: Optional[int] = None
        records_in_group = 0
        in_record = False

        def start_group_first_header(header_bytes: bytes) -> None:
            nonlocal hasher, sig_b64_offset, records_in_group, in_record
            hasher = blake3()
            start_pos = fout.tell()
            write(b">")
            write(header_bytes)
            write(SIG_PREFIX)
            write(SIG_PLACEHOLDER)
            write(b"\n")
            sig_b64_offset = start_pos + 1 + len(header_bytes) + len(SIG_PREFIX)
            records_in_group = 1
            in_record = True

        def add_followup_header(header_bytes: bytes) -> None:
            nonlocal records_in_group
            write(b">")
            write(header_bytes)
            write(b"\n")
            records_in_group += 1

        def end_record_line() -> None:
            write(b"\n")

        def maybe_finish_group(force: bool = False) -> None:
            nonlocal hasher, sig_b64_offset, records_in_group, in_record
            if hasher is None:
                return
            if force or (not single_signature and records_in_group == granularity):
                sig_b64 = _encode_signature_b64(hasher.digest(), signing_key)
                _patch_signature_in_place(fout, sig_b64_offset, sig_b64)
                hasher = None
                sig_b64_offset = None
                records_in_group = 0
                in_record = False

        # Prime: first header
        line = fin.readline()
        while line and not line.startswith(b">"):
            line = fin.readline()
        if not line:
            return 0
        header = line.rstrip(b"\n\r")[1:]
        start_group_first_header(header)
        record_count += 1

        last_was_nl = True
        header_fragment: Optional[bytes] = None

        while True:
            block = fin.read(sequence_chunk_bytes)
            if not block:
                if header_fragment is not None:
                    hdr = header_fragment[1:]
                    if hdr.endswith(b"\r"):
                        hdr = hdr[:-1]
                    if records_in_group == 0:
                        start_group_first_header(hdr)
                    else:
                        add_followup_header(hdr)
                    record_count += 1
                    header_fragment = None
                    last_was_nl = True
                if in_record:
                    end_record_line()
                    maybe_finish_group(force=True)
                break

            mv = memoryview(block)
            i = 0
            n = len(block)

            # Complete split header if any
            if header_fragment is not None:
                nl = block.find(b"\n", i)
                if nl == -1:
                    header_fragment += block
                    last_was_nl = False
                    continue
                full_hdr = header_fragment + block[i:nl]  # includes '>'
                header_fragment = None
                hdr = full_hdr[1:]
                if hdr.endswith(b"\r"):
                    hdr = hdr[:-1]
                if records_in_group == 0:
                    start_group_first_header(hdr)
                else:
                    add_followup_header(hdr)
                record_count += 1
                i = nl + 1
                last_was_nl = True

            # Scan block
            while i < n:
                if last_was_nl and mv[i] == 62:  # '>'
                    if in_record:
                        end_record_line()
                        maybe_finish_group()
                    nl = block.find(b"\n", i + 1)
                    if nl == -1:
                        header_fragment = block[i:]
                        i = n
                        last_was_nl = False
                        break
                    hdr = block[i + 1 : nl]
                    if hdr.endswith(b"\r"):
                        hdr = hdr[:-1]
                    if records_in_group == 0:
                        start_group_first_header(hdr)
                    else:
                        add_followup_header(hdr)
                    record_count += 1
                    i = nl + 1
                    last_was_nl = True
                    continue

                # Sequence span: [i, span_end)
                boundary = block.find(b"\n>", i)
                span_end = boundary if boundary != -1 else n
                if span_end > i and in_record:
                    _hash_and_write_span_strip_crlf(
                        hasher, fout, block[i:span_end], sequence_chunk_bytes
                    )

                if boundary == -1:
                    last_was_nl = n > 0 and mv[n - 1] == 10
                    i = n
                else:
                    end_record_line()
                    maybe_finish_group()
                    # Parse header after boundary
                    hdr_start = boundary + 1
                    nl = block.find(b"\n", hdr_start + 1)
                    if nl == -1:
                        header_fragment = block[hdr_start:]
                        i = n
                        last_was_nl = False
                    else:
                        hdr = block[hdr_start + 1 : nl]
                        if hdr.endswith(b"\r"):
                            hdr = hdr[:-1]
                        if records_in_group == 0:
                            start_group_first_header(hdr)
                        else:
                            add_followup_header(hdr)
                        record_count += 1
                        i = nl + 1
                        last_was_nl = True

    return record_count


# ===== FASTQ signing (bounded-slice hashing of the sequence line) ==============================
def _sign_fastq_stream(
    input_path: Path,
    output_path: Path,
    signing_key: SigningKey,
    granularity: int,
    single_signature: bool,
    sequence_chunk_bytes: int,
    io_buffer_bytes: int,
) -> int:
    io_buffer_bytes = clamp(io_buffer_bytes, 256 * 1024, 8 * 1024 * 1024)
    sequence_chunk_bytes = max(1, sequence_chunk_bytes)

    record_count = 0

    with (
        input_path.open("rb", buffering=io_buffer_bytes) as fin,
        output_path.open("w+b", buffering=io_buffer_bytes) as fout,
    ):
        hasher: Optional[blake3] = None
        sig_b64_offset: Optional[int] = None
        records_in_group = 0

        def start_group_first_header(header_body: bytes) -> None:
            nonlocal hasher, sig_b64_offset, records_in_group
            hasher = blake3()
            start_pos = fout.tell()
            fout.write(b"@")
            fout.write(header_body)
            fout.write(SIG_PREFIX)
            fout.write(SIG_PLACEHOLDER)
            fout.write(b"\n")
            sig_b64_offset = start_pos + 1 + len(header_body) + len(SIG_PREFIX)
            records_in_group = 1

        def add_followup_header(header_body: bytes) -> None:
            nonlocal records_in_group
            fout.write(b"@")
            fout.write(header_body)
            fout.write(b"\n")
            records_in_group += 1

        def maybe_finish_group(force: bool = False) -> None:
            nonlocal hasher, sig_b64_offset, records_in_group
            if hasher is None:
                return
            if force or (not single_signature and records_in_group == granularity):
                sig_b64 = _encode_signature_b64(hasher.digest(), signing_key)
                _patch_signature_in_place(fout, sig_b64_offset, sig_b64)
                hasher = None
                sig_b64_offset = None
                records_in_group = 0

        while True:
            header = fin.readline()
            if not header:
                break

            seq_chunks = list(iter_line_chunks(fin, sequence_chunk_bytes))
            if not seq_chunks:
                break
            plus = fin.readline()
            if not plus:
                break
            qual_chunks = list(iter_line_chunks(fin, sequence_chunk_bytes))
            if not qual_chunks:
                break

            header = header.rstrip(b"\n\r")
            if not header.startswith(b"@") or not plus.startswith(b"+"):
                continue
            header_body = header[1:]

            if records_in_group == 0:
                start_group_first_header(header_body)
            else:
                add_followup_header(header_body)

            # Hash & write sequence line
            for piece in seq_chunks:
                if piece.endswith(b"\n"):
                    data = piece[:-1].replace(b"\r", b"")
                    if data:
                        hasher.update(data)
                    fout.write(data)
                    fout.write(b"\n")
                else:
                    data = piece.replace(b"\r", b"")
                    hasher.update(data)
                    fout.write(data)

            # '+'
            fout.write(plus.rstrip(b"\n\r") + b"\n")
            # Quality (not hashed)
            for piece in qual_chunks:
                if piece.endswith(b"\n"):
                    fout.write(piece[:-1].replace(b"\r", b"") + b"\n")
                else:
                    fout.write(piece.replace(b"\r", b""))

            record_count += 1
            maybe_finish_group()

        maybe_finish_group(force=True)

    return record_count


# ===== Public API =============================================================================
def hyper_sign_genomic_file_inline(
    input_file: str | Path,
    priv_key: str | Path,
    output_file: Optional[str | Path] = None,
    granularity: int = 1,
    single_signature: bool = False,
    *,
    sequence_chunk_bytes: int = DEFAULT_SEQUENCE_CHUNK,  # one knob for BOTH FASTA & FASTQ
) -> Path:
    """Stream-sign a FASTA/FASTQ file inline and emit a new file on disk.

    Emits OpenTelemetry span attributes and a concise log line with values rounded
    to four decimal places for consistency across logs, spans, and tests.
    """
    input_path = Path(input_file)
    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    signing_key = load_key(priv_key, SigningKey)
    fmt = get_file_format(input_path)
    if fmt not in ("fastq", "fasta"):
        raise ValueError(f"Unsupported format: {fmt}")

    output_path = (
        Path(output_file)
        if output_file
        else input_path.with_suffix(input_path.suffix + ".inline.sig")
    )

    tracemalloc.start()
    t0 = time.perf_counter()
    with tracer.start_as_current_span("sign_genomic_file_inline") as span:
        io_buffer_bytes = DEFAULT_IO_BUFFER

        if fmt == "fasta":
            records = _sign_fasta_stream(
                input_path,
                output_path,
                signing_key,
                granularity,
                single_signature,
                sequence_chunk_bytes,
                io_buffer_bytes,
            )
        else:
            records = _sign_fastq_stream(
                input_path,
                output_path,
                signing_key,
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
        span.set_attribute("records_processed", int(records))
        span.set_attribute("peak_mem_mb", peak_mb_4)
        span.set_attribute("elapsed_sec", elapsed_4)

        # Logs
        logger.info(
            f"[HYPER SIGN] file={input_path.name} size={file_size_mb_4:.4f}MB "
            f"records={records} time={elapsed_4:.4f}s peak_mem={peak_mb_4:.4f}MB"
        )

    return output_path
