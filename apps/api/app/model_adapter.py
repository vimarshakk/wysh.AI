"""Standardized runtime adapter architecture for Wysh AI.

Adapters are keyed by a registered model's *runtime_reference* (not a
hardcoded model name or Settings field). New compatible models using an
existing adapter require configuration changes only.
"""

from __future__ import annotations

import abc
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, TypeVar
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from .model_registry import ModelEntry, ModelProvider

T = TypeVar("T", bound=BaseModel)
MAX_PROVIDER_OUTPUT_TOKENS = 512
MAX_PROVIDER_REQUEST_BYTES = 64 * 1024
MAX_PROVIDER_RESPONSE_BYTES = 1024 * 1024


@dataclass(frozen=True)
class AdapterTelemetry:
    request_id: str
    provider: str
    model: str  # runtime_reference
    status: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    schema_validated: bool = False
    retry_count: int = 0


class AdapterError(RuntimeError):
    def __init__(self, provider: str, classification: str, message: str, *, telemetry: AdapterTelemetry | None = None):
        super().__init__(f"{provider}:{classification}: {message}")
        self.provider = provider
        self.classification = classification
        self.telemetry = telemetry


def _json_request(url: str, payload: dict[str, Any], headers: dict[str, str], timeout_ms: int) -> dict[str, Any]:
    encoded_payload = json.dumps(payload).encode("utf-8")
    if len(encoded_payload) > MAX_PROVIDER_REQUEST_BYTES:
        raise AdapterError("http", "request_too_large", "provider request exceeds the bounded payload limit")
    request = urllib.request.Request(
        url,
        data=encoded_payload,
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_ms / 1000) as response:
            raw_bytes = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
            if len(raw_bytes) > MAX_PROVIDER_RESPONSE_BYTES:
                raise AdapterError("http", "response_too_large", "provider response exceeds the bounded payload limit")
            raw = raw_bytes.decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise AdapterError("http", "http_error", f"HTTP {exc.code}") from None
    except TimeoutError:
        raise AdapterError("http", "timeout", "request timed out") from None
    except urllib.error.URLError:
        raise AdapterError("http", "unavailable", "provider endpoint unavailable") from None
    except json.JSONDecodeError:
        raise AdapterError("http", "invalid_response", "provider returned invalid JSON") from None


class ModelAdapter(abc.ABC):
    """Abstract runtime adapter. Bound to a single ModelEntry."""

    @property
    @abc.abstractmethod
    def provider(self) -> ModelProvider:
        ...

    @property
    @abc.abstractmethod
    def runtime_reference(self) -> str:
        ...

    @abc.abstractmethod
    def ready(self) -> bool:
        ...

    @abc.abstractmethod
    def health(self) -> dict[str, Any]:
        ...

    @abc.abstractmethod
    def infer(self, prompt: str, output_schema: type[T], *, system_prompt: str | None = None) -> tuple[T, AdapterTelemetry]:
        ...

    @abc.abstractmethod
    def validate_artifact(self, expected_digest: str | None = None) -> bool:
        ...


class AdapterRegistry:
    """Registry of adapter factories by provider."""

    def __init__(self) -> None:
        self._factories: dict[ModelProvider, type[ModelAdapter]] = {}

    def register(self, provider: ModelProvider, factory: type[ModelAdapter]) -> None:
        self._factories[provider] = factory

    def create(self, provider: ModelProvider, entry: ModelEntry) -> ModelAdapter:
        factory = self._factories.get(provider)
        if factory is None:
            raise AdapterError(provider.value, "unsupported_provider", "no adapter registered for provider")
        return factory(entry)


