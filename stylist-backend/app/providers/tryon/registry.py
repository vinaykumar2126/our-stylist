"""Maps a provider name (as written in config.yaml) to its adapter class.

Adding a provider = write one adapter file + add one line here + one line in
config.yaml. Adapter constructors take keyword settings from config.yaml
(model name, size, ...), and read their own API keys from env vars.
"""

from collections.abc import Callable

from app.providers.tryon.base import TryOnProvider
from app.providers.tryon.fake import FakeTryOn

TRYON_ADAPTERS: dict[str, Callable[..., TryOnProvider]] = {
    "fake": FakeTryOn,
    # "openai_sunburst": OpenAISunburstTryOn,   # next step, after docs are confirmed
    # "openai_flare": OpenAIFlareTryOn,
    # "google_vto": GoogleVTOTryOn,
}


def build_tryon(name: str, **settings: object) -> TryOnProvider:
    try:
        factory = TRYON_ADAPTERS[name]
    except KeyError:
        known = ", ".join(sorted(TRYON_ADAPTERS))
        raise ValueError(f"unknown try-on provider {name!r} (known: {known})") from None
    return factory(**settings)
