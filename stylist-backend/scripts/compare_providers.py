"""Head-to-head: run every try-on provider on every person x every outfit.

Folder layout (from stylist-backend/):
    eval/people/            one full-body photo per test person
        alex.jpg
        sam.jpg
    eval/garments/          EITHER loose images = one outfit ...
        1-top.jpg
        2-jeans.jpg
    eval/garments/          ... OR one subfolder per outfit
        cozy-party/1-sweater.jpg, 2-jeans.jpg
        nye/1-dress.jpg, 2-heels.jpg

Garments are worn in filename order, so number them (top first, then bottom, shoes).

Usage:
    uv run python scripts/compare_providers.py                  # everything
    uv run python scripts/compare_providers.py --only google_vto
    uv run python scripts/compare_providers.py --people alex --outfits nye
    uv run python scripts/compare_providers.py --yes            # skip the confirm prompt

Writes eval/results/<timestamp>/ with every output image, results.csv and index.html.
Each provider runs once per case with its own timeout (no fallback).
"""

import argparse
import asyncio
import csv
import html
import logging
import os
import shutil
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import ProviderEntry, load_config  # noqa: E402
from app.images import ImagePolicy, normalize_image  # noqa: E402
from app.providers.errors import AllProvidersFailed  # noqa: E402
from app.providers.router import ProviderSlot  # noqa: E402
from app.providers.tryon.base import TryOnProvider, TryOnRequest  # noqa: E402
from app.providers.tryon.registry import build_tryon  # noqa: E402
from app.providers.tryon.service import try_on  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EVAL = Path(os.environ.get("STYLIST_EVAL_DIR", ROOT / "eval"))  # override for dry runs
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
PER_PROVIDER_CONCURRENCY = 2  # gentle on rate limits; raise once we know the limits


@dataclass(frozen=True)
class Case:
    person: Path
    outfit: str
    garments: tuple[Path, ...]

    @property
    def key(self) -> str:
        return f"{self.person.stem}__{self.outfit}"


def images_in(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXTS)


def discover_outfits(folder: Path) -> dict[str, list[Path]]:
    """Subfolders are outfits; loose images in the root form one outfit named 'outfit'."""
    outfits = {d.name: images_in(d) for d in sorted(folder.iterdir()) if d.is_dir()}
    outfits = {name: imgs for name, imgs in outfits.items() if imgs}
    if loose := images_in(folder):
        outfits["outfit"] = loose
    return outfits


def ingest(src: Path, dest_dir: Path, policy: ImagePolicy) -> Path:
    """Normalize one input image into the results folder; the original is untouched."""
    data, mime = normalize_image(src.read_bytes(), policy)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{src.stem}.{'jpg' if mime == 'image/jpeg' else 'png'}"
    dest.write_bytes(data)
    before, after = src.stat().st_size / 1e6, len(data) / 1e6
    print(f"  {src.name:<28} {before:5.1f} MB -> {after:4.1f} MB {mime.split('/')[1].upper()}")
    return dest


def filter_by(items: dict, wanted: str | None) -> dict:
    if not wanted:
        return items
    names = {n.strip() for n in wanted.split(",")}
    return {k: v for k, v in items.items() if k in names}


async def run_case(
    entry: ProviderEntry,
    provider: TryOnProvider | Exception,
    case: Case,
    scene: str | None,
    out: Path,
    limit: asyncio.Semaphore,
) -> dict:
    row = {
        "person": case.person.stem,
        "outfit": case.outfit,
        "provider": entry.name,
        "ok": False,
        "seconds": None,
        "cost_usd": None,
        "error": "",
        "image": "",
    }
    if isinstance(provider, Exception):  # couldn't even build it (missing env var...)
        row["error"] = f"setup: {type(provider).__name__}: {provider}"
    else:
        req = TryOnRequest(
            person_image=str(case.person), garments=[str(g) for g in case.garments], scene=scene
        )
        async with limit:
            try:
                result = await try_on([ProviderSlot(provider, entry.timeout_s)], req)
            except AllProvidersFailed as e:
                row["error"] = str(e.errors[0]) if e.errors else str(e)
            else:
                dest = out / f"{case.key}__{entry.name}{Path(result.image).suffix}"
                shutil.copy(result.image, dest)
                row.update(ok=True, seconds=round(result.seconds, 1), cost_usd=result.cost_usd)
                row["image"] = dest.name
    status = "ok  " if row["ok"] else "FAIL"
    print(f"  [{status}] {case.key:<30} {entry.name:<16} {secs(row['seconds']):>7} {row['error']}")
    return row


def secs(value: float | None) -> str:
    return "-" if value is None else f"{value}s"


def summarize(rows: list[dict]) -> list[dict]:
    """Per provider: success rate, average time, total cost."""
    by_provider: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_provider[r["provider"]].append(r)
    summary = []
    for name, rs in by_provider.items():
        ok = [r for r in rs if r["ok"]]
        costs = [r["cost_usd"] for r in ok]
        summary.append(
            {
                "provider": name,
                "success": f"{len(ok)}/{len(rs)}",
                "avg_seconds": round(sum(r["seconds"] for r in ok) / len(ok), 1) if ok else None,
                "total_cost_usd": None if None in costs or not ok else round(sum(costs), 3),
            }
        )
    return summary


