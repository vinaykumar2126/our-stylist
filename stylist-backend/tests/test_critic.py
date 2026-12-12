"""Offline Critic tests: the SDK client is faked; no network, no keys."""

import base64
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError

from app.config import load_config
from app.providers.critic.base import (
    WEIGHTS,
    CriticJudgment,
    CriticProvider,
    CriticRequest,
    CriticScores,
    weighted_score,
)
from app.providers.critic.openai_compatible import OpenAICompatibleCritic
from app.providers.critic.prompt import JUDGMENT_JSON_SCHEMA, mentions_person
from app.providers.critic.registry import CRITIC_ADAPTERS, build_critic
from app.providers.critic.service import judge
from app.providers.errors import AllProvidersFailed, ProviderError, ProviderRejected
from app.providers.router import ProviderSlot

GOOD = {
    "scores": {
        "occasion_fit": 2,
        "color_harmony": 7,
        "cohesion": 6,
        "practicality": 2,
        "polish": 8,
    },
    "reason": "A sharp tuxedo, but far too formal and hot for a beach party.",
    "one_fix": "Swap it for linen shorts and a short-sleeve camp shirt.",
    "person_changed": False,
    "proportions_changed": False,
}


# --- scoring and schema ------------------------------------------------------


def test_weights_sum_to_one():
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)


def test_weighted_score_is_computed_in_code():
    # 2*.35 + 7*.20 + 6*.20 + 2*.15 + 8*.10 = 4.4
    assert weighted_score(CriticScores(**GOOD["scores"])) == 4.4
    assert weighted_score(CriticScores(**dict.fromkeys(WEIGHTS, 10))) == 10.0
    assert weighted_score(CriticScores(**dict.fromkeys(WEIGHTS, 1))) == 1.0


@pytest.mark.parametrize(
    "change",
    [
        {"scores": {**GOOD["scores"], "polish": 11}},  # out of range
        {"scores": {**GOOD["scores"], "polish": 0}},
        {"reason": ""},  # empty sentence
        {"extra": "field"},  # unexpected field
    ],
)
def test_judgment_rejects_bad_output(change):
    with pytest.raises(ValidationError):
        CriticJudgment.model_validate({**GOOD, **change})


def test_judgment_requires_every_field():
    with pytest.raises(ValidationError):
        CriticJudgment.model_validate({k: v for k, v in GOOD.items() if k != "one_fix"})


def test_json_schema_matches_pydantic_model():
    """The schema we send providers must list exactly the fields we validate."""
    assert set(JUDGMENT_JSON_SCHEMA["required"]) == set(CriticJudgment.model_fields)
    assert set(JUDGMENT_JSON_SCHEMA["properties"]["scores"]["required"]) == set(WEIGHTS)


# --- clothes-only guard -------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "This flatters your figure nicely.",
        "Great choice for your body type.",
        "The color complements your skin.",
        "Makes you look younger.",
    ],
)
def test_guard_flags_comments_about_the_person(text):
    assert mentions_person(CriticJudgment.model_validate({**GOOD, "reason": text}))


@pytest.mark.parametrize(
    "text",
    [
        "A bodycon dress is too clingy for a ski lodge.",
        "Slim-fit chinos keep it sharp.",
        "Skinny jeans clash with the boxy blazer.",
        "Short sleeves are too cold for December.",
        "Tall boots would suit the snow.",
    ],
)
def test_guard_allows_clothing_vocabulary(text):
    assert mentions_person(CriticJudgment.model_validate({**GOOD, "reason": text})) is None


# --- adapter with a fake SDK client ------------------------------------------


@pytest.fixture
def req(tmp_path):
    Image.new("RGB", (1536, 2048), "white").save(tmp_path / "tryon.png")
    Image.new("RGB", (1536, 2048), "gray").save(tmp_path / "me.png")
    return CriticRequest(
        tryon_image=str(tmp_path / "tryon.png"),
        original_photo=str(tmp_path / "me.png"),
        occasion="Beach party, sunny afternoon",
        items=["Black tuxedo", "Patent leather shoes"],
    )


def fake_response(content: str | None, refusal: str | None = None):
    message = SimpleNamespace(content=content, refusal=refusal)
    usage = SimpleNamespace(prompt_tokens=3_000, completion_tokens=300)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def critic_with(answer, **settings):
    """A real adapter whose network call is replaced by `answer` (a response or exception)."""
    sent = {}

    async def create(**kwargs):
        sent.update(kwargs)
        if isinstance(answer, Exception):
            raise answer
        return answer

    critic = OpenAICompatibleCritic(name="nebius", model="test-model", **settings)
    completions = SimpleNamespace(create=create)
    critic._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return critic, sent


