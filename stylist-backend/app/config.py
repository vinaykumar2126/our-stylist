"""Loads config.yaml (+ env overrides) and builds the provider chains."""

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from app.images import ImagePolicy
from app.providers.closet.base import ClosetProvider
from app.providers.closet.registry import build_closet
from app.providers.critic.base import CriticProvider
from app.providers.critic.registry import build_critic
from app.providers.router import ProviderSlot
from app.providers.tryon.base import TryOnProvider
from app.providers.tryon.registry import build_tryon

CONFIG_PATH = Path(os.environ.get("STYLIST_CONFIG", Path(__file__).parent.parent / "config.yaml"))


class ProviderEntry(BaseModel):
    name: str
    timeout_s: float = Field(gt=0)
    settings: dict[str, object] = Field(default_factory=dict)


class ProviderChain(BaseModel):
    providers: list[ProviderEntry] = Field(min_length=1)

    def ordered(self, env_var: str) -> list[ProviderEntry]:
        """Apply an optional comma-separated env override, e.g. TRYON_PROVIDERS=a,b."""
        override = os.environ.get(env_var, "").strip()
        if not override:
            return self.providers
        by_name = {p.name: p for p in self.providers}
        names = [n.strip() for n in override.split(",") if n.strip()]
        missing = [n for n in names if n not in by_name]
        if missing:
            raise ValueError(f"{env_var} names providers not in config.yaml: {missing}")
        return [by_name[n] for n in names]


class Config(BaseModel):
    tryon: ProviderChain
    critic: ProviderChain
    closet: ProviderChain
    images: ImagePolicy = Field(default_factory=ImagePolicy)


def load_config(path: Path = CONFIG_PATH) -> Config:
    return Config.model_validate(yaml.safe_load(path.read_text()))


@lru_cache
def tryon_slots() -> list[ProviderSlot[TryOnProvider]]:
    """Try-on chain in configured order (override: TRYON_PROVIDERS=a,b)."""
    return [
        ProviderSlot(build_tryon(e.name, **e.settings), e.timeout_s)
        for e in load_config().tryon.ordered("TRYON_PROVIDERS")
    ]


@lru_cache
def critic_slots() -> list[ProviderSlot[CriticProvider]]:
    """Critic chain in configured order (override: CRITIC_PROVIDERS=a,b)."""
    return [
        ProviderSlot(build_critic(e.name, **e.settings), e.timeout_s)
        for e in load_config().critic.ordered("CRITIC_PROVIDERS")
    ]


@lru_cache
def closet_slots() -> list[ProviderSlot[ClosetProvider]]:
    """Closet chain (tagging + mix & match) in configured order (override: CLOSET_PROVIDERS)."""
    return [
        ProviderSlot(build_closet(e.name, **e.settings), e.timeout_s)
        for e in load_config().closet.ordered("CLOSET_PROVIDERS")
    ]
