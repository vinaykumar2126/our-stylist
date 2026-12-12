"""Shared plumbing for JSON answers from any OpenAI-compatible chat API (Nebius, OpenAI).

Used by the Critic and the closet providers: build a chat request (text + optional images),
demand a strict JSON schema, validate the answer with Pydantic, map SDK errors to ours.
Docs: see app/providers/critic/openai_compatible.py (checked 2026-12-09).
"""

import base64
import os
from typing import TypeVar

import openai
from pydantic import BaseModel, ValidationError

from app.images import ImagePolicy, normalize_image
from app.providers.errors import ProviderError, ProviderRejected, ProviderTimeout

T = TypeVar("T", bound=BaseModel)


class OpenAICompatibleJSON:
    def __init__(
        self,
        *,
        name: str,
        model: str | None = None,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float | None = 0.2,  # None = don't send (for models that reject it)
        image_max_side: int = 1024,  # vision judgments don't need full resolution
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

    def image_part(self, path: str) -> dict:
        """A smaller copy of the image as a data URL (derived for this consumer only)."""
        with open(path, "rb") as f:
            data, mime = normalize_image(f.read(), self._image_policy)
        url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        return {"type": "image_url", "image_url": {"url": url}}

    def request(self, system: str, content: list[dict], schema_name: str, schema: dict) -> dict:
        """The chat.completions.create() arguments, as plain data (easy to inspect in tests)."""
        if not self.model:
            raise ProviderError(self.name, "no model configured (set it in config.yaml)")
        kwargs: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": True},
            },
            **self.params,
        }
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        return kwargs

    async def complete(self, kwargs: dict, model_cls: type[T]) -> tuple[T, object]:
        """Send the request; return (validated answer, usage). Raises our provider errors."""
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
            return model_cls.model_validate_json(message.content or ""), resp.usage
        except ValidationError as e:
            raise ProviderError(self.name, f"invalid JSON answer ({e.error_count()} errors)") from e

    def cost(self, usage) -> float | None:
        if usage is None or not self.prices:
            return None
        return (
            usage.prompt_tokens * self.prices["input"]
            + usage.completion_tokens * self.prices["output"]
        ) / 1_000_000
