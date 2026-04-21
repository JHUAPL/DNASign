# tests/test_perf_compare_pairs_otel.py

import importlib
import pytest
from pathlib import Path
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


@pytest.fixture(scope="session", autouse=True)
def otel_capture():
    """
    Attach an in-memory exporter to the *current* tracer provider used by the app.
    Do NOT try to override the provider (OpenTelemetry forbids that after it's set).
    """
    exporter = InMemorySpanExporter()
    processor = SimpleSpanProcessor(exporter)

    current_provider = trace.get_tracer_provider()

    # If the current provider is an SDK provider (has add_span_processor), use it.
    # Otherwise, install an SDK provider once, then reload modules that cache tracers.
    if hasattr(current_provider, "add_span_processor"):
        provider = current_provider
    else:
        provider = TracerProvider()
        trace.set_tracer_provider(provider)
        # Rebind any module-level tracers that were already imported
        common_otel = importlib.import_module("common.otel_setup")
        importlib.reload(common_otel)

    provider.add_span_processor(processor)

    yield exporter

    # Optional tidy shutdown
    try:
        provider.shutdown()
    except Exception:
        pass


@pytest.fixture(scope="session")
def apis(otel_capture):
    """
    Import (or reload) modules AFTER OTEL is configured, and return the callables we need.
    """
    # Import after otel_capture ensured provider is set + common.otel_setup is reloaded
    hyper_signer_pkg = importlib.import_module("sequencer.signers.hyper_sign")
    importlib.reload(hyper_signer_pkg)

    hyper_verifier_pkg = importlib.import_module("repository.verifiers.hyper_verify")
    importlib.reload(hyper_verifier_pkg)

    simple_sign_pkg = importlib.import_module("sequencer.signers.simple_sign")
    importlib.reload(simple_sign_pkg)

    simple_verify_pkg = importlib.import_module("repository.verifiers.simple_verify")
    importlib.reload(simple_verify_pkg)

    return {
        "hyper_sign": hyper_signer_pkg.hyper_sign_genomic_file_inline,
        "hyper_verify": hyper_verifier_pkg.hyper_verify_genomic_file_inline,
        "simple_sign": simple_sign_pkg.sign_genomic_file_inline,
        "simple_verify": simple_verify_pkg.verify_genomic_file_inline,
    }


# -------------------------------------------------------------------------------------
# Summary accumulator + pretty print (single table at the end)
# -------------------------------------------------------------------------------------


@pytest.fixture(scope="session")
def summary_rows():
    rows: list[
        tuple[str, str, str, float, float]
    ] = []  # (format, impl, step, time, peak_mb)
    yield rows

    # ---- Pretty comparison: Hyper vs Simple, per format & step ----
    from collections import defaultdict

    # Pivot rows -> data[format][step]["Hyper"/"Simple"] = (time, mb)
    data = defaultdict(lambda: defaultdict(dict))
    for fmt, impl, step, t, mb in rows:
        data[fmt][step][impl] = (t, mb)

    def fnum(x, n=4):
        if x is None:
            return "--"
        s = f"{x:.10f}"  # plenty of precision
        integer, dot, frac = s.partition(".")
        return integer + dot + (frac[:n].ljust(n, "0"))

    print(
        "\n\n==================== OTEL Perf Comparison: Hyper vs Simple ===================="
    )
    for fmt in ("FASTA", "FASTQ"):
        if fmt not in data:
            continue
        print(f"\n[{fmt}]")
        header = (
            f"{'Step':<8} "
            f"{'Hyper t(s)':>14} {'Simple t(s)':>14} {'Speedup×':>10}   "
            f"{'Hyper MB':>14} {'Simple MB':>14} {'Mem saved %':>12}"
        )
        print(header)
        print("-" * len(header))

        for step in ("Sign", "Verify"):
            impls = data[fmt].get(step, {})
            hyper_t, hyper_mb = impls.get("Hyper", (None, None))
            simple_t, simple_mb = impls.get("Simple", (None, None))

            speedup = (simple_t / hyper_t) if (hyper_t and simple_t) else None
            mem_saved_pct = (
                (1.0 - (hyper_mb / simple_mb)) * 100.0
                if (hyper_mb and simple_mb)
                else None
            )

            print(
                f"{step:<8} "
                f"{fnum(hyper_t, 4):>14} {fnum(simple_t, 4):>14} {fnum(speedup, 2):>10}   "
                f"{fnum(hyper_mb, 4):>14} {fnum(simple_mb, 4):>14} {fnum(mem_saved_pct, 1):>12}"
            )


def _find_last_span(exporter: InMemorySpanExporter, name: str):
    spans = [s for s in exporter.get_finished_spans() if s.name == name]
    return spans[-1] if spans else None


def _attr(span, key: str, default=None):
    return span.attributes.get(key, default) if span else default


def _assert_verified(
    span, total_key="groups_total", ok_key="groups_verified", fail_key="groups_failed"
):
    total = int(_attr(span, total_key, 0))
    ok = int(_attr(span, ok_key, 0))
    fail = int(_attr(span, fail_key, 0))
    assert total == ok and fail == 0, (
        f"Verification failed: total={total}, ok={ok}, fail={fail}"
    )
    return total, ok, fail


def _cleanup(path: Path | str):
    p = Path(path)
    if p.exists():
        p.unlink()


