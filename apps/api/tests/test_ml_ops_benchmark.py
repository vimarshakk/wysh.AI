"""P12 load / stress testing and performance benchmarking tests.

All results are synthetic engineering evidence; no clinical use is claimed.
"""

from __future__ import annotations

import pytest

from app.ml_ops_benchmark import BenchmarkHarness, BenchmarkResult, StressTester, benchmark_summary, _percentile


def test_percentile_computation() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    assert _percentile(values, 50) == 5.5
    assert _percentile(values, 100) == 10.0
    assert _percentile(values, 0) == 1.0
    assert _percentile([42.0], 99) == 42.0
    assert _percentile([], 50) == 0.0


def test_benchmark_harness_measures_successful_target() -> None:
    call_count = 0

    def target() -> None:
        nonlocal call_count
        call_count += 1

    harness = BenchmarkHarness(target=target, max_concurrency=5, duration_seconds=0.5)
    result = harness.run()
    assert isinstance(result, BenchmarkResult)
    assert result.total_requests > 0
    assert result.successful_requests == result.total_requests
    assert result.failed_requests == 0
    assert result.rejected_requests == 0
    assert result.error_rate == 0.0
    assert result.rejection_rate == 0.0
    assert result.throughput_requests_per_second > 0
    assert result.latency_p50_ms >= 0
    assert result.latency_p95_ms >= result.latency_p50_ms
    assert result.latency_p99_ms >= result.latency_p95_ms
    assert result.latency_max_ms >= result.latency_p99_ms
    assert result.synthetic_only is True
    assert result.clinical_use_authorized is False


def test_benchmark_harness_counts_failures_and_rejections() -> None:
    calls = 0

    def target() -> None:
        nonlocal calls
        calls += 1
        if calls <= 2:
            raise RuntimeError("boom")
        if calls <= 4:
            from app.reliability import RateLimited

            raise RateLimited("rate limited")

    harness = BenchmarkHarness(target=target, max_concurrency=3, duration_seconds=0.5)
    result = harness.run()
    assert result.failed_requests == 2
    assert result.rejected_requests == 2
    assert result.error_rate > 0
    assert result.rejection_rate > 0


def test_benchmark_rejects_invalid_configuration() -> None:
    with pytest.raises(ValueError):
        BenchmarkHarness(target=lambda: None, max_concurrency=0, duration_seconds=1.0)
    with pytest.raises(ValueError):
        BenchmarkHarness(target=lambda: None, max_concurrency=1, duration_seconds=0.0)


def test_stress_tester_rejects_past_limit() -> None:
    acquired = 0
    released = 0

    def acquire() -> None:
        nonlocal acquired
        acquired += 1
        if acquired > 3:
            from app.reliability import ConcurrencyExceeded

            raise ConcurrencyExceeded("cap reached")

    def release() -> None:
        nonlocal released
        released += 1

    tester = StressTester(acquire=acquire, release=release, max_attempts=20)
    result = tester.run()
    assert result.accepted == 3
    assert result.rejected == 17
    assert result.first_rejection_at == 4
    assert result.accepted_after_rejection == 0
    assert released == 3


def test_stress_tester_allows_recovery_after_rejection() -> None:
    state = {"open": True}

    def acquire() -> None:
        if not state["open"]:
            from app.reliability import ConcurrencyExceeded

            raise ConcurrencyExceeded("closed")

    # First 5 accepted, then close, then remaining rejected
    calls = 0

    def acquire2() -> None:
        nonlocal calls
        calls += 1
        if calls > 5:
            state["open"] = False
            from app.reliability import ConcurrencyExceeded

            raise ConcurrencyExceeded("closed")

    tester2 = StressTester(acquire=acquire2, release=None, max_attempts=10)
    result2 = tester2.run()
    assert result2.accepted == 5
    assert result2.rejected == 5
    assert result2.first_rejection_at == 6


def test_benchmark_summary_aggregates() -> None:
    r1 = BenchmarkResult(
        name="a", duration_seconds=1.0, total_requests=100, successful_requests=90,
        failed_requests=10, rejected_requests=0, throughput_requests_per_second=100.0,
        latency_p50_ms=10.0, latency_p95_ms=20.0, latency_p99_ms=30.0,
        latency_max_ms=50.0, error_rate=0.1, rejection_rate=0.0,
    )
    r2 = BenchmarkResult(
        name="b", duration_seconds=2.0, total_requests=200, successful_requests=180,
        failed_requests=10, rejected_requests=10, throughput_requests_per_second=100.0,
        latency_p50_ms=12.0, latency_p95_ms=22.0, latency_p99_ms=32.0,
        latency_max_ms=60.0, error_rate=0.05, rejection_rate=0.05,
    )
    summary = benchmark_summary([r1, r2])
    assert summary["benchmark_count"] == 2
    assert summary["total_requests"] == 300
    assert summary["total_successful"] == 270
    assert summary["total_failed"] == 20
    assert summary["total_rejected"] == 10
    assert summary["aggregate_error_rate"] == round(20 / 300, 6)
    assert summary["aggregate_rejection_rate"] == round(10 / 300, 6)
    assert summary["synthetic_only"] is True
    assert summary["clinical_use_authorized"] is False


def test_benchmark_summary_empty() -> None:
    summary = benchmark_summary([])
    assert summary["benchmark_count"] == 0
    assert summary["synthetic_only"] is True
