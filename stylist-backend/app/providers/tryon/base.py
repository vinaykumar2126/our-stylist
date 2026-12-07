"""Try-on contract. Every try-on adapter implements TryOnProvider."""

from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

# What an adapter can do. The caller adapts to missing capabilities.
Capability = Literal["multi_garment", "scene", "mask"]


class TryOnRequest(BaseModel):
    person_image: str = Field(description="Local path or URL of the full-body photo")
    garments: list[str] = Field(min_length=1, description="Garment images, outermost last")
    scene: str | None = Field(default=None, description='e.g. "evening wedding, string lights"')


class TryOnResult(BaseModel):
    image: str = Field(description="Local path or URL of the generated image")
    provider: str
    seconds: float
    cost_usd: float | None = None


@runtime_checkable
class TryOnProvider(Protocol):
    name: str
    capabilities: frozenset[Capability]

    async def run(self, req: TryOnRequest) -> TryOnResult: ...
