"""Critic contract. Every critic adapter implements CriticProvider.

The model returns only a CriticJudgment (sub-scores, words, fidelity checks).
The weighted total is computed here in code, never by the model (brief 5.3).
"""

from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

# Weights from the brief (5.3). Must sum to 1.
WEIGHTS: dict[str, float] = {
    "occasion_fit": 0.35,
    "color_harmony": 0.20,
    "cohesion": 0.20,
    "practicality": 0.15,
    "polish": 0.10,
}


class CriticScores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occasion_fit: int = Field(ge=1, le=10)
    color_harmony: int = Field(ge=1, le=10)
    cohesion: int = Field(ge=1, le=10)
    practicality: int = Field(ge=1, le=10)
    polish: int = Field(ge=1, le=10)


class CriticJudgment(BaseModel):
    """Exactly what a model must return. Anything else is rejected."""

    model_config = ConfigDict(extra="forbid")

    scores: CriticScores
    reason: str = Field(min_length=1, max_length=240, description="one specific, friendly sentence")
    one_fix: str = Field(min_length=1, max_length=240, description="one concrete swap")
    person_changed: bool = Field(description="try-on looks like a different person")
    proportions_changed: bool = Field(description="try-on distorted the body's proportions")


class CriticRequest(BaseModel):
    tryon_image: str = Field(description="Local path of the try-on image to judge")
    occasion: str = Field(min_length=1, description='e.g. "Christmas party Saturday, cozy"')
    items: list[str] = Field(min_length=1, description='e.g. "Cable-knit crewneck sweater, cream"')
    original_photo: str | None = Field(
        default=None, description="The user's original photo; enables the fidelity checks"
    )
    tone: Literal["standard", "roast"] = Field(
        default="standard", description='"roast": playful, witty and kind (Roast My Closet)'
    )


class CriticResult(CriticJudgment):
    score: float = Field(ge=1, le=10, description="Weighted total, computed in code")
    judged_by: str
    seconds: float
    cost_usd: float | None = None


def weighted_score(scores: CriticScores) -> float:
    """Weighted total on the 1-10 scale, one decimal."""
    return round(sum(getattr(scores, k) * w for k, w in WEIGHTS.items()), 1)


@runtime_checkable
class CriticProvider(Protocol):
    name: str

    async def judge(self, req: CriticRequest) -> CriticResult: ...
