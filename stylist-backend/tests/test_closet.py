"""Roast My Closet: closet pieces, mix & match from your own clothes, outfit roasts."""

import json
from types import SimpleNamespace

import pytest

from app import closet
from app.providers.closet.base import ClosetPiece, ComboPlan, ItemTags
from app.providers.closet.openai_compatible import OpenAICompatibleCloset
from app.providers.critic.base import CriticScores
from app.providers.errors import ProviderError, ProviderRejected
from app.store import ClosetRecord
from tests.linq_helpers import (
    CHAT,
    GROUP,
    PHONE,
    PHOTO_URL,
    group_event,
    message_event,
    post,
    texts,
    wait_until,
)

SCORES = CriticScores(occasion_fit=8, color_harmony=8, cohesion=8, practicality=8, polish=7)


def piece(item_id, category, color="black", formality="casual", name=None) -> ClosetRecord:
    tags = ItemTags(
        name=name or f"{color} {category}", category=category, colors=[color], formality=formality
    )
    return ClosetRecord(id=item_id, user_id="u", image_key="k", status="ready", tags=tags)


# --- recognizing pieces from words ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "category", "color"),
    [
        ("black skinny jeans", "bottom", "black"),
        ("it's a navy blazer", "outerwear", "navy"),
        ("brown leather boots", "shoes", "brown"),
        ("red floral dress", "dress", "red"),
        ("a cozy cream sweater", "top", "cream"),
        ("white sneakers", "shoes", "white"),
    ],
)
def test_tags_from_text(text, category, color):
    tags = closet.tags_from_text(text)
    assert (tags.category, tags.colors[0]) == (category, color)


def test_unknown_words_are_not_guessed():
    assert closet.tags_from_text("my lucky charm") is None


# --- combos: only the user's real pieces, complete outfits, scored in code -----------------------


def test_validate_combo_rules():
    by_id = {
        p.id: p
        for p in [
            piece("t1", "top"),
            piece("t2", "top"),
            piece("b1", "bottom"),
            piece("s1", "shoes"),
            piece("d1", "dress"),
        ]
    }

    def ok(ids):
        return closet.validate_combo(ComboPlan(item_ids=ids, reason="r", scores=SCORES), by_id)

    assert ok(["t1", "b1", "s1"]) is not None
    assert ok(["d1", "s1"]) is not None
    assert ok(["t1", "b1", "zzz"]) is None, "invented piece"
    assert ok(["t1", "t2", "b1"]) is None, "two tops"
    assert ok(["t1", "s1"]) is None, "no bottom"
    assert ok(["d1", "t1"]) is None, "dress plus top"
    assert ok(["t1", "t1", "b1"]) is None, "repeated piece"


def test_rule_combos_match_the_occasion():
    items = [
        piece("tee", "top", "grey", "casual"),
        piece("shirt", "top", "white", "formal"),
        piece("jeans", "bottom", "blue", "casual"),
        piece("trousers", "bottom", "black", "formal"),
        piece("oxfords", "shoes", "brown", "formal"),
    ]
    combos = closet.rule_combos(items, "wedding")
    assert 1 <= len(combos) <= 3
    assert [i.id for i in combos[0].items] == ["shirt", "trousers", "oxfords"]
    assert combos[0].score is None, "rule picks carry no fake score"


# --- the OpenAI-compatible adapter ---------------------------------------------------------------


def adapter_with(content: str) -> OpenAICompatibleCloset:
    async def create(**kwargs):
        message = SimpleNamespace(content=content, refusal=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)

    a = OpenAICompatibleCloset(name="nebius", model="m")
    a._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return a


async def test_adapter_parses_combos_and_rejects_person_comments():
    pieces = [ClosetPiece(id="t1", **piece("t1", "top").tags.model_dump())]
    good = {
        "combos": [{"item_ids": ["t1"], "reason": "Easy and sharp.", "scores": SCORES.model_dump()}]
    }
    plans = await adapter_with(json.dumps(good)).combos(pieces, "dinner")
    assert plans[0].item_ids == ["t1"]

    bad = {
        "combos": [
            {"item_ids": ["t1"], "reason": "Flatters your figure.", "scores": SCORES.model_dump()}
        ]
    }
    with pytest.raises(ProviderRejected):
        await adapter_with(json.dumps(bad)).combos(pieces, "dinner")
    with pytest.raises(ProviderError):
        await adapter_with("not json").combos(pieces, "dinner")


def test_tag_request_sends_the_photo_with_a_strict_schema(tmp_path):
    from PIL import Image

    Image.new("RGB", (800, 1000), "white").save(tmp_path / "shirt.png")
    request = OpenAICompatibleCloset(name="nebius", model="m").build_tag_request(
        str(tmp_path / "shirt.png")
    )
    assert request["response_format"]["json_schema"]["strict"] is True
    parts = request["messages"][1]["content"]
    assert any(p["type"] == "image_url" for p in parts)


# --- the conversation (via the real webhook) -----------------------------------------------------


