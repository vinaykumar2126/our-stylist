"""Maps a provider name (as written in config.yaml) to its adapter factory.

Adding a provider = write one adapter file + add one line here + one line in
config.yaml. Factories take keyword settings from config.yaml (model, quality...)
and adapters read their own API keys from env vars.
"""

from collections.abc import Callable
from functools import partial

from app.providers.tryon.base import TryOnProvider
from app.providers.tryon.fake import FakeTryOn
from app.providers.tryon.google_vto import GoogleVTOTryOn
from app.providers.tryon.openai_image import OpenAIImageTryOn

TRYON_ADAPTERS: dict[str, Callable[..., TryOnProvider]] = {
    "fake": FakeTryOn,
    "openai_sunburst": partial(
        OpenAIImageTryOn, name="openai_sunburst", model="gpt-image-2.5-sunburst"
    ),
    "openai_flare": partial(OpenAIImageTryOn, name="openai_flare", model="gpt-image-2.5-flare"),
    "google_vto": GoogleVTOTryOn,
}


def build_tryon(name: str, **settings: object) -> TryOnProvider:
    try:
        factory = TRYON_ADAPTERS[name]
    except KeyError:
        known = ", ".join(sorted(TRYON_ADAPTERS))
        raise ValueError(f"unknown try-on provider {name!r} (known: {known})") from None
    return factory(**settings)
