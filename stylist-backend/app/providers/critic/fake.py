"""Fake critic: no network, no cost.

Used by tests, local development without keys, and as a last-resort demo entry.
Returns the same fixed, positive critique every time.
"""

from app.providers.critic.base import (
    CriticJudgment,
    CriticRequest,
    CriticResult,
    CriticScores,
    weighted_score,
)

FIXED = CriticJudgment(
    scores=CriticScores(occasion_fit=8, color_harmony=8, cohesion=7, practicality=8, polish=7),
    reason="A clean, well-matched outfit that suits the occasion.",
    one_fix="Add a simple watch or belt to finish the look.",
    person_changed=False,
    proportions_changed=False,
)


class FakeCritic:
    name = "fake"

    def __init__(self, **_settings: object):
        pass

    async def judge(self, req: CriticRequest) -> CriticResult:
        return CriticResult(
            **FIXED.model_dump(),
            score=weighted_score(FIXED.scores),
            judged_by=self.name,
            seconds=0.0,
            cost_usd=0.0,
        )