def say(client, text=None, photo=False, group=False):
    if group:
        post(client, group_event(text, photo=photo))
    else:
        post(client, message_event(text, PHOTO_URL if photo else None))


def ask(client, channel, text=None, photo=False, until=None, chat=CHAT, group=False) -> str:
    before = len(texts(channel, chat))
    say(client, text, photo, group)
    wait_until(
        lambda: (
            len(texts(channel, chat)) > before
            and (until is None or until(texts(channel, chat)[-1]))
        )
    )
    return texts(channel, chat)[-1]


def tags(name, category, color="black", formality="casual") -> ItemTags:
    return ItemTags(name=name, category=category, colors=[color], formality=formality)


def build_closet(client, channel, provider):
    provider.queue = [
        tags("White oxford shirt", "top", "white", "smart casual"),
        tags("Black slim jeans", "bottom", "black"),
        tags("Brown boots", "shoes", "brown"),
    ]
    assert "one per photo" in ask(client, channel, "add to closet")
    ask(client, channel, photo=True, until=lambda t: "1 piece" in t)
    ask(client, channel, photo=True, until=lambda t: "2 pieces" in t)
    ask(client, channel, photo=True, until=lambda t: "3 pieces" in t)


def test_build_a_closet_then_mix_and_match(linq_client, channel, closet_provider, linq_state):
    build_closet(linq_client, channel, closet_provider)
    added = [t for t in texts(channel) if t.startswith("Added ✅")]
    assert added[0].startswith("Added ✅ White oxford shirt (top)")
    assert "Your closet: 3 pieces" in ask(linq_client, channel, "done")
    assert linq_state.store.user_by_phone(PHONE).photo_key is None, (
        "closet photos aren't try-on photos"
    )

    reply = ask(
        linq_client,
        channel,
        "mix and match for a dinner date",
        until=lambda t: t.startswith("From your closet"),
    )
    assert reply.startswith("From your closet, for a dinner date:")
    assert "White oxford shirt + Black slim jeans + Brown boots · ⭐ 7.9" in reply  # scored in code
    assert "http" not in reply, "own clothes only: no shopping links"


def test_unrecognized_piece_is_named_by_the_user(linq_client, channel, closet_provider):
    closet_provider.queue = [ProviderError("fake", "vision down")]
    ask(linq_client, channel, "add to closet")
    assert "What is it?" in ask(
        linq_client, channel, photo=True, until=lambda t: "What is it?" in t
    )
    assert ask(linq_client, channel, "black jeans").startswith("Got it ✅ Black jeans (bottom)")


def test_show_fix_and_remove_pieces(linq_client, channel, closet_provider):
    build_closet(linq_client, channel, closet_provider)
    listing = ask(linq_client, channel, "my closet")
    assert "1. White oxford shirt (top)" in listing and "3. Brown boots (shoes)" in listing
    assert ask(linq_client, channel, "item 3 is tan suede loafers").startswith(
        "Updated ✅ Tan suede loafers"
    )
    assert ask(linq_client, channel, "remove 2 from closet").startswith("Removed Black slim jeans")


def test_mix_needs_a_complete_outfit_and_an_occasion(linq_client, channel, closet_provider):
    assert "For what occasion?" in ask(linq_client, channel, "mix and match")
    assert "at least a top and a bottom" in ask(linq_client, channel, "mix and match for brunch")


def test_mix_falls_back_to_rules_when_the_stylist_model_fails(
    linq_client, channel, closet_provider
):
    build_closet(linq_client, channel, closet_provider)

    async def broken(pieces, occasion):
        raise ProviderError("fake", "down")

    closet_provider.combos = broken
    reply = ask(
        linq_client,
        channel,
        "mix and match for work",
        until=lambda t: t.startswith("From your closet"),
    )
    assert "White oxford shirt + Black slim jeans" in reply and "⭐" not in reply


def test_roast_my_outfit(linq_client, channel, linq_state):
    assert "Roast mode" in ask(linq_client, channel, "roast my outfit for a wedding")
    reply = ask(linq_client, channel, photo=True, until=lambda t: t.startswith("🔥 Roast"))
    assert reply.startswith("🔥 Roast for a wedding: ⭐ 7.7/10")
    assert "Fix:" in reply
    roasts = linq_state.storage.root / "roasts"
    kept = [f for f in roasts.rglob("*") if f.is_file()] if roasts.exists() else []
    assert kept == [], "the outfit photo is deleted after the roast"
    assert linq_state.store.user_by_phone(PHONE).photo_key is None, "not saved as try-on photo"


def test_roast_photo_and_request_in_one_message(linq_client, channel):
    reply = ask(
        linq_client, channel, "roast my outfit", photo=True, until=lambda t: t.startswith("🔥")
    )
    assert reply.startswith("🔥 Roast: ⭐")


def test_roast_in_a_group(linq_client, channel):
    reply = ask(
        linq_client,
        channel,
        "Stylist roast my fit",
        photo=True,
        chat=GROUP,
        group=True,
        until=lambda t: t.startswith("🔥"),
    )
    assert reply.startswith("🔥 Roast")
