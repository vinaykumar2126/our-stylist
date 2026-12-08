"""Try-on via Google Vertex AI Virtual Try-On (`virtual-try-on-001`).

Docs checked 2026-12-08:
  docs.cloud.google.com/vertex-ai/generative-ai/docs/image/generate-virtual-try-on-images
  - google-genai SDK: client.aio.models.recontext_image(model, source, config)
  - ONE product image per call (SDK docstring: "Only one product image is supported
    currently"), so no "multi_garment": the try-on service chains garments.
  - No scene/prompt support for us (prompt is allowlist-only), so no "scene".
  - Inputs: PNG/JPEG up to 10 MB. Output matches the input aspect ratio.
  - person_generation defaults to adults only; we set it explicitly.

Setup: GCP project with billing + Vertex AI API enabled, then
  gcloud auth application-default login
and set GOOGLE_CLOUD_PROJECT.

Pricing: not confirmed on Google's official pricing page yet (a third-party catalog
says $0.06/image). Set `price_per_image_usd` in config.yaml once confirmed.

Privacy: user photos are sent to Google Cloud. Check Vertex AI's generative AI data
governance (no training on customer data; caching/retention settings) before launch.
"""

import os
import time
from pathlib import Path

from google import genai
from google.genai import errors, types

from app.providers.errors import ProviderError, ProviderRejected
from app.providers.tryon.base import Capability, TryOnRequest, TryOnResult
from app.providers.tryon.files import DEFAULT_OUTPUT_DIR, read_image, save_image


class GoogleVTOTryOn:
    name = "google_vto"
    capabilities: frozenset[Capability] = frozenset()

    def __init__(
        self,
        *,
        model: str = "virtual-try-on-001",
        location: str = "us-central1",
        base_steps: int | None = None,  # None = model default (32); higher = better, slower
        output_dir: str | Path = DEFAULT_OUTPUT_DIR,
        price_per_image_usd: float | None = None,
    ):
        self.model = model
        self.location = location
        self.base_steps = base_steps
        self.output_dir = Path(output_dir)
        self.price_per_image_usd = price_per_image_usd
        self._client: genai.Client | None = None  # created on first use

    @property
    def client(self) -> genai.Client:
        if self._client is None:
            project = os.environ.get("GOOGLE_CLOUD_PROJECT")
            if not project:
                raise ProviderError(self.name, "GOOGLE_CLOUD_PROJECT is not set")
            self._client = genai.Client(vertexai=True, project=project, location=self.location)
        return self._client

    async def run(self, req: TryOnRequest) -> TryOnResult:
        if len(req.garments) != 1:
            raise ProviderRejected(self.name, "takes exactly one garment per call")
        started = time.perf_counter()
        person, person_mime = await read_image(req.person_image)
        garment, garment_mime = await read_image(req.garments[0])

        try:
            resp = await self.client.aio.models.recontext_image(
                model=self.model,
                source=types.RecontextImageSource(
                    person_image=types.Image(image_bytes=person, mime_type=person_mime),
                    product_images=[
                        types.ProductImage(
                            product_image=types.Image(image_bytes=garment, mime_type=garment_mime)
                        )
                    ],
                ),
                config=types.RecontextImageConfig(
                    number_of_images=1,
                    base_steps=self.base_steps,
                    person_generation=types.PersonGeneration.ALLOW_ADULT,
                    output_mime_type="image/png",
                ),
            )
        except errors.ClientError as e:  # 4xx: bad input, permission, quota
            raise ProviderRejected(self.name, f"HTTP {e.code}") from e
        except errors.APIError as e:  # 5xx and others
            raise ProviderError(self.name, f"HTTP {e.code}") from e

        generated = resp.generated_images or []
        if not generated or generated[0].image is None or not generated[0].image.image_bytes:
            reason = generated[0].rai_filtered_reason if generated else None
            raise ProviderRejected(self.name, f"no image returned (filtered: {reason})")

        path = await save_image(generated[0].image.image_bytes, self.name, self.output_dir)
        return TryOnResult(
            image=path,
            provider=self.name,
            seconds=time.perf_counter() - started,
            cost_usd=self.price_per_image_usd,
        )