async def test_judge_happy_path(req):
    critic, sent = critic_with(
        fake_response(json.dumps(GOOD)), prices={"input": 0.30, "output": 1.00}
    )
    result = await critic.judge(req)

    assert result.score == 4.4
    assert result.judged_by == "nebius"
    assert result.cost_usd == pytest.approx((3_000 * 0.30 + 300 * 1.00) / 1e6)
    # What we sent: system + user message, strict schema, temperature, both images.
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert sent["temperature"] == 0.2
    images = [p for p in sent["messages"][1]["content"] if p["type"] == "image_url"]
    assert len(images) == 2  # original photo + try-on


async def test_images_are_downsized_for_the_critic(req):
    critic, sent = critic_with(fake_response(json.dumps(GOOD)))
    await critic.judge(req)
    url = sent["messages"][1]["content"][1]["image_url"]["url"]
    data = base64.b64decode(url.split(",", 1)[1])
    assert max(Image.open(io.BytesIO(data)).size) == 1024


async def test_only_tryon_image_when_no_original(req):
    critic, sent = critic_with(fake_response(json.dumps(GOOD)))
    await critic.judge(req.model_copy(update={"original_photo": None}))
    images = [p for p in sent["messages"][1]["content"] if p["type"] == "image_url"]
    assert len(images) == 1


async def test_temperature_omitted_and_params_passed(req):
    critic, sent = critic_with(
        fake_response(json.dumps(GOOD)), temperature=None, params={"reasoning_effort": "low"}
    )
    await critic.judge(req)
    assert "temperature" not in sent
    assert sent["reasoning_effort"] == "low"


@pytest.mark.parametrize(
    "content",
    [
        "not json at all",
        json.dumps({**GOOD, "scores": {**GOOD["scores"], "polish": 42}}),
        json.dumps({k: v for k, v in GOOD.items() if k != "reason"}),
        None,
    ],
)
async def test_invalid_output_is_a_provider_error(req, content):
    critic, _ = critic_with(fake_response(content))
    with pytest.raises(ProviderError):
        await critic.judge(req)


async def test_comment_about_person_is_rejected(req):
    critic, _ = critic_with(fake_response(json.dumps({**GOOD, "reason": "Suits your figure."})))
    with pytest.raises(ProviderRejected, match="figure"):
        await critic.judge(req)


async def test_refusal_is_rejected(req):
    critic, _ = critic_with(fake_response(None, refusal="I can't help with that."))
    with pytest.raises(ProviderRejected):
        await critic.judge(req)


async def test_missing_model_or_key_is_a_clear_error(req, monkeypatch):
    with pytest.raises(ProviderError, match="no model"):
        await OpenAICompatibleCritic(name="nebius").judge(req)
    monkeypatch.delenv("NEBIUS_API_KEY", raising=False)
    no_key = OpenAICompatibleCritic(name="nebius", model="m", api_key_env="NEBIUS_API_KEY")
    with pytest.raises(ProviderError, match="NEBIUS_API_KEY"):
        await no_key.judge(req)


# --- fallback chain and registry ---------------------------------------------


async def test_falls_back_to_next_provider(req):
    broken, _ = critic_with(fake_response("garbage"))
    working, _ = critic_with(fake_response(json.dumps(GOOD)))
    working.name = "openai"
    result = await judge([ProviderSlot(broken, 5), ProviderSlot(working, 5)], req)
    assert result.judged_by == "openai"


async def test_all_failing_raises_for_graceful_degradation(req):
    broken, _ = critic_with(fake_response("garbage"))
    with pytest.raises(AllProvidersFailed):
        await judge([ProviderSlot(broken, 5)], req)


@pytest.mark.parametrize("name", sorted(CRITIC_ADAPTERS))
def test_adapter_satisfies_interface(name):
    provider = build_critic(name)
    assert isinstance(provider, CriticProvider)
    assert provider.name == name, "registry key must match adapter.name"


def test_config_critic_names_known_providers():
    for entry in load_config().critic.providers:
        assert entry.name in CRITIC_ADAPTERS


# --- eval script expectations ------------------------------------------------


def test_eval_check_flags_violated_expectations():
    from scripts.eval_critic import Expect, check

    result = SimpleNamespace(score=6.0, person_changed=True, proportions_changed=False)
    assert check(result, Expect(score_max=4.5, person_changed=False)) == [
        "score 6.0 > 4.5",
        "person_changed=True (expected False)",
    ]
    assert check(result, Expect(score_min=5, proportions_changed=False)) == []
