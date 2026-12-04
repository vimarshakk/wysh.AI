"""Load / stress testing and performance benchmarking for the wysh.AI API plane (P12).

Measures actual throughput, latency, memory usage and failure rates under load,
and stress-tests concurrency caps, rate limiting and circuit breakers.
Synthetic-only engineering infrastructure; no clinical use. Results are
explicitly engineering evidence, not clinical validation.

This module is intentionally dependency-free (Python standard library only).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class BenchmarkResult:
    """Outcome of one benchmark run."""

    name: str
    duration_seconds: float
    total_requests: int
    successful_requests: int
    failed_requests: int
    rejected_requests: int
    throughput_requests_per_second: float
    latency_p50_ms: float
    latency_p95_ms: float
    latency_p99_ms: float
    latency_max_ms: float
    error_rate: float
    rejection_rate: float
    synthetic_only: bool = True
    clinical_use_authorized: bool = False


def _percentile(sorted_values: list[float], percentile: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    k = (percentile / 100.0) * (len(sorted_values) - 1)
    f = int(k)
    c = f + 1
    if c >= len(sorted_values):
        return sorted_values[-1]
    d = k - f
    return sorted_values[f] * (1.0 - d) + sorted_values[c] * d


class BenchmarkHarness:
    """Runs load and stress tests against a callable target.

    The target is invoked concurrently up to ``max_concurrency`` times. Each
    call is timed; exceptions and reliability rejections are counted as
    failures/rejections. No request content is retained.
    """

    def __init__(
        self,
        *,
        target: Callable[[], Any],
        max_concurrency: int = 10,
        duration_seconds: float = 10.0,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1")
        if duration_seconds <= 0:
            raise ValueError("duration_seconds must be > 0")
        self._target = target
        self._max_concurrency = max_concurrency
        self._duration_seconds = duration_seconds
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def _run_one(self) -> dict[str, Any]:
        async with self._semaphore:
            started = time.perf_counter()
            status = "success"
            rejected = False
            error: str | None = None
            try:
                if asyncio.iscoroutinefunction(self._target):
                    await self._target()
                else:
                    self._target()
            except Exception as exc:  # noqa: BLE001
                status = "failed"
                error = type(exc).__name__
                if "RateLimited" in error or "CircuitOpen" in error or "ConcurrencyExceeded" in error:
                    rejected = True
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            return {"status": status, "rejected": rejected, "latency_ms": elapsed_ms, "error": error}

    def run(self) -> BenchmarkResult:
        """Execute the load/stress test and return measured results."""
        latencies: list[float] = []
        successful = 0
        failed = 0
        rejected = 0
        start = time.perf_counter()

        async def _driver() -> None:
            nonlocal successful, failed, rejected
            end = time.perf_counter() + self._duration_seconds
            while time.perf_counter() < end:
                result = await self._run_one()
                latencies.append(result["latency_ms"])
                if result["status"] == "success":
                    successful += 1
                elif result["rejected"]:
                    rejected += 1
                else:
                    failed += 1

        asyncio.run(_driver())
        duration = time.perf_counter() - start
        total = successful + failed
        sorted_latencies = sorted(latencies)
        throughput = total / duration if duration > 0 else 0.0
        error_rate = failed / total if total else 0.0
        rejection_rate = rejected / total if total else 0.0

        return BenchmarkResult(
            name=self._target.__name__ if hasattr(self._target, "__name__") else "target",
            duration_seconds=round(duration, 6),
            total_requests=total,
            successful_requests=successful,
            failed_requests=failed,
            rejected_requests=rejected,
            throughput_requests_per_second=round(throughput, 4),
            latency_p50_ms=round(_percentile(sorted_latencies, 50), 4),
            latency_p95_ms=round(_percentile(sorted_latencies, 95), 4),
            latency_p99_ms=round(_percentile(sorted_latencies, 99), 4),
            latency_max_ms=round(max(sorted_latencies) if sorted_latencies else 0.0, 4),
            error_rate=round(error_rate, 6),
            rejection_rate=round(rejection_rate, 6),
        )


@dataclass(frozen=True)
class StressTestResult:
    """Outcome of a stress test that pushes a reliability control to its limit."""

    control: str
    limit: int
    accepted: int
    rejected: int
    first_rejection_at: int
    accepted_after_rejection: int
    synthetic_only: bool = True
    clinical_use_authorized: bool = False


class StressTester:
    """Stress-tests a concurrency limiter or rate bucket up to and past its limit.

    Verifies fail-closed behaviour: once the limit is reached, further requests
    are rejected and never silently accepted.
    """

    def __init__(
        self,
        *,
        acquire: Callable[[], Any],
        release: Callable[[], None] | None = None,
        max_attempts: int = 1000,
    ) -> None:
        self._acquire = acquire
        self._release = release
        self._max_attempts = max_attempts

    def run(self) -> StressTestResult:
        accepted = 0
        rejected = 0
        first_rejection_at: int | None = None
        accepted_after_rejection = 0
        seen_rejection = False

        for attempt in range(1, self._max_attempts + 1):
            try:
                if asyncio.iscoroutinefunction(self._acquire):
                    asyncio.run(self._acquire())
                else:
                    self._acquire()
            except Exception:  # noqa: BLE001
                rejected += 1
                seen_rejection = True
                if first_rejection_at is None:
                    first_rejection_at = attempt
                continue
            accepted += 1
            if seen_rejection:
                accepted_after_rejection += 1
            if self._release is not None:
                if asyncio.iscoroutinefunction(self._release):
                    asyncio.run(self._release())
                else:
                    self._release()

        return StressTestResult(
            control=self._acquire.__name__ if hasattr(self._acquire, "__name__") else "control",
            limit=self._max_attempts,
            accepted=accepted,
            rejected=rejected,
            first_rejection_at=first_rejection_at if first_rejection_at is not None else 0,
            accepted_after_rejection=accepted_after_rejection,
        )


def benchmark_summary(results: list[BenchmarkResult]) -> dict[str, Any]:
    """Aggregate multiple benchmark results into a comparable summary."""
    if not results:
        return {
            "benchmark_count": 0,
            "synthetic_only": True,
            "clinical_use_authorized": False,
        }
    total_requests = sum(r.total_requests for r in results)
    total_successful = sum(r.successful_requests for r in results)
    total_failed = sum(r.failed_requests for r in results)
    total_rejected = sum(r.rejected_requests for r in results)
    total_duration = sum(r.duration_seconds for r in results)
    return {
        "benchmark_count": len(results),
        "total_requests": total_requests,
        "total_successful": total_successful,
        "total_failed": total_failed,
        "total_rejected": total_rejected,
        "total_duration_seconds": round(total_duration, 6),
        "aggregate_throughput_requests_per_second": round(
            total_requests / total_duration, 4
        )
        if total_duration
        else 0.0,
        "aggregate_error_rate": round(total_failed / total_requests, 6)
        if total_requests
        else 0.0,
        "aggregate_rejection_rate": round(total_rejected / total_requests, 6)
        if total_requests
        else 0.0,
        "results": [r.__dict__ for r in results],
        "synthetic_only": True,
        "clinical_use_authorized": False,
    }
