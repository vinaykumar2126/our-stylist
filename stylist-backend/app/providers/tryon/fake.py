"""Fake try-on provider: no network, no cost.

Used by tests, local development, and as the last-resort "demo mode" entry.
It returns the person photo unchanged, so the pipeline can be exercised end to
end without spending credits.

Privacy: nothing leaves the machine.
"""

import time

from app.providers.tryon.base import Capability, TryOnRequest, TryOnResult


class FakeTryOn:
    name = "fake"
    capabilities: frozenset[Capability] = frozenset({"multi_garment", "scene"})

    def __init__(self, **_settings: object):
        pass

    async def run(self, req: TryOnRequest) -> TryOnResult:
        started = time.perf_counter()
        return TryOnResult(
            image=req.person_image,
            provider=self.name,
            seconds=time.perf_counter() - started,
            cost_usd=0.0,
        )
