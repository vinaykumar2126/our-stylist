"""Critic adapter for any OpenAI-compatible chat API with image input.

One class, registered twice (see registry.py):
  nebius -> Nebius Token Factory, base URL https://api.tokenfactory.nebius.com/v1/, NEBIUS_API_KEY
  openai -> OpenAI, default base URL, OPENAI_API_KEY

Docs checked 2026-12-09:
  Nebius: docs.tokenfactory.nebius.com (vision-capabilities, json, rate-limits).
    Chat completions with image_url content parts (URL or base64); response_format
    json_schema / json_object. Live model list: GET /v1/models?verbose=true. All vision models
    listed on 2026-12-09 are reasoning models; only some advertise "structured_outputs".
  OpenAI: developers.openai.com (images-vision, structured-outputs, chat reference).
    image_url content parts with detail auto/low/high/original; response_format
    {"type":"json_schema","json_schema":{name, schema, strict}}.

Every answer is validated with Pydantic and the clothes-only guard, whatever the provider
promises, so a model without strict JSON support simply fails over to the next provider.

Privacy: the try-on image (and the original photo, for fidelity checks) is sent to the
provider. OpenAI: API data not used for training by default; may be retained for abuse
monitoring. Nebius: TODO read docs.tokenfactory.nebius.com/legal/legal-quick-guide before
sending real users' photos.
"""

import asyncio
import time

from app.providers.critic.base import CriticJudgment, CriticRequest, CriticResult, weighted_score
from app.providers.critic.prompt import (
    JUDGMENT_JSON_SCHEMA,
    mentions_person,
    system_prompt,
    user_text,
)
from app.providers.errors import ProviderError, ProviderRejected
from app.providers.llm.openai_json import OpenAICompatibleJSON


class OpenAICompatibleCritic(OpenAICompatibleJSON):
    """Judges an outfit photo. Settings (model, base_url, prices...) as in OpenAICompatibleJSON."""

    def build_request(self, req: CriticRequest) -> dict:
        """Everything we send, as plain data (easy to inspect in tests)."""
        if not self.model:  # fail before any image work
            raise ProviderError(self.name, "no model configured (set it in config.yaml)")
        images = [req.original_photo, req.tryon_image] if req.original_photo else [req.tryon_image]
        content = [{"type": "text", "text": user_text(req)}, *map(self.image_part, images)]
        return self.request(
            system_prompt(req.tone), content, "outfit_critique", JUDGMENT_JSON_SCHEMA
        )

    async def judge(self, req: CriticRequest) -> CriticResult:
        started = time.perf_counter()
        kwargs = await asyncio.to_thread(self.build_request, req)  # image work off the loop
        judgment, usage = await self.complete(kwargs, CriticJudgment)
        if word := mentions_person(judgment):
            raise ProviderRejected(self.name, f"critique commented on the person ({word!r})")
        return CriticResult(
            **judgment.model_dump(),
            score=weighted_score(judgment.scores),
            judged_by=self.name,
            seconds=time.perf_counter() - started,
            cost_usd=self.cost(usage),
        )
