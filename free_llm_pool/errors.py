"""Exception types raised by free-llm-pool."""

from __future__ import annotations

from dataclasses import dataclass


class PoolError(Exception):
    """Base class for all free-llm-pool errors."""


class NoProviderConfiguredError(PoolError):
    """No provider has an API key configured (or the requested one does not)."""


class UnknownProviderError(PoolError):
    """The requested provider name is not a known preset."""


@dataclass
class ProviderFailure:
    """One provider's failure, kept for the aggregated error report."""

    provider: str
    reason: str

    def __str__(self) -> str:
        return f"{self.provider}: {self.reason}"


class AllProvidersFailedError(PoolError):
    """Every configured provider was tried and every one failed."""

    def __init__(self, failures: list[ProviderFailure]) -> None:
        self.failures = failures
        detail = "; ".join(str(f) for f in failures)
        super().__init__(
            f"all {len(failures)} provider(s) failed: {detail}"
        )
