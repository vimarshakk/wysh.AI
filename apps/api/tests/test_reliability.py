"""Tests for app.reliability: rate limiting, circuit breakers, concurrency.

All runtime evidence is synthetic; no clinical use is claimed.
"""

import asyncio

import pytest

from app.reliability import (
    CircuitBreaker,
    CircuitOpen,
    ConcurrencyExceeded,
    ConcurrencyLimiter,
    RateLimited,
    ReliabilityConfig,
    ReliabilityController,
    TokenBucket,
)
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _run(coro):
    return asyncio.run(coro)


def test_token_bucket_consumes_and_refills():
    bucket = TokenBucket(max_tokens=3.0, refill_per_second=3.0)
    assert _run(bucket.consume(1)) is True
    assert _run(bucket.consume(1)) is True
    assert _run(bucket.consume(1)) is True
    assert _run(bucket.consume(1)) is False


def test_token_bucket_rejects_invalid_configuration():
    with pytest.raises(ValueError):
        TokenBucket(max_tokens=0, refill_per_second=1.0)
    with pytest.raises(ValueError):
        TokenBucket(max_tokens=1.0, refill_per_second=-1.0)


def test_circuit_breaker_starts_closed_and_records_failures():
    circuit = CircuitBreaker(failure_threshold=2, recovery_timeout_seconds=30.0, half_open_max_calls=1)
    assert circuit.state == CircuitBreaker.CLOSED
    assert circuit.failures == 0


def test_circuit_breaker_opens_after_threshold_and_is_fail_closed():
    circuit = CircuitBreaker(failure_threshold=2, recovery_timeout_seconds=30.0, half_open_max_calls=1)

    def fail():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _run(circuit.call(fail))
    assert circuit.failures == 1
    assert circuit.state == CircuitBreaker.CLOSED

    with pytest.raises(RuntimeError):
        _run(circuit.call(fail))
    assert circuit.failures == 2
    assert circuit.state == CircuitBreaker.OPEN

    # Open circuit rejects new calls fail-closed without invoking func.
    calls = []

    def guarded():
        calls.append(1)
        return "ok"

    with pytest.raises(CircuitOpen):
        _run(circuit.call(guarded))
    assert calls == []


def test_circuit_breaker_recovers_through_half_open():
    circuit = CircuitBreaker(failure_threshold=1, recovery_timeout_seconds=0.01, half_open_max_calls=1)

    def fail():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _run(circuit.call(fail))
    assert circuit.state == CircuitBreaker.OPEN

    # Wait out recovery timeout; half-open admits one trial call.
    import time as _time

    _time.sleep(0.02)

    def succeed():
        return "recovered"

    result = _run(circuit.call(succeed))
    assert result == "recovered"
    assert circuit.state == CircuitBreaker.CLOSED


def test_concurrency_limiter_caps_in_flight():
    limiter = ConcurrencyLimiter(max_in_flight=1)
    assert _run(limiter.acquire()) is True
    assert _run(limiter.acquire()) is False
    limiter.release()
    assert _run(limiter.acquire()) is True
    limiter.release()


def test_controller_execute_permissive_defaults_do_not_reject():
    controller = ReliabilityController(ReliabilityConfig())
    result = _run(controller.execute("tenant-1", "key-1", lambda: "ok"))
    assert result == "ok"


def test_controller_rate_limits_when_enabled():
    controller = ReliabilityController(
        ReliabilityConfig(rate_limit_enabled=True, rate_max_tokens=1, rate_refill_per_second=0.0)
    )
    assert _run(controller.execute("tenant-1", "key-1", lambda: "first")) == "first"
    with pytest.raises(RateLimited):
        _run(controller.execute("tenant-1", "key-1", lambda: "second"))


def test_controller_circuit_breaker_is_fail_closed():
    controller = ReliabilityController(
        ReliabilityConfig(
            circuit_failure_threshold=1,
            circuit_recovery_timeout_seconds=60.0,
            circuit_half_open_max_calls=1,
        )
    )

    def fail():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _run(controller.execute("tenant-1", "key-1", fail))
    # Circuit now open; subsequent executions reject fail-closed.
    with pytest.raises(CircuitOpen):
        _run(controller.execute("tenant-1", "key-1", lambda: "ok"))


def test_controller_concurrency_cap_rejects_excess():
    controller = ReliabilityController(
        ReliabilityConfig(concurrency_max_in_flight=1)
    )

    acquired = []

    async def hold():
        acquired.append(1)
        await asyncio.sleep(0.05)
        return "held"

    # Manually exhaust the semaphore to simulate in-flight requests.
    _run(controller._concurrency.acquire())
    with pytest.raises(ConcurrencyExceeded):
        _run(controller.execute("tenant-1", "key-1", hold))
    controller._concurrency.release()


def test_controller_status_is_redacted_and_synthetic_only():
    controller = ReliabilityController(ReliabilityConfig(rate_limit_enabled=True, rate_max_tokens=10))
    status = controller.status()
    assert status["synthetic_only"] is True
    assert status["clinical_use_authorized"] is False
    assert status["rate_limit_enabled"] is True
    assert "circuits" in status


def test_config_defaults_are_permissive():
    config = ReliabilityConfig()
    assert config.rate_limit_enabled is False
    assert config.concurrency_max_in_flight == 1000
    assert config.circuit_failure_threshold == 5


def test_invalid_circuit_configuration_rejected():
    with pytest.raises(ValueError):
        CircuitBreaker(failure_threshold=0, recovery_timeout_seconds=30.0, half_open_max_calls=1)
    with pytest.raises(ValueError):
        CircuitBreaker(failure_threshold=1, recovery_timeout_seconds=0.0, half_open_max_calls=1)
    with pytest.raises(ValueError):
        CircuitBreaker(failure_threshold=1, recovery_timeout_seconds=30.0, half_open_max_calls=0)


def test_reliability_status_endpoint_is_redacted_and_synthetic_only():
    settings = Settings()
    client = TestClient(create_app(settings))
    response = client.get("/v1/reliability/status")
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert "circuits" in body
    assert body["rate_limit_enabled"] is False
