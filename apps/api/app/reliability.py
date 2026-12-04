"""Runtime reliability controls for the wysh.AI API plane.

Provides per-tenant rate limiting, fail-closed circuit breakers, and in-flight
concurrency caps. Synthetic-only engineering infrastructure; no clinical use.

This module is intentionally dependency-free (Python standard library only) so it
can be audited and reviewed without introducing new supply-chain surface.
"""

from __future__ import annotations

import asyncio
import inspect
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional


class ReliabilityError(RuntimeError):
    """Base error for reliability control rejections."""


class RateLimited(ReliabilityError):
    """Request rejected by the per-tenant token bucket."""


class CircuitOpen(ReliabilityError):
    """Request rejected because the circuit breaker is open (fail-closed)."""


class ConcurrencyExceeded(ReliabilityError):
    """Request rejected because the in-flight concurrency cap is reached."""


@dataclass(frozen=True)
class ReliabilityConfig:
    """Controls for rate limiting, circuit breakers, and concurrency.

    All defaults are permissive so existing behavior is unchanged unless an
    operator explicitly enables stricter bounds.
    """

    rate_limit_enabled: bool = False
    rate_max_tokens: int = 0
    rate_refill_per_second: float = 0.0
    concurrency_max_in_flight: int = 1000
    circuit_failure_threshold: int = 5
    circuit_recovery_timeout_seconds: float = 30.0
    circuit_half_open_max_calls: int = 3


class TokenBucket:
    """Async token bucket for per-tenant rate limiting."""

    def __init__(self, *, max_tokens: float, refill_per_second: float) -> None:
        if max_tokens <= 0 or refill_per_second < 0:
            raise ValueError("token bucket requires positive max_tokens and non-negative refill_per_second")
        self._max_tokens = float(max_tokens)
        self._refill_per_second = float(refill_per_second)
        self._tokens = float(max_tokens)
        self._updated_at = time.monotonic()
        self._lock = asyncio.Lock()

    async def consume(self, tokens: int = 1) -> bool:
        if tokens <= 0:
            return True
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._updated_at
            self._updated_at = now
            self._tokens = min(self._max_tokens, self._tokens + elapsed * self._refill_per_second)
            if self._tokens >= float(tokens):
                self._tokens -= float(tokens)
                return True
            return False


