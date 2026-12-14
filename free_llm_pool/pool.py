"""The pool router: try providers in priority order, fail over on error.

Only the Python standard library is used; HTTP goes through
``urllib.request``. The HTTP layer can be swapped out by passing a
``transport`` callable, which is how the unit tests mock the network.

A transport is called as ``transport(url, headers, payload, timeout)``
where ``payload`` is a JSON-serialisable dict, and must return the parsed
JSON response as a dict. It signals failure by raising
:class:`TransportError` (or ``TimeoutError`` / ``OSError``).
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Mapping, Optional

from .errors import (
    AllProvidersFailedError,
    NoProviderConfiguredError,
    ProviderFailure,
    UnknownProviderError,
)
from .providers import PRESETS_BY_NAME, PROVIDER_PRESETS, ProviderConfig

DEFAULT_TIMEOUT = 30.0
TIMEOUT_ENV_VAR = "FREE_LLM_POOL_TIMEOUT"

Transport = Callable[[str, dict, dict, float], dict]


class TransportError(Exception):
    """An HTTP-level failure from one provider.

    ``status`` is the HTTP status code when the provider answered with an
    error status, otherwise ``None`` (network error, timeout, bad JSON...).
    """

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class ChatResult:
    """A successful reply plus which provider actually produced it."""

    content: str
    provider: str
    model: str
    raw: dict = field(default_factory=dict, repr=False)


def _urllib_transport(url: str, headers: dict, payload: dict, timeout: float) -> dict:
    """Default transport: POST JSON with urllib, return parsed JSON."""
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # Read a short excerpt of the error body for a useful message,
        # but never echo request headers (they contain the API key).
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace").strip()[:300]
        except Exception:
            pass
        message = f"HTTP {exc.code}"
        if detail:
            message = f"{message}: {detail}"
        raise TransportError(message, status=exc.code) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise TransportError(f"timed out after {timeout:g}s") from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise TransportError(f"timed out after {timeout:g}s") from exc
        raise TransportError(f"network error: {reason}") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TransportError("provider returned invalid JSON") from exc
    if not isinstance(parsed, dict):
        raise TransportError("provider returned a non-object JSON response")
    return parsed


def _parse_timeout(value: Optional[str], fallback: float) -> float:
    if value is None or not str(value).strip():
        return fallback
    try:
        parsed = float(value)
    except ValueError:
        return fallback
    return parsed if parsed > 0 else fallback


class Pool:
    """Route chat requests across free-tier providers with failover.

    With no arguments, providers are built from the environment: every
    preset whose API-key variable is set joins the pool, in preset
    priority order.

    Example::

        from free_llm_pool import Pool

        pool = Pool()
        print(pool.chat("用一句话介绍你自己"))
    """

    def __init__(
        self,
        providers: Optional[list[ProviderConfig]] = None,
        *,
        env: Optional[Mapping[str, str]] = None,
        timeout: Optional[float] = None,
        transport: Optional[Transport] = None,
    ) -> None:
        self._transport: Transport = transport or _urllib_transport
        if providers is not None:
            self._providers = list(providers)
        else:
            self._providers = self._providers_from_env(
                os.environ if env is None else env, timeout
            )

    # -- construction ----------------------------------------------------

    @staticmethod
    def _providers_from_env(
        env: Mapping[str, str], timeout: Optional[float]
    ) -> list[ProviderConfig]:
        default_timeout = (
            timeout
            if timeout is not None
            else _parse_timeout(env.get(TIMEOUT_ENV_VAR), DEFAULT_TIMEOUT)
        )
        configured: list[ProviderConfig] = []
        for preset in PROVIDER_PRESETS:
            api_key = (env.get(preset.env_var) or "").strip()
            if not api_key:
                continue
            # Per-provider timeout override, e.g. FREE_LLM_POOL_GROQ_TIMEOUT.
            per_provider = env.get(f"FREE_LLM_POOL_{preset.name.upper()}_TIMEOUT")
            configured.append(
                ProviderConfig(
                    name=preset.name,
                    display_name=preset.display_name,
                    base_url=preset.base_url,
                    model=preset.default_model,
                    api_key=api_key,
                    timeout=_parse_timeout(per_provider, default_timeout),
                )
            )
        return configured

    # -- introspection ----------------------------------------------------

    @property
    def providers(self) -> list[ProviderConfig]:
        """Configured providers, in the order they will be tried."""
        return list(self._providers)

    @property
    def provider_names(self) -> list[str]:
        return [p.name for p in self._providers]

    # -- chat -------------------------------------------------------------

    def chat(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
        temperature: Optional[float] = None,
    ) -> str:
        """Send one prompt and return the reply text.

        Providers are tried in priority order; HTTP 429/5xx, timeouts and
        other per-provider failures fail over to the next provider.
        """
        return self.chat_result(
            prompt,
            system=system,
            provider=provider,
            model=model,
            timeout=timeout,
            temperature=temperature,
        ).content

    def chat_result(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
        temperature: Optional[float] = None,
    ) -> ChatResult:
        """Like :meth:`chat`, but also reports provider/model and raw JSON."""
        if not prompt or not prompt.strip():
            raise ValueError("prompt must not be empty")
        candidates = self._select(provider)

        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        failures: list[ProviderFailure] = []
        for config in candidates:
            effective_model = model or config.model
            payload: dict = {"model": effective_model, "messages": messages}
            if temperature is not None:
                payload["temperature"] = temperature
            headers = {
                "Authorization": f"Bearer {config.api_key}",
                "Content-Type": "application/json",
            }
            effective_timeout = timeout if timeout is not None else config.timeout
            try:
                response = self._transport(
                    config.chat_completions_url,
                    headers,
                    payload,
                    effective_timeout,
                )
                content = self._extract_content(response)
            except TransportError as exc:
                failures.append(ProviderFailure(config.name, str(exc)))
                continue
            except (TimeoutError, socket.timeout):
                failures.append(
                    ProviderFailure(
                        config.name, f"timed out after {effective_timeout:g}s"
                    )
                )
                continue
            except OSError as exc:
                failures.append(ProviderFailure(config.name, f"network error: {exc}"))
                continue
            return ChatResult(
                content=content,
                provider=config.name,
                model=effective_model,
                raw=response,
            )
        raise AllProvidersFailedError(failures)

    # -- internals ----------------------------------------------------------

    def _select(self, provider: Optional[str]) -> list[ProviderConfig]:
        if provider is not None:
            name = provider.strip().lower()
            if name not in PRESETS_BY_NAME and all(
                p.name != name for p in self._providers
            ):
                known = ", ".join(p.name for p in PROVIDER_PRESETS)
                raise UnknownProviderError(
                    f"unknown provider {provider!r}; known providers: {known}"
                )
            for config in self._providers:
                if config.name == name:
                    return [config]
            preset = PRESETS_BY_NAME[name]
            raise NoProviderConfiguredError(
                f"provider {name!r} is not configured: "
                f"set the {preset.env_var} environment variable first"
            )
        if not self._providers:
            env_vars = ", ".join(p.env_var for p in PROVIDER_PRESETS)
            raise NoProviderConfiguredError(
                "no provider is configured: set at least one API key "
                f"environment variable ({env_vars}); see .env.example"
            )
        return list(self._providers)

    @staticmethod
    def _extract_content(response: dict) -> str:
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise TransportError(
                "unexpected response shape (no choices[0].message.content)"
            ) from exc
        if not isinstance(content, str):
            raise TransportError("unexpected response shape (content is not text)")
        return content
