"""Closet providers (Roast My Closet): recognize a piece of clothing, and combine pieces.

  tag(image)               -> ItemTags   what is this piece? (vision)
  combos(pieces, occasion) -> ComboPlan  which of MY pieces go together? (text over the tags)

Whatever a provider returns is validated again in code (app/closet.py): combos may only use
real item ids, need a top + bottom or a dress, and the score is computed from the sub-scores.
"""

from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import Category
from app.providers.critic.base import CriticScores

Formality = Literal["casual", "smart casual", "formal"]


class ItemTags(BaseModel):
    """What a vision model sees in one clothing photo."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60, description='e.g. "White button-down shirt"')
    category: Category
    colors: list[str] = Field(min_length=1, max_length=4)
    formality: Formality
    style: list[str] = Field(default_factory=list, max_length=5)


class ClosetPiece(ItemTags):
    """A tagged piece sent to the stylist (text only, no photo)."""

    id: str


class ComboPlan(BaseModel):
    """One outfit proposed by the stylist, made of the user's own pieces."""

    model_config = ConfigDict(extra="forbid")

    item_ids: list[str] = Field(min_length=1, max_length=5)
    reason: str = Field(min_length=1, max_length=240)
    scores: CriticScores


class ComboPlans(BaseModel):
    model_config = ConfigDict(extra="forbid")

    combos: list[ComboPlan] = Field(max_length=5)


@runtime_checkable
class ClosetProvider(Protocol):
    name: str

    async def tag(self, image_path: str) -> ItemTags: ...

    async def combos(self, pieces: list[ClosetPiece], occasion: str) -> list[ComboPlan]: ...