class CircuitBreaker:
    """Fail-closed circuit breaker with closed / open / half-open states.

    Calls are rejected while open. After the recovery timeout the circuit
    enters half-open and admits a bounded number of trial calls before
    re-closing on success or re-opening on failure.
    """

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

    def __init__(
        self,
        *,
        failure_threshold: int,
        recovery_timeout_seconds: float,
        half_open_max_calls: int,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if recovery_timeout_seconds <= 0:
            raise ValueError("recovery_timeout_seconds must be > 0")
        if half_open_max_calls < 1:
            raise ValueError("half_open_max_calls must be >= 1")
        self._failure_threshold = failure_threshold
        self._recovery_timeout_seconds = recovery_timeout_seconds
        self._half_open_max_calls = half_open_max_calls
        self._state = self.CLOSED
        self._failures = 0
        self._opened_at: Optional[float] = None
        self._half_open_calls = 0
        self._lock = asyncio.Lock()

    @property
    def state(self) -> str:
        return self._state

    @property
    def failures(self) -> int:
        return self._failures

    async def _attempt(self) -> bool:
        """Return True if a call may proceed; raise CircuitOpen otherwise."""
        now = time.monotonic()
        if self._state == self.OPEN:
            if self._opened_at is not None and now - self._opened_at >= self._recovery_timeout_seconds:
                self._state = self.HALF_OPEN
                self._half_open_calls = 0
                return True
            raise CircuitOpen("circuit breaker is open")
        if self._state == self.HALF_OPEN:
            if self._half_open_calls >= self._half_open_max_calls:
                raise CircuitOpen("circuit breaker half-open capacity reached")
            self._half_open_calls += 1
            return True
        return True

    async def _record_success(self) -> None:
        if self._state == self.HALF_OPEN:
            self._state = self.CLOSED
            self._failures = 0
            self._opened_at = None
        else:
            self._failures = max(0, self._failures - 1)

    async def _record_failure(self) -> None:
        self._failures += 1
        if self._state == self.HALF_OPEN or self._failures >= self._failure_threshold:
            self._state = self.OPEN
            self._opened_at = time.monotonic()
            self._half_open_calls = 0

    async def call(self, func: Callable[[], Any]) -> Any:
        if not await self._attempt():
            raise CircuitOpen("circuit breaker is open")
        try:
            if inspect.iscoroutinefunction(func):
                result = await func()
            else:
                result = func()
        except Exception:
            await self._record_failure()
            raise
        await self._record_success()
        return result


class ConcurrencyLimiter:
    """Bounds the number of in-flight requests."""

    def __init__(self, *, max_in_flight: int) -> None:
        if max_in_flight < 1:
            raise ValueError("max_in_flight must be >= 1")
        self._semaphore = asyncio.Semaphore(max_in_flight)
        self._max_in_flight = max_in_flight

    @property
    def max_in_flight(self) -> int:
        return self._max_in_flight

    async def acquire(self) -> bool:
        # Non-blocking acquire; return False if at capacity.
        if self._semaphore._value <= 0:  # type: ignore[attr-defined]
            return False
        await self._semaphore.acquire()
        return True

    def release(self) -> None:
        self._semaphore.release()


class ReliabilityController:
    """Composes rate limiting, circuit breaking, and concurrency control."""

    def __init__(self, config: ReliabilityConfig) -> None:
        self._config = config
        self._buckets: dict[str, TokenBucket] = {}
        self._bucket_locks: dict[str, asyncio.Lock] = {}
        self._circuits: dict[str, CircuitBreaker] = {}
        self._circuit_locks: dict[str, asyncio.Lock] = {}
        self._concurrency = ConcurrencyLimiter(max_in_flight=config.concurrency_max_in_flight)
        self._controller_lock = asyncio.Lock()

    @property
    def config(self) -> ReliabilityConfig:
        return self._config

    @property
    def concurrency_max_in_flight(self) -> int:
        return self._concurrency.max_in_flight

    def _bucket_for(self, key: str) -> TokenBucket:
        if key not in self._buckets:
            self._buckets[key] = TokenBucket(
                max_tokens=float(self._config.rate_max_tokens),
                refill_per_second=self._config.rate_refill_per_second,
            )
        return self._buckets[key]

    def _circuit_for(self, key: str) -> CircuitBreaker:
        if key not in self._circuits:
            self._circuits[key] = CircuitBreaker(
                failure_threshold=self._config.circuit_failure_threshold,
                recovery_timeout_seconds=self._config.circuit_recovery_timeout_seconds,
                half_open_max_calls=self._config.circuit_half_open_max_calls,
            )
        return self._circuits[key]

    async def check_rate(self, tenant_id: str) -> None:
        if not self._config.rate_limit_enabled:
            return
        bucket = self._bucket_for(tenant_id)
        if not await bucket.consume(1):
            raise RateLimited(f"rate limit exceeded for tenant {tenant_id}")

    async def check_circuit(self, key: str) -> CircuitBreaker:
        circuit = self._circuit_for(key)
        # Probe state without executing; call() enforces the open check.
        return circuit

    async def execute(self, tenant_id: str, key: str, func: Callable[[], Any]) -> Any:
        if not self._config.rate_limit_enabled:
            pass
        else:
            await self.check_rate(tenant_id)
        if self._concurrency._semaphore._value <= 0:  # type: ignore[attr-defined]
            raise ConcurrencyExceeded("in-flight concurrency cap reached")
        await self._concurrency.acquire()
        try:
            circuit = self._circuit_for(key)
            return await circuit.call(func)
        finally:
            self._concurrency.release()

    def status(self) -> dict[str, Any]:
        return {
            "rate_limit_enabled": self._config.rate_limit_enabled,
            "rate_max_tokens": self._config.rate_max_tokens,
            "rate_refill_per_second": self._config.rate_refill_per_second,
            "concurrency_max_in_flight": self._concurrency.max_in_flight,
            "circuit_failure_threshold": self._config.circuit_failure_threshold,
            "circuit_recovery_timeout_seconds": self._config.circuit_recovery_timeout_seconds,
            "circuit_half_open_max_calls": self._config.circuit_half_open_max_calls,
            "circuits": {
                key: {"state": circuit.state, "failures": circuit.failures}
                for key, circuit in self._circuits.items()
            },
            "synthetic_only": True,
            "clinical_use_authorized": False,
        }


def reliability_config_from_settings(settings: Any) -> ReliabilityConfig:
    """Build a ReliabilityConfig from Settings, defaulting to permissive."""
    return ReliabilityConfig(
        rate_limit_enabled=bool(getattr(settings, "reliability_rate_limit_enabled", False)),
        rate_max_tokens=int(getattr(settings, "reliability_rate_max_tokens", 0) or 0),
        rate_refill_per_second=float(getattr(settings, "reliability_rate_refill_per_second", 0.0) or 0.0),
        concurrency_max_in_flight=int(getattr(settings, "reliability_concurrency_max_in_flight", 1000) or 1000),
        circuit_failure_threshold=int(getattr(settings, "reliability_circuit_failure_threshold", 5) or 5),
        circuit_recovery_timeout_seconds=float(getattr(settings, "reliability_circuit_recovery_timeout_seconds", 30.0) or 30.0),
        circuit_half_open_max_calls=int(getattr(settings, "reliability_circuit_half_open_max_calls", 3) or 3),
    )