def write_html(out: Path, cases: list[Case], rows: list[dict], summary: list[dict]) -> None:
    esc = html.escape

    def fig(src: str, caption: str, cls: str = "") -> str:
        return (
            f'<figure class="{cls}"><img src="{esc(src)}" loading="lazy">'
            f"<figcaption>{esc(caption)}</figcaption></figure>"
        )

    def fmt_cost(c: float | None) -> str:
        return "unknown" if c is None else f"${c:.3f}"

    table = "".join(
        f"<tr><td>{esc(s['provider'])}</td><td>{s['success']}</td>"
        f"<td>{secs(s['avg_seconds'])}</td><td>{fmt_cost(s['total_cost_usd'])}</td></tr>"
        for s in summary
    )
    rows_by_case = defaultdict(list)
    for r in rows:
        rows_by_case[(r["person"], r["outfit"])].append(r)

    sections = []
    for case in cases:
        inputs = [fig(str(case.person.resolve()), case.person.name, "input")]
        inputs += [fig(str(g.resolve()), g.name, "input") for g in case.garments]
        outputs = []
        for r in rows_by_case[(case.person.stem, case.outfit)]:
            if r["ok"]:
                cap = f"{r['provider']} · {r['seconds']}s · {fmt_cost(r['cost_usd'])}"
                outputs.append(fig(r["image"], cap))
            else:
                outputs.append(
                    f'<figure class="fail"><div>{esc(r["error"])}</div>'
                    f"<figcaption>{esc(r['provider'])} · failed</figcaption></figure>"
                )
        sections.append(
            f"<section><h2>{esc(case.person.stem)} · {esc(case.outfit)}</h2>"
            f'<div class="row">{"".join(inputs)}</div>'
            f'<div class="row">{"".join(outputs)}</div></section>'
        )

    (out / "index.html").write_text(f"""<!doctype html><meta charset="utf-8">
<title>Try-on comparison</title>
<style>
 body{{font:14px system-ui;margin:24px;background:#fafafa;color:#222}}
 table{{border-collapse:collapse;background:#fff}} td,th{{padding:6px 12px;border:1px solid #ddd}}
 section{{margin-top:36px}} .row{{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px}}
 figure{{margin:0;background:#fff;padding:8px;border-radius:8px;box-shadow:0 1px 3px #0002}}
 figure img{{height:440px;display:block}} figure.input img{{height:140px}}
 .fail div{{width:260px;height:200px;color:#b00;overflow:auto}}
 figcaption{{margin-top:6px;color:#555}}
</style>
<h1>Try-on comparison</h1>
<table><tr><th>Provider</th><th>Success</th><th>Avg time</th><th>Total cost</th></tr>{table}</table>
{"".join(sections)}
""")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", help="comma-separated provider names")
    parser.add_argument("--people", help="comma-separated person file names (without extension)")
    parser.add_argument("--outfits", help="comma-separated outfit (subfolder) names")
    parser.add_argument("--scene", help='optional scene, e.g. "holiday party, string lights"')
    parser.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    args = parser.parse_args()

    config = load_config()
    people = filter_by({p.stem: p for p in images_in(EVAL / "people")}, args.people)
    outfits = filter_by(discover_outfits(EVAL / "garments"), args.outfits)
    entries = filter_by({e.name: e for e in config.tryon.providers}, args.only)
    if not people or not outfits or not entries:
        sys.exit(
            "Nothing to run. Need photos in eval/people/, garments in eval/garments/, "
            "and matching providers in config.yaml."
        )

    total = len(people) * len(outfits) * len(entries)
    print(f"{len(people)} people x {len(outfits)} outfits x {len(entries)} providers")
    print(f"= {total} try-on images (Google makes one call per garment, so more calls)")
    # Blocking input() is fine here: nothing else is running yet.
    if not args.yes and input("Continue? [y/N] ").strip().lower() != "y":  # noqa: ASYNC250
        sys.exit("Cancelled.")

    out = EVAL / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    print("Normalizing inputs once (rotation, metadata, size)...")
    people = {k: ingest(p, out / "inputs" / "people", config.images) for k, p in people.items()}
    outfits = {
        name: [ingest(g, out / "inputs" / name, config.images) for g in garments]
        for name, garments in outfits.items()
    }
    cases = [Case(p, name, tuple(g)) for p in people.values() for name, g in outfits.items()]

    # Build each provider once (shares its HTTP client across cases).
    providers: dict[str, TryOnProvider | Exception] = {}
    for name, e in entries.items():
        try:
            providers[name] = build_tryon(name, **e.settings)
        except Exception as exc:
            providers[name] = exc
    limits = {name: asyncio.Semaphore(PER_PROVIDER_CONCURRENCY) for name in entries}

    rows = await asyncio.gather(
        *(
            run_case(e, providers[name], case, args.scene, out, limits[name])
            for case in cases
            for name, e in entries.items()
        )
    )

    with (out / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = summarize(rows)
    write_html(out, cases, rows, summary)

    print("\nProvider          success  avg time  total cost")
    for s in summary:
        cost = "unknown" if s["total_cost_usd"] is None else f"${s['total_cost_usd']}"
        print(f"{s['provider']:<17} {s['success']:>7}  {secs(s['avg_seconds']):>8}  {cost:>10}")
    print(f"\nOpen: {out / 'index.html'}")


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    asyncio.run(main())