class OllamaAdapter(ModelAdapter):
    """Ollama local runtime adapter (chat + tags inventory)."""

    def __init__(self, entry: ModelEntry):
        self._entry = entry
        self._base_url = "http://127.0.0.1:11434"

    @property
    def provider(self) -> ModelProvider:
        return ModelProvider.OLLAMA

    @property
    def runtime_reference(self) -> str:
        return self._entry.runtime_reference

    def ready(self) -> bool:
        try:
            request = urllib.request.Request(f"{self._base_url}/api/tags", method="GET")
            with urllib.request.urlopen(request, timeout=10) as response:
                if response.status != 200:
                    return False
                body = json.loads(response.read(MAX_PROVIDER_RESPONSE_BYTES + 1).decode("utf-8"))
                return any(
                    item.get("name") == self._entry.runtime_reference or item.get("model") == self._entry.runtime_reference
                    for item in body.get("models", [])
                )
        except (OSError, TimeoutError, json.JSONDecodeError, AttributeError):
            return False

    def health(self) -> dict[str, Any]:
        return {"provider": "ollama", "runtime_reference": self.runtime_reference, "ready": self.ready()}

    def infer(self, prompt: str, output_schema: type[T], *, system_prompt: str | None = None) -> tuple[T, AdapterTelemetry]:
        schema = output_schema.model_json_schema()
        payload: dict[str, Any] = {
            "model": self._entry.runtime_reference,
            "messages": ([{"role": "system", "content": system_prompt}] if system_prompt else [])
            + [{"role": "user", "content": prompt}],
            "format": schema,
            "stream": False,
            "options": {"temperature": 0, "num_predict": MAX_PROVIDER_OUTPUT_TOKENS},
        }
        url = f"{self._base_url}/api/chat"
        return self._infer_with_retries("ollama", self.runtime_reference, url, payload, {}, self._extract, output_schema)

    @staticmethod
    def _extract(data: dict[str, Any]) -> tuple[str, int | None, int | None]:
        message = data.get("message", {})
        return message["content"], data.get("prompt_eval_count"), data.get("eval_count")

    def validate_artifact(self, expected_digest: str | None = None) -> bool:
        import re

        try:
            request = urllib.request.Request(f"{self._base_url}/api/tags", method="GET")
            with urllib.request.urlopen(request, timeout=10) as response:
                body = json.loads(response.read(MAX_PROVIDER_RESPONSE_BYTES + 1).decode("utf-8"))
            for item in body.get("models", []):
                if item.get("name") == self.runtime_reference or item.get("model") == self.runtime_reference:
                    digest = item.get("digest", "")
                    if not digest.startswith("sha256:"):
                        digest = "sha256:" + digest
                    if expected_digest is not None:
                        return re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is not None and digest == expected_digest
                    return re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is not None
            return False
        except (OSError, TimeoutError, json.JSONDecodeError, AttributeError):
            return False

    def _infer_with_retries(
        self,
        provider: str,
        model: str,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        extract: Any,
        output_schema: type[T],
    ) -> tuple[T, AdapterTelemetry]:
        if len(json.dumps(payload).encode("utf-8")) > MAX_PROVIDER_REQUEST_BYTES:
            raise AdapterError(provider, "request_too_large", "provider request exceeds the bounded payload limit")
        request_id = str(uuid4())
        last_error: AdapterError | None = None
        for attempt in range(3):
            started = time.perf_counter()
            try:
                data = _json_request(url, payload, headers, 120000)
                text, prompt_tokens, completion_tokens = extract(data)
                parsed = output_schema.model_validate_json(text)
                telemetry = AdapterTelemetry(
                    request_id,
                    provider,
                    model,
                    "success",
                    int((time.perf_counter() - started) * 1000),
                    prompt_tokens,
                    completion_tokens,
                    True,
                    attempt,
                )
                return parsed, telemetry
            except ValidationError:
                raise AdapterError(provider, "schema_validation", "provider output failed schema validation") from None
            except AdapterError as exc:
                last_error = AdapterError(provider, exc.classification, str(exc).split(": ", 2)[-1])
                if exc.classification not in {"timeout", "unavailable", "http_error"} or attempt >= 2:
                    break
                time.sleep(min(0.05 * (2**attempt), 0.5))
            except (KeyError, TypeError, ValueError):
                raise AdapterError(provider, "invalid_response", "provider response did not contain expected content") from None
        raise last_error or AdapterError(provider, "unknown", "provider request failed")


