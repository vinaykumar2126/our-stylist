"""The one function business logic calls for try-on.

Applies the fallback chain and adapts to each provider's capabilities, so
agents/jobs never need to know which provider ran.
"""

from collections.abc import Sequence

from app.providers.errors import ProviderError
from app.providers.router import ProviderSlot, call_with_fallback
from app.providers.tryon.base import TryOnProvider, TryOnRequest, TryOnResult


async def _run_adapted(provider: TryOnProvider, req: TryOnRequest) -> TryOnResult:
    """Run one provider, working around missing capabilities."""
    if "scene" not in provider.capabilities:
        req = req.model_copy(update={"scene": None})  # skip scene; a later step may add it

    if len(req.garments) == 1 or "multi_garment" in provider.capabilities:
        return await provider.run(req)

    # No multi_garment: dress the person one garment at a time, chaining outputs.
    person, seconds, cost = req.person_image, 0.0, 0.0
    cost_known = True
    result: TryOnResult | None = None
    for i, garment in enumerate(req.garments):
        step = req.model_copy(
            update={
                "person_image": person,
                "garments": [garment],
                "scene": req.scene if i == len(req.garments) - 1 else None,
            }
        )
        result = await provider.run(step)
        person, seconds = result.image, seconds + result.seconds
        if result.cost_usd is None:
            cost_known = False
        else:
            cost += result.cost_usd
    assert result is not None
    return result.model_copy(update={"seconds": seconds, "cost_usd": cost if cost_known else None})


def _validate(result: TryOnResult) -> None:
    if not result.image:
        raise ProviderError(result.provider, "returned an empty image")


async def try_on(slots: Sequence[ProviderSlot[TryOnProvider]], req: TryOnRequest) -> TryOnResult:
    """Raises AllProvidersFailed if every provider fails; the caller degrades."""
    return await call_with_fallback(
        "try_on", slots, lambda p: _run_adapted(p, req), validate=_validate
    )
