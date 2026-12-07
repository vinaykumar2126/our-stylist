import asyncio

import pytest

from app.config import load_config
from app.providers.errors import AllProvidersFailed, ProviderRejected
from app.providers.router import ProviderSlot
from app.providers.tryon.base import TryOnProvider, TryOnRequest, TryOnResult
from app.providers.tryon.registry import TRYON_ADAPTERS, build_tryon
from app.providers.tryon.service import try_on

REQ = TryOnRequest(person_image="me.jpg", garments=["top.jpg", "pants.jpg"])


# --- every registered adapter satisfies the interface -----------------------


@pytest.mark.parametrize("name", sorted(TRYON_ADAPTERS))
def test_adapter_satisfies_interface(name):
    provider = build_tryon(name)
    assert isinstance(provider, TryOnProvider)
    assert provider.name == name, "registry key must match adapter.name"
    assert isinstance(provider.capabilities, frozenset)
    assert asyncio.iscoroutinefunction(provider.run)


def test_config_yaml_is_valid_and_names_known_providers():
    cfg = load_config()
    for entry in cfg.tryon.providers:
        assert entry.name in TRYON_ADAPTERS


# --- fallback + capability adaptation ---------------------------------------


class Stub:
    def __init__(self, name, *, fail=None, delay=0.0, caps=("multi_garment",)):
        self.name, self.fail, self.delay = name, fail, delay
        self.capabilities = frozenset(caps)
        self.calls: list[TryOnRequest] = []

    async def run(self, req):
        self.calls.append(req)
        await asyncio.sleep(self.delay)
        if self.fail:
            raise self.fail
        out = f"{self.name}-out.png"
        return TryOnResult(image=out, provider=self.name, seconds=1, cost_usd=0.1)


async def test_falls_back_on_rejection():
    a = Stub("a", fail=ProviderRejected("a", "safety"))
    b = Stub("b")
    result = await try_on([ProviderSlot(a, 5), ProviderSlot(b, 5)], REQ)
    assert result.provider == "b"


async def test_falls_back_on_timeout():
    slow, fast = Stub("slow", delay=1), Stub("fast")
    result = await try_on([ProviderSlot(slow, 0.05), ProviderSlot(fast, 5)], REQ)
    assert result.provider == "fast"


async def test_raw_sdk_errors_are_contained():
    leaky = Stub("leaky", fail=RuntimeError("raw sdk error"))
    with pytest.raises(AllProvidersFailed) as exc:
        await try_on([ProviderSlot(leaky, 5)], REQ)
    assert exc.value.errors[0].provider == "leaky"


async def test_single_garment_provider_is_called_once_per_garment():
    one = Stub("one", caps=())
    result = await try_on([ProviderSlot(one, 5)], REQ)
    assert [c.garments for c in one.calls] == [["top.jpg"], ["pants.jpg"]]
    assert one.calls[1].person_image == "one-out.png"  # chained from step 1
    assert result.cost_usd == pytest.approx(0.2)
