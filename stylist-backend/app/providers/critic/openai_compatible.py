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
import base64
import os
import time

import openai
from pydantic import ValidationError

from app.images import ImagePolicy, normalize_image
from app.providers.critic.base import CriticJudgment, CriticRequest, CriticResult, weighted_score
from app.providers.critic.prompt import (
    JUDGMENT_JSON_SCHEMA,
    SYSTEM_PROMPT,
    mentions_person,
    user_text,
)
from app.providers.errors import ProviderError, ProviderRejected, ProviderTimeout


class OpenAICompatibleCritic:
    def __init__(
        self,
        *,
        name: str,
        model: str | None = None,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float | None = 0.2,  # None = don't send (for models that reject it)
        image_max_side: int = 1024,  # the Critic doesn't need full resolution
        params: dict[str, object] | None = None,  # extra API params, e.g. reasoning_effort
        prices: dict[str, float] | None = None,  # USD per 1M tokens: {"input":..,"output":..}
    ):
        self.name = name
        self.model = model
        self.base_url = base_url
        self.api_key_env = api_key_env
        self.temperature = temperature
        self.params = params or {}
        self.prices = prices
        self._image_policy = ImagePolicy(max_side_px=image_max_side, max_bytes=1_500_000)
        self._client: openai.AsyncOpenAI | None = None  # created on first use

    @property
    def client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            key = os.environ.get(self.api_key_env)
            if not key:
                raise ProviderError(self.name, f"{self.api_key_env} is not set")
            self._client = openai.AsyncOpenAI(api_key=key, base_url=self.base_url, max_retries=1)
        return self._client

    def _image_part(self, path: str) -> dict:
        """A smaller copy of the image as a data URL (derived for this consumer only)."""
        with open(path, "rb") as f:
            data, mime = normalize_image(f.read(), self._image_policy)
        url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        return {"type": "image_url", "image_url": {"url": url}}

    def build_request(self, req: CriticRequest) -> dict:
        """Everything we send, as plain data (easy to inspect in tests)."""
        if not self.model:
            raise ProviderError(self.name, "no model configured (set it in config.yaml)")
        images = [req.original_photo, req.tryon_image] if req.original_photo else [req.tryon_image]
        content = [{"type": "text", "text": user_text(req)}, *map(self._image_part, images)]
        kwargs: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "outfit_critique",
                    "schema": JUDGMENT_JSON_SCHEMA,
                    "strict": True,
                },
            },
            **self.params,
        }
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        return kwargs

    async def judge(self, req: CriticRequest) -> CriticResult:
        started = time.perf_counter()
        kwargs = await asyncio.to_thread(self.build_request, req)  # image work off the loop
        try:
            resp = await self.client.chat.completions.create(**kwargs)
        except openai.APITimeoutError as e:
            raise ProviderTimeout(self.name, "request timed out") from e
        except openai.BadRequestError as e:
            raise ProviderRejected(self.name, f"rejected (code={e.code})") from e
        except openai.APIStatusError as e:
            raise ProviderError(self.name, f"HTTP {e.status_code} (code={e.code})") from e
        except openai.APIError as e:
            raise ProviderError(self.name, type(e).__name__) from e

        if not resp.choices:
            raise ProviderError(self.name, "response had no choices")
        message = resp.choices[0].message
        if getattr(message, "refusal", None):
            raise ProviderRejected(self.name, "model refused")
        try:
            judgment = CriticJudgment.model_validate_json(message.content or "")
        except ValidationError as e:
            errors = e.error_count()
            raise ProviderError(self.name, f"invalid critique JSON ({errors} errors)") from e
        if word := mentions_person(judgment):
            raise ProviderRejected(self.name, f"critique commented on the person ({word!r})")

        return CriticResult(
            **judgment.model_dump(),
            score=weighted_score(judgment.scores),
            judged_by=self.name,
            seconds=time.perf_counter() - started,
            cost_usd=self._cost(resp.usage),
        )

    def _cost(self, usage) -> float | None:
        if usage is None or not self.prices:
            return None
        return (
            usage.prompt_tokens * self.prices["input"]
            + usage.completion_tokens * self.prices["output"]
        ) / 1_000_000
