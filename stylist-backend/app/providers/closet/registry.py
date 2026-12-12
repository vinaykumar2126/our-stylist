"""Closet provider names (config.yaml) -> adapters. Nebius and OpenAI share one class."""

from collections.abc import Callable
from functools import partial

from app.providers.closet.base import ClosetProvider
from app.providers.closet.fake import FakeCloset
from app.providers.closet.openai_compatible import OpenAICompatibleCloset

NEBIUS_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"

CLOSET_ADAPTERS: dict[str, Callable[..., ClosetProvider]] = {
    "fake": FakeCloset,
    "nebius": partial(
        OpenAICompatibleCloset,
        name="nebius",
        base_url=NEBIUS_BASE_URL,
        api_key_env="NEBIUS_API_KEY",
    ),
    "openai": partial(OpenAICompatibleCloset, name="openai", api_key_env="OPENAI_API_KEY"),
}


def build_closet(name: str, **settings: object) -> ClosetProvider:
    try:
        factory = CLOSET_ADAPTERS[name]
    except KeyError:
        known = ", ".join(sorted(CLOSET_ADAPTERS))
        raise ValueError(f"unknown closet provider {name!r} (known: {known})") from None
    return factory(**settings)
