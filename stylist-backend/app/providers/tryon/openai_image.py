"""Try-on via OpenAI GPT Image 2.5 (Images API edit endpoint).

One class serves both models; the registry registers it twice:
  openai_sunburst -> gpt-image-2.5-sunburst  (base model, best for precise edits, slower)
  openai_flare    -> gpt-image-2.5-flare     (small model, faster)

Docs checked 2026-12-08: developers.openai.com/api/docs/guides/image-generation
  - client.images.edit(model, image=[...], prompt, size, quality, output_format)
  - Accepts multiple input images; returns base64 in data[0].b64_json, plus `usage` tokens.
  - Priced per token, same for both models (see config.yaml `prices`).
  - Blocked requests return error code "moderation_blocked".
  - Org verification may be required for GPT Image models.

Privacy: user photos are sent to OpenAI. Per OpenAI's API data policy, API data is not
used for training by default and may be retained for abuse monitoring (up to 30 days)
unless the org has Zero Data Retention. Re-check before launch.
"""

import base64
import os
import time
from pathlib import Path

import openai

from app.providers.errors import ProviderError, ProviderRejected, ProviderTimeout
from app.providers.tryon.base import Capability, TryOnRequest, TryOnResult
from app.providers.tryon.files import DEFAULT_OUTPUT_DIR, read_image, save_image

# USD per 1M tokens, from the OpenAI pricing page (2026-12-08). Overridable in config.yaml.
DEFAULT_PRICES = {"text_input": 5.0, "image_input": 8.0, "image_output": 30.0}

PROMPT = """\
Image 1 is a photo of a person. The other images are clothing items.
Create a photorealistic photo of the SAME person from image 1 wearing all of these \
clothing items together as one outfit.
- Keep the person's face, hair, skin tone, body shape, pose and expression exactly the same.
- Reproduce each garment's color, pattern, fabric and details faithfully, with a natural fit.
- Show the full body. No text, logos or watermarks that are not on the garments.
- {setting}"""


class OpenAIImageTryOn:
    capabilities: frozenset[Capability] = frozenset({"multi_garment", "scene"})

    def __init__(
        self,
        *,
        name: str,
        model: str,
        quality: str = "high",
        size: str = "1024x1536",  # portrait, suits full-body photos
        output_dir: str | Path = DEFAULT_OUTPUT_DIR,
        prices: dict[str, float] | None = None,
    ):
        self.name = name
        self.model = model
        self.quality = quality
        self.size = size
        self.output_dir = Path(output_dir)
        self.prices = {**DEFAULT_PRICES, **(prices or {})}
        self._client: openai.AsyncOpenAI | None = None  # created on first use

    @property
    def client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            if not self.available:
                raise ProviderError(self.name, "OPENAI_API_KEY is not set")
            # Our router handles timeouts and fallback, so keep SDK retries low.
            self._client = openai.AsyncOpenAI(max_retries=1)  # reads OPENAI_API_KEY
        return self._client

    @property
    def available(self) -> bool:
        """Configured to run (has an API key). Lets callers skip it instead of failing."""
        return self._client is not None or bool(os.environ.get("OPENAI_API_KEY"))

    async def run(self, req: TryOnRequest) -> TryOnResult:
        started = time.perf_counter()
        images = []
        for i, path in enumerate([req.person_image, *req.garments]):
            data, mime = await read_image(path)
            ext = "jpg" if mime == "image/jpeg" else "png"
            images.append((f"image{i + 1}.{ext}", data, mime))

        setting = (
            f"Place the person in this setting: {req.scene}."
            if req.scene
            else "Keep the original background and lighting."
        )
        try:
            resp = await self.client.images.edit(
                model=self.model,
                image=images,
                prompt=PROMPT.format(setting=setting),
                size=self.size,
                quality=self.quality,
                output_format="png",
                n=1,
            )
        except openai.APITimeoutError as e:
            raise ProviderTimeout(self.name, "OpenAI request timed out") from e
        except openai.BadRequestError as e:
            raise ProviderRejected(self.name, f"rejected (code={e.code})") from e
        except openai.APIStatusError as e:
            raise ProviderError(self.name, f"HTTP {e.status_code} (code={e.code})") from e
        except openai.APIError as e:
            raise ProviderError(self.name, type(e).__name__) from e

        if not resp.data or not resp.data[0].b64_json:
            raise ProviderError(self.name, "response had no image")
        path = await save_image(base64.b64decode(resp.data[0].b64_json), self.name, self.output_dir)
        return TryOnResult(
            image=path,
            provider=self.name,
            seconds=time.perf_counter() - started,
            cost_usd=self._cost(resp.usage),
        )

    def _cost(self, usage) -> float | None:
        if usage is None:
            return None
        inp = usage.input_tokens_details
        out_image = (
            usage.output_tokens_details.image_tokens
            if usage.output_tokens_details
            else usage.output_tokens
        )
        p = self.prices
        return (
            inp.text_tokens * p["text_input"]
            + inp.image_tokens * p["image_input"]
            + out_image * p["image_output"]
        ) / 1_000_000