class OpenAICompatibleAdapter(ModelAdapter):
    """OpenAI-compatible runtime adapter (vLLM, llama.cpp, NIM, Triton, etc.)."""

    def __init__(self, entry: ModelEntry):
        self._entry = entry
        self._base_url = "http://127.0.0.1:11434/v1"
        self._path = "/v1/chat/completions"
        self._api_key: str | None = None

    @property
    def provider(self) -> ModelProvider:
        return ModelProvider.OPENAI_COMPATIBLE

    @property
    def runtime_reference(self) -> str:
        return self._entry.runtime_reference

    def ready(self) -> bool:
        try:
            request = urllib.request.Request(
                f"{self._base_url}/models",
                headers={"Authorization": f"Bearer {self._api_key}"} if self._api_key else {},
                method="GET",
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                if response.status != 200:
                    return False
                body = json.loads(response.read(MAX_PROVIDER_RESPONSE_BYTES + 1).decode("utf-8"))
                model_ids = {str(item.get("id")) for item in body.get("data", []) if isinstance(item, dict) and item.get("id")}
                return self.runtime_reference in model_ids
        except (OSError, TimeoutError, json.JSONDecodeError, AttributeError, TypeError):
            return False

    def health(self) -> dict[str, Any]:
        return {"provider": "openai-compatible", "runtime_reference": self.runtime_reference, "ready": self.ready()}

    def infer(self, prompt: str, output_schema: type[T], *, system_prompt: str | None = None) -> tuple[T, AdapterTelemetry]:
        schema_name = output_schema.__name__.lower()
        payload = {
            "model": self.runtime_reference,
            "messages": ([{"role": "system", "content": system_prompt}] if system_prompt else [])
            + [{"role": "user", "content": prompt}],
            "temperature": 0,
            "stream": False,
            "max_tokens": MAX_PROVIDER_OUTPUT_TOKENS,
            "response_format": {"type": "json_schema", "json_schema": {"name": schema_name, "strict": True, "schema": output_schema.model_json_schema()}},
        }
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        url = f"{self._base_url}{self._path}"
        return self._infer_with_retries("openai-compatible", self.runtime_reference, url, payload, headers, self._extract, output_schema)

    @staticmethod
    def _extract(data: dict[str, Any]) -> tuple[str, int | None, int | None]:
        message = data["choices"][0]["message"]
        usage = data.get("usage", {})
        return message["content"], usage.get("prompt_tokens"), usage.get("completion_tokens")

    def validate_artifact(self, expected_digest: str | None = None) -> bool:
        # OpenAI-compatible endpoints do not expose artifact digests; validation
        # is limited to runtime reachability.
        return self.ready()

    def _infer_with_retries(
        self,
        provider: str,
        model: str,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        extract: Any,
        output_schema: type[T],
    ) -> tuple[T, AdapterTelemetry]:
        if len(json.dumps(payload).encode("utf-8")) > MAX_PROVIDER_REQUEST_BYTES:
            raise AdapterError(provider, "request_too_large", "provider request exceeds the bounded payload limit")
        request_id = str(uuid4())
        last_error: AdapterError | None = None
        for attempt in range(3):
            started = time.perf_counter()
            try:
                data = _json_request(url, payload, headers, 120000)
                text, prompt_tokens, completion_tokens = extract(data)
                parsed = output_schema.model_validate_json(text)
                telemetry = AdapterTelemetry(
                    request_id,
                    provider,
                    model,
                    "success",
                    int((time.perf_counter() - started) * 1000),
                    prompt_tokens,
                    completion_tokens,
                    True,
                    attempt,
                )
                return parsed, telemetry
            except ValidationError:
                raise AdapterError(provider, "schema_validation", "provider output failed schema validation") from None
            except AdapterError as exc:
                last_error = AdapterError(provider, exc.classification, str(exc).split(": ", 2)[-1])
                if exc.classification not in {"timeout", "unavailable", "http_error"} or attempt >= 2:
                    break
                time.sleep(min(0.05 * (2**attempt), 0.5))
            except (KeyError, TypeError, ValueError):
                raise AdapterError(provider, "invalid_response", "provider response did not contain expected content") from None
        raise last_error or AdapterError(provider, "unknown", "provider request failed")


def build_default_adapter_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register(ModelProvider.OLLAMA, OllamaAdapter)
    registry.register(ModelProvider.OPENAI_COMPATIBLE, OpenAICompatibleAdapter)
    return registry
