"""Evaluate Critic providers on fixed cases with known expectations.

Usage (from stylist-backend/), or via `make eval-critic`:
    uv run python scripts/eval_critic.py                 # every provider in config.yaml
    uv run python scripts/eval_critic.py --only nebius
    uv run python scripts/eval_critic.py --cases tuxedo-beach,cozy-christmas --yes

Reads eval/critic/cases.yaml; images live in eval/critic/images/.
Each provider is run separately (no fallback) so we can compare them.
Writes eval/critic/results/<timestamp>/results.csv, including each raw critique, which
doubles as a real-response fixture for offline tests.
"""

import argparse
import asyncio
import csv
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import load_config  # noqa: E402
from app.providers.critic.base import CriticRequest, CriticResult  # noqa: E402
from app.providers.critic.registry import build_critic  # noqa: E402
from app.providers.critic.service import judge  # noqa: E402
from app.providers.errors import AllProvidersFailed  # noqa: E402
from app.providers.router import ProviderSlot  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CRITIC_EVAL = Path(os.environ.get("STYLIST_EVAL_DIR", ROOT / "eval")) / "critic"


class Expect(BaseModel):
    score_min: float | None = None
    score_max: float | None = None
    person_changed: bool | None = None
    proportions_changed: bool | None = None


class Case(BaseModel):
    id: str
    image: str
    original: str | None = None
    occasion: str
    items: list[str] = Field(min_length=1)
    expect: Expect = Field(default_factory=Expect)


def missing_images(case: Case) -> list[str]:
    files = [case.image, case.original] if case.original else [case.image]
    return [f for f in files if not (CRITIC_EVAL / "images" / f).exists()]


def check(result: CriticResult, expect: Expect) -> list[str]:
    """Return the expectations this result violates (empty = pass)."""
    problems = []
    if expect.score_min is not None and result.score < expect.score_min:
        problems.append(f"score {result.score} < {expect.score_min}")
    if expect.score_max is not None and result.score > expect.score_max:
        problems.append(f"score {result.score} > {expect.score_max}")
    for flag in ("person_changed", "proportions_changed"):
        wanted = getattr(expect, flag)
        if wanted is not None and getattr(result, flag) != wanted:
            problems.append(f"{flag}={getattr(result, flag)} (expected {wanted})")
    return problems


async def run(provider, timeout_s: float, case: Case) -> dict:
    row = {"provider": provider.name, "case": case.id, "ok": False, "passed": False}
    req = CriticRequest(
        tryon_image=str(CRITIC_EVAL / "images" / case.image),
        original_photo=str(CRITIC_EVAL / "images" / case.original) if case.original else None,
        occasion=case.occasion,
        items=case.items,
    )
    try:
        result = await judge([ProviderSlot(provider, timeout_s)], req)
    except AllProvidersFailed as e:
        row["error"] = str(e.errors[0]) if e.errors else str(e)
    else:
        problems = check(result, case.expect)
        row.update(
            ok=True,
            passed=not problems,
            score=result.score,
            seconds=round(result.seconds, 1),
            cost_usd=result.cost_usd,
            problems="; ".join(problems),
            reason=result.reason,
            one_fix=result.one_fix,
            raw=json.dumps(
                result.model_dump(
                    include={"scores", "reason", "one_fix", "person_changed", "proportions_changed"}
                )
            ),
        )
    mark = "PASS" if row["passed"] else ("FAIL" if row["ok"] else "ERR ")
    detail = row.get("problems") or row.get("error") or row.get("reason", "")
    print(f"  [{mark}] {provider.name:<8} {case.id:<20} {row.get('score', '-'):>4}  {detail}")
    return row


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", help="comma-separated provider names")
    parser.add_argument("--cases", help="comma-separated case ids")
    parser.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    args = parser.parse_args()

    cases = [Case(**c) for c in yaml.safe_load((CRITIC_EVAL / "cases.yaml").read_text())["cases"]]
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",")}
        cases = [c for c in cases if c.id in wanted]
    missing = sorted({f for c in cases for f in missing_images(c)})
    if missing:
        print(f"Skipping cases with missing images in eval/critic/images/: {missing}")
        cases = [c for c in cases if not missing_images(c)]
    entries = load_config().critic.providers
    if args.only:
        wanted = {n.strip() for n in args.only.split(",")}
        entries = [e for e in entries if e.name in wanted]
    if not cases or not entries:
        sys.exit("Nothing to run: add images to eval/critic/images/ and check config.yaml.")

    print(f"{len(cases)} cases x {len(entries)} providers = {len(cases) * len(entries)} calls")
    # Blocking input() is fine here: nothing else is running yet.
    if not args.yes and input("Continue? [y/N] ").strip().lower() != "y":  # noqa: ASYNC250
        sys.exit("Cancelled.")

    rows = []
    for e in entries:  # one provider at a time keeps rate limits and output readable
        provider = build_critic(e.name, **e.settings)
        rows += await asyncio.gather(*(run(provider, e.timeout_s, c) for c in cases))

    out = CRITIC_EVAL / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    fields = [
        "provider",
        "case",
        "ok",
        "passed",
        "score",
        "seconds",
        "cost_usd",
        "problems",
        "error",
        "reason",
        "one_fix",
        "raw",
    ]
    with (out / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print("\nProvider  valid JSON  passed  avg time  total cost")
    for e in entries:
        rs = [r for r in rows if r["provider"] == e.name]
        ok = [r for r in rs if r["ok"]]
        costs = [r["cost_usd"] for r in ok]
        avg = f"{sum(r['seconds'] for r in ok) / len(ok):.1f}s" if ok else "-"
        cost = "unknown" if not ok or None in costs else f"${sum(costs):.4f}"
        passed = sum(r["passed"] for r in rs)
        valid, total = f"{len(ok)}/{len(rs)}", len(rs)
        print(f"{e.name:<9} {valid:>10}  {passed:>3}/{total:<3} {avg:>8}  {cost:>10}")
    print(f"\nDetails: {out / 'results.csv'}")


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    asyncio.run(main())
