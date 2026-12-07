"""Shared fallback chain: written once, used by every provider type.

Tries providers in configured order, each with its own timeout. Logs provider
name, duration, cost and outcome for every attempt. Never logs payloads (they
may contain users' photos or personal data).
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from app.providers.errors import AllProvidersFailed, ProviderError, ProviderTimeout

log = logging.getLogger("stylist.providers")


class NamedProvider(Protocol):
    name: str


P = TypeVar("P", bound=NamedProvider)
R = TypeVar("R")


@dataclass(frozen=True)
class ProviderSlot(Generic[P]):  # noqa: UP046 - keep 3.11-compatible
    """A configured provider plus its per-call timeout."""

    provider: P
    timeout_s: float


async def call_with_fallback(
    operation: str,
    slots: Sequence[ProviderSlot[P]],
    call: Callable[[P], Awaitable[R]],
    validate: Callable[[R], None] | None = None,
) -> R:
    """Run `call` against each provider in order until one succeeds.

    `validate` may raise ProviderError to reject a result and move on to the
    next provider (e.g. an empty image or a schema that doesn't parse).
    Raises AllProvidersFailed if nobody succeeds; callers should degrade.
    """
    errors: list[ProviderError] = []
    for slot in slots:
        name = slot.provider.name
        started = time.perf_counter()
        try:
            async with asyncio.timeout(slot.timeout_s):
                result = await call(slot.provider)
            if validate is not None:
                validate(result)
        except TimeoutError:
            err: ProviderError = ProviderTimeout(name, f"no answer after {slot.timeout_s}s")
        except ProviderError as e:
            err = e
        except Exception as e:  # an adapter leaked a raw error: contain it, but flag it
            log.warning("adapter %s raised a non-provider error: %s", name, type(e).__name__)
            err = ProviderError(name, f"unexpected {type(e).__name__}")
        else:
            log.info(
                "provider_call op=%s provider=%s ok=true seconds=%.2f cost_usd=%s",
                operation,
                name,
                time.perf_counter() - started,
                getattr(result, "cost_usd", None),
            )
            return result

        errors.append(err)
        log.warning(
            "provider_call op=%s provider=%s ok=false seconds=%.2f error=%s",
            operation,
            name,
            time.perf_counter() - started,
            type(err).__name__,
        )
    raise AllProvidersFailed(operation, errors)
