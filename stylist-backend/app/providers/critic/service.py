"""The one function business logic calls for a critique: fallback chain included."""

from collections.abc import Sequence

from app.providers.critic.base import CriticProvider, CriticRequest, CriticResult
from app.providers.router import ProviderSlot, call_with_fallback


async def judge(slots: Sequence[ProviderSlot[CriticProvider]], req: CriticRequest) -> CriticResult:
    """Raises AllProvidersFailed if every provider fails; the caller sends the look unscored."""
    return await call_with_fallback("critic", slots, lambda p: p.judge(req))
