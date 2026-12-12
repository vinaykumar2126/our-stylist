"""Offline tests for the real adapters: SDK calls are faked, no network or keys."""

import base64
from pathlib import Path
from types import SimpleNamespace

import httpx2
import openai
import pytest
from PIL import Image

from app.providers.errors import ProviderRejected
from app.providers.tryon.base import TryOnRequest
from app.providers.tryon.google_vto import GoogleVTOTryOn
from app.providers.tryon.openai_image import OpenAIImageTryOn

PNG = b"\x89PNG\r\n\x1a\nfake"


@pytest.fixture
def req(tmp_path):
    Image.new("RGB", (40, 80)).save(tmp_path / "me.jpg", format="JPEG")
    Image.new("RGBA", (40, 40)).save(tmp_path / "top.png", format="PNG")
    return TryOnRequest(person_image=str(tmp_path / "me.jpg"), garments=[str(tmp_path / "top.png")])


def openai_adapter(tmp_path, edit):
    adapter = OpenAIImageTryOn(name="openai_flare", model="m", output_dir=tmp_path / "out")
    adapter._client = SimpleNamespace(images=SimpleNamespace(edit=edit))
    return adapter


async def test_openai_saves_image_and_computes_cost(tmp_path, req):
    usage = SimpleNamespace(
        input_tokens_details=SimpleNamespace(text_tokens=1_000, image_tokens=2_000),
        output_tokens_details=SimpleNamespace(image_tokens=10_000),
        output_tokens=10_000,
    )

    async def edit(**kwargs):
        assert len(kwargs["image"]) == 2  # person + one garment, in one call
        # Sent as given, labelled by real content: JPEG person, PNG garment.
        assert [(name, mime) for name, _, mime in kwargs["image"]] == [
            ("image1.jpg", "image/jpeg"),
            ("image2.png", "image/png"),
        ]
        return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(PNG))], usage=usage)

    result = await openai_adapter(tmp_path, edit).run(req)
    assert Path(result.image).read_bytes() == PNG  # noqa: ASYNC240
    # 1k text * $5 + 2k image in * $8 + 10k image out * $30, per 1M tokens
    assert result.cost_usd == pytest.approx((5_000 + 16_000 + 300_000) / 1_000_000)


async def test_openai_moderation_block_becomes_provider_rejected(tmp_path, req):
    async def edit(**_):
        response = httpx2.Response(400, request=httpx2.Request("POST", "https://x"))
        raise openai.BadRequestError(
            "blocked", response=response, body={"code": "moderation_blocked"}
        )

    with pytest.raises(ProviderRejected):
        await openai_adapter(tmp_path, edit).run(req)


async def test_google_rejects_multiple_garments(req):
    two = req.model_copy(update={"garments": req.garments * 2})
    with pytest.raises(ProviderRejected):
        await GoogleVTOTryOn().run(two)


async def test_google_filtered_output_becomes_provider_rejected(tmp_path, req):
    async def recontext_image(**_):
        filtered = SimpleNamespace(image=None, rai_filtered_reason="safety")
        return SimpleNamespace(generated_images=[filtered])

    adapter = GoogleVTOTryOn(output_dir=tmp_path)
    adapter._client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(recontext_image=recontext_image))
    )
    with pytest.raises(ProviderRejected, match="safety"):
        await adapter.run(req)


def test_openai_without_a_key_is_unavailable_with_a_clear_error(monkeypatch, req):
    from app.providers.errors import ProviderError

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    adapter = OpenAIImageTryOn(name="openai_flare", model="m")
    assert adapter.available is False
    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        adapter.client  # noqa: B018 - accessing it is the test
