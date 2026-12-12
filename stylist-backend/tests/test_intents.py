"""The keyword rules that read each message, case by case."""

import pytest

from app.conversation.intents import parse_numbers, understand
from app.planner import parse_budget_cents


@pytest.mark.parametrize(
    ("text", "phase", "kind"),
    [
        ("hi", "start", "greet"),
        ("give me my looks", "start", "greet"),  # no occasion yet -> ask for one
        ("Stylish give me my looks", "start", "greet"),
        ("Christmas party", "start", "occasion"),
        ("Look for Christmas", "start", "occasion"),
        ("Give me the looks for the christmas", "start", "occasion"),
        ("something for my sisters engagement", "start", "occasion"),
        ("cozy, under $100", "need_details", "details"),
        ("red and festive please", "start", "details"),
        ("skip", "need_details", "skip"),
        ("try 1 and 3", "proposed", "try"),
        ("all", "proposed", "try"),
        ("2", "proposed", "try"),  # while ideas are on the table, a number = try it
        ("2", "reviewed", "pick"),  # after try-ons, a number = my favourite
        ("my favourite is 2", "reviewed", "pick"),
        ("add 2 to cart", "reviewed", "add_to_cart"),
        ("add to cart", "reviewed", "add_to_cart"),
        ("save 2", "reviewed", "add_to_cart"),
        ("show me at the party", "reviewed", "scene"),
        ("links", "reviewed", "links"),
        ("where can I buy it", "reviewed", "links"),
        ("my cart", "reviewed", "cart"),
        ("start over", "reviewed", "start_over"),
        ("delete my photo", "proposed", "delete_photo"),
        ("results", "reviewed", "results"),
        ("help", "start", "help"),
        ("lol", "proposed", "unknown"),
        ("wedding under 200", "reviewed", "occasion"),  # a new request mid-flow
    ],
)
def test_understand(text, phase, kind):
    assert understand(text, phase).kind == kind


def test_details_are_extracted():
    intent = understand("Christmas party, cozy and festive, under $100", "start")
    assert intent.occasion == "christmas party"
    assert intent.budget_cents == 10_000
    assert intent.style == "cozy, festive"


@pytest.mark.parametrize(
    ("text", "numbers", "every"),
    [
        ("1 and 3", [1, 3], False),
        ("2,3", [2, 3], False),
        ("the first and third", [1, 3], False),
        ("all of them", [], True),
        ("both", [], True),
        ("try look #2", [2], False),
    ],
)
def test_parse_numbers(text, numbers, every):
    assert parse_numbers(text) == (numbers, every)


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("cozy party under $100", 10_000),
        ("under 100", 10_000),
        ("budget of 250", 25_000),
        ("150 dollars", 15_000),
        ("party saturday", None),
        ("try 2 looks", None),
    ],
)
def test_budget(text, cents):
    assert parse_budget_cents(text) == cents
