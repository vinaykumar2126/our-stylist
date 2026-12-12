"""Maps a critic provider name (as written in config.yaml) to its adapter factory.

Nebius and OpenAI share one adapter class (both speak the OpenAI chat API);
they differ only in base URL, API key env var and model (brief 5.2, "Critic specifics").
"""

from collections.abc import Callable
from functools import partial

from app.providers.critic.base import CriticProvider
from app.providers.critic.fake import FakeCritic
from app.providers.critic.openai_compatible import OpenAICompatibleCritic

NEBIUS_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"

CRITIC_ADAPTERS: dict[str, Callable[..., CriticProvider]] = {
    "fake": FakeCritic,
    "nebius": partial(
        OpenAICompatibleCritic,
        name="nebius",
        base_url=NEBIUS_BASE_URL,
        api_key_env="NEBIUS_API_KEY",
    ),
    "openai": partial(OpenAICompatibleCritic, name="openai", api_key_env="OPENAI_API_KEY"),
}


def build_critic(name: str, **settings: object) -> CriticProvider:
    try:
        factory = CRITIC_ADAPTERS[name]
    except KeyError:
        known = ", ".join(sorted(CRITIC_ADAPTERS))
        raise ValueError(f"unknown critic provider {name!r} (known: {known})") from None
    return factory(**settings)
