"""Our own provider error types.

Adapters catch their SDK's exceptions and re-raise one of these, so business
logic never depends on a provider SDK's error classes.
"""


class ProviderError(Exception):
    """Something went wrong calling a provider (network, 5xx, bad output...)."""

    def __init__(self, provider: str, message: str):
        self.provider = provider
        super().__init__(f"[{provider}] {message}")


class ProviderTimeout(ProviderError):
    """The provider did not answer within its configured timeout."""


class ProviderRejected(ProviderError):
    """The provider refused the request (safety filter, invalid input, policy)."""


class AllProvidersFailed(Exception):
    """Every provider in the fallback chain failed. Callers degrade gracefully."""

    def __init__(self, operation: str, errors: list[ProviderError]):
        self.operation = operation
        self.errors = errors
        summary = "; ".join(str(e) for e in errors) or "no providers configured"
        super().__init__(f"{operation}: all providers failed ({summary})")
