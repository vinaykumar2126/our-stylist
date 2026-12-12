"""The styling conversation, replayed message by message through the real webhook.

Target flow (1:1): hi -> occasion -> (budget/style asked once) -> 3 ideas, no links -> photo +
"try 1 and 3" -> try-ons with scores -> pick -> links -> add to cart -> event photo.
"""

import time

from tests.linq_helpers import (
    CHAT,
    GROUP,
    PHONE,
    PHOTO_URL,
    group_event,
    heart,
    message_event,
    photos_by_look,
    post,
    texts,
    wait_until,
)


def say(client, text=None, photo=False):
    post(client, message_event(text, PHOTO_URL if photo else None))


def last(channel, chat_id=CHAT) -> str:
    return (texts(channel, chat_id) or [""])[-1]


def reply_count(channel, chat_id=CHAT) -> int:
    return len(texts(channel, chat_id))


def ask(client, channel, text=None, photo=False, until=None, chat_id=CHAT) -> str:
    """Send a message and wait for the next reply (or for `until(text)` to be true)."""
    before = reply_count(channel, chat_id)
    say(client, text, photo)
    wait_until(
        lambda: (
            reply_count(channel, chat_id) > before
            and (until is None or until(last(channel, chat_id)))
        )
    )
    return last(channel, chat_id)


def tryons_done(text: str) -> bool:
    return text.startswith("Which one's your favourite")


# --- 1:1 ---------------------------------------------------------------------------------


def test_target_conversation_step_by_step(linq_client, channel, linq_state):
    assert "What's the occasion?" in ask(linq_client, channel, "hi")
    assert "Any budget or style?" in ask(linq_client, channel, "Christmas party")

    ideas = ask(linq_client, channel, "cozy, under $150")
    assert ideas.startswith("Here are 3 outfit ideas for your christmas party under $150.00")
    assert "1. " in ideas and "3. " in ideas
    assert "Send a full-body photo" in ideas
    assert not any("http" in t for t in texts(channel)), "no links before a pick"

    ask(linq_client, channel, "try 1 and 3", photo=True, until=tryons_done)
    assert any("Creating your try-ons for looks 1 and 3" in t for t in texts(channel))
    tried = photos_by_look(channel, CHAT)
    assert sorted(tried) == [1, 3], "only the chosen looks are tried on"
    captions = [m["text"] for m in channel.sent if m.get("image")]
    assert all("⭐ 7.7/10" in c and "Fix:" in c for c in captions), "scores + one fix"
    assert not any("http" in t for t in texts(channel)), "still no links"

    links = ask(linq_client, channel, "3")
    assert links.startswith("Look 3:") and "http" in links
    assert 'Say "add to cart"' in links

    added = ask(linq_client, channel, "add to cart")
    assert added.startswith("Added look 3 to your cart")
    user_id = linq_state.store.user_by_phone(PHONE).user.id
    job = linq_state.store.latest_job(user_id)
    assert len(linq_state.store.cart_items(user_id)) == len(job.looks[2].items)

    assert "coming soon" in ask(linq_client, channel, "show me at the christmas party")


def test_details_asked_only_once_and_skip_works(linq_client, channel):
    assert "Any budget or style?" in ask(linq_client, channel, "office day")
    assert ask(linq_client, channel, "skip").startswith("Here are")


def test_full_request_in_one_message_goes_straight_to_ideas(linq_client, channel):
    assert ask(linq_client, channel, "Date night, smart casual, under $200").startswith("Here are")


def test_choice_first_then_photo(linq_client, channel):
    ask(linq_client, channel, "office day under $200")
    reply = ask(linq_client, channel, "try all")
    assert reply.startswith("Send me a full-body photo and I'll dress you in looks 1, 2 and 3")
    ask(linq_client, channel, photo=True, until=tryons_done)
    assert sorted(photos_by_look(channel, CHAT)) == [1, 2, 3]


def test_photo_first_then_choice(linq_client, channel):
    assert ask(linq_client, channel, photo=True).startswith("Got your photo")
    ideas = ask(linq_client, channel, "dinner under $200")
    assert "Which should I try on you?" in ideas  # photo already on file
    ask(linq_client, channel, "2", until=tryons_done)
    assert sorted(photos_by_look(channel, CHAT)) == [2]


def test_heart_on_a_tryon_makes_it_the_favourite(linq_client, channel):
    ask(linq_client, channel, photo=True)
    ask(linq_client, channel, "office day under $200")
    ask(linq_client, channel, "all", until=tryons_done)
    before = reply_count(channel)
    post(linq_client, heart(photos_by_look(channel, CHAT)[2], PHONE, chat_id=CHAT))
    wait_until(lambda: reply_count(channel) > before)
    assert last(channel).startswith("❤️ Great choice!\nLook 2:")