# -------------------------------------------------------------------------------------
# Tests (never cross-run; each pair verifies its own signed output)
# -------------------------------------------------------------------------------------


def test_fasta_hyper_pair(
    sample_data_dir, nacl_signing_key, nacl_verify_key, otel_capture, apis, summary_rows
):
    src = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    out = Path(f"{src}.hyper.inline.sig")
    try:
        apis["hyper_sign"](src, nacl_signing_key, out)
        sign_span = _find_last_span(otel_capture, "sign_genomic_file_inline")
        assert out.exists() and sign_span, (
            "Hyper FASTA sign failed to produce output/span"
        )

        apis["hyper_verify"](out, nacl_verify_key)
        verify_span = _find_last_span(otel_capture, "verify_genomic_file_inline")
        assert verify_span, "Hyper FASTA verify span missing"
        _assert_verified(verify_span)

        summary_rows += [
            (
                "FASTA",
                "Hyper",
                "Sign",
                float(_attr(sign_span, "elapsed_sec", 0.0)),
                float(_attr(sign_span, "peak_mem_mb", 0.0)),
            ),
            (
                "FASTA",
                "Hyper",
                "Verify",
                float(_attr(verify_span, "elapsed_sec", 0.0)),
                float(_attr(verify_span, "peak_mem_mb", 0.0)),
            ),
        ]
    finally:
        _cleanup(out)


def test_fasta_simple_pair(
    sample_data_dir, nacl_signing_key, nacl_verify_key, otel_capture, apis, summary_rows
):
    src = sample_data_dir / "GCF_000001735.4_TAIR10.1_genomic.fna"
    out = Path(f"{src}.simple.inline.sig")
    try:
        apis["simple_sign"](str(src), nacl_signing_key, str(out))
        sign_span = _find_last_span(
            otel_capture, "simple_sign_genomic_data_file_inline"
        )
        assert out.exists() and sign_span, (
            "Simple FASTA sign failed to produce output/span"
        )

        apis["simple_verify"](str(out), nacl_verify_key)
        verify_span = _find_last_span(
            otel_capture, "simple_verify_genomic_data_file_inline"
        )
        assert verify_span, "Simple FASTA verify span missing"
        _assert_verified(verify_span)

        summary_rows += [
            (
                "FASTA",
                "Simple",
                "Sign",
                float(_attr(sign_span, "elapsed_sec", 0.0)),
                float(_attr(sign_span, "peak_mem_mb", 0.0)),
            ),
            (
                "FASTA",
                "Simple",
                "Verify",
                float(_attr(verify_span, "elapsed_sec", 0.0)),
                float(_attr(verify_span, "peak_mem_mb", 0.0)),
            ),
        ]
    finally:
        _cleanup(out)


def test_fastq_hyper_pair(
    sample_data_dir, nacl_signing_key, nacl_verify_key, otel_capture, apis, summary_rows
):
    src = sample_data_dir / "SRA_mini.fastq"
    out = Path(f"{src}.hyper.inline.sig")
    try:
        apis["hyper_sign"](src, nacl_signing_key, out)
        sign_span = _find_last_span(otel_capture, "sign_genomic_file_inline")
        assert out.exists() and sign_span, (
            "Hyper FASTQ sign failed to produce output/span"
        )

        apis["hyper_verify"](out, nacl_verify_key)
        verify_span = _find_last_span(otel_capture, "verify_genomic_file_inline")
        assert verify_span, "Hyper FASTQ verify span missing"
        _assert_verified(verify_span)

        summary_rows += [
            (
                "FASTQ",
                "Hyper",
                "Sign",
                float(_attr(sign_span, "elapsed_sec", 0.0)),
                float(_attr(sign_span, "peak_mem_mb", 0.0)),
            ),
            (
                "FASTQ",
                "Hyper",
                "Verify",
                float(_attr(verify_span, "elapsed_sec", 0.0)),
                float(_attr(verify_span, "peak_mem_mb", 0.0)),
            ),
        ]
    finally:
        _cleanup(out)


def test_fastq_simple_pair(
    sample_data_dir, nacl_signing_key, nacl_verify_key, otel_capture, apis, summary_rows
):
    src = sample_data_dir / "SRA_mini.fastq"
    out = Path(f"{src}.simple.inline.sig")
    try:
        apis["simple_sign"](str(src), nacl_signing_key, str(out))
        sign_span = _find_last_span(
            otel_capture, "simple_sign_genomic_data_file_inline"
        )
        assert out.exists() and sign_span, (
            "Simple FASTQ sign failed to produce output/span"
        )

        apis["simple_verify"](str(out), nacl_verify_key)
        verify_span = _find_last_span(
            otel_capture, "simple_verify_genomic_data_file_inline"
        )
        assert verify_span, "Simple FASTQ verify span missing"
        _assert_verified(verify_span)

        summary_rows += [
            (
                "FASTQ",
                "Simple",
                "Sign",
                float(_attr(sign_span, "elapsed_sec", 0.0)),
                float(_attr(sign_span, "peak_mem_mb", 0.0)),
            ),
            (
                "FASTQ",
                "Simple",
                "Verify",
                float(_attr(verify_span, "elapsed_sec", 0.0)),
                float(_attr(verify_span, "peak_mem_mb", 0.0)),
            ),
        ]
    finally:
        _cleanup(out)