def test_start_over_and_delete_photo(linq_client, channel, linq_state):
    ask(linq_client, channel, photo=True)
    ask(linq_client, channel, "office day under $200")
    assert "What's the occasion?" in ask(linq_client, channel, "start over")
    assert "deleted" in ask(linq_client, channel, "delete my photo")
    assert linq_state.store.user_by_phone(PHONE).photo_key is None


def test_unclear_message_gets_a_next_step_hint(linq_client, channel):
    ask(linq_client, channel, "office day under $200")
    assert "Send a full-body photo" in ask(linq_client, channel, "hmm")


def test_cart_without_a_pick_asks_which(linq_client, channel):
    ask(linq_client, channel, "office day under $200")
    assert "Which look should I add?" in ask(linq_client, channel, "add to cart")


# --- groups: same steps, the final pick by votes --------------------------------------------


def group_say(client, text=None, phone=PHONE, photo=False):
    post(client, group_event(text, phone=phone, photo=photo))


def group_ask(client, channel, text=None, phone=PHONE, photo=False, until=None) -> str:
    before = reply_count(channel, GROUP)
    group_say(client, text, phone, photo)
    wait_until(
        lambda: (
            reply_count(channel, GROUP) > before and (until is None or until(last(channel, GROUP)))
        )
    )
    return last(channel, GROUP)


def test_group_flow_votes_pick_the_winner(linq_client, channel, linq_state):
    assert "Hi everyone" in group_ask(linq_client, channel, "Stylist hi")
    ideas = group_ask(linq_client, channel, "Stylist, office day under $200")
    assert ideas.startswith("Here are 3 outfit ideas")

    # The requester follows up without the name (conversation window): photo + choice.
    done = group_ask(
        linq_client, channel, "1 and 2", photo=True, until=lambda t: "Stylist results" in t
    )
    assert done.startswith("❤️ your favourite to vote")
    ballots = photos_by_look(channel, GROUP)
    assert sorted(ballots) == [1, 2]

    before = reply_count(channel, GROUP)
    for look, voter in [(2, "+1111"), (2, "+2222"), (1, "+3333"), (2, "+3333")]:
        post(linq_client, heart(ballots[look], voter))
    time.sleep(0.2)
    assert reply_count(channel, GROUP) == before, "votes are silent"

    winner = group_ask(linq_client, channel, "Stylist results")
    assert winner.startswith("🏆 Look 2 wins with 3 votes")
    assert "http" in winner, "the winner comes with buy links"

    added = group_ask(linq_client, channel, "Stylist add to cart")
    assert added.startswith("Added look 2 to your cart")
    requester = linq_state.store.user_by_phone(PHONE).user.id
    assert linq_state.store.cart_items(requester), "into the requester's cart"


def test_group_tie_and_no_votes(linq_client, channel):
    assert "nothing to vote on" in group_ask(linq_client, channel, "Stylist results")
    group_ask(linq_client, channel, "Stylist, date night under $200")
    group_ask(linq_client, channel, "all", photo=True, until=lambda t: "Stylist results" in t)
    assert "No votes yet" in group_ask(linq_client, channel, "Stylist results")

    ballots = photos_by_look(channel, GROUP)
    post(linq_client, heart(ballots[1], "+1111"))
    post(linq_client, heart(ballots[2], "+2222"))
    time.sleep(0.2)
    tie = group_ask(linq_client, channel, "stylist who won")
    assert "tie" in tie and "Look 1 and Look 2" in tie


def test_replay_of_the_real_group_conversation(linq_client, channel, linq_state):
    """The exact messages a real user sent on 2026-12-12."""
    group_say(linq_client, "Hi")
    time.sleep(0.15)
    assert channel.sent == [], "plain chat before addressing Stylist stays quiet"
    assert "Hi everyone" in group_ask(linq_client, channel, "Stylist")
    reply = group_ask(linq_client, channel, "Give me the looks for the christmas", photo=True)
    assert linq_state.store.user_by_phone(PHONE).photo_key, "photo saved for try-ons"
    assert "Any budget or style?" in reply, "asks once instead of dumping links"


def test_autocorrected_name_is_understood(linq_client, channel):
    assert "Hi everyone" in group_ask(linq_client, channel, "Stylish give me my looks")


def test_photo_alone_sent_to_stylist_is_confirmed(linq_client, channel, linq_state):
    assert group_ask(linq_client, channel, "Stylist", photo=True).startswith("Got your photo")
    assert linq_state.store.user_by_phone(PHONE).photo_key
