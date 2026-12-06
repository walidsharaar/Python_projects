"""Generate all Seewind source systems.

uv run python -m generator                 
uv run python -m generator --scale 0.1      
"""

from __future__ import annotations

import argparse
import logging
import random
import shutil
import time
from datetime import date
from pathlib import Path

from faker import Faker

from . import agency, bank, crm, donations, finance, petitions, web_events
from .common import DefectLog, Settings

SOURCE_DIRS = ["crm", "agency", "bank", "api", "petitions", "web_events", "finance"]
log = logging.getLogger("generator")


def run(cfg: Settings) -> dict[str, list[Path]]:
    """Build every source system and write it to cfg.out_dir. Returns the files per source."""
    for name in SOURCE_DIRS:  # only remove what this generator owns
        shutil.rmtree(cfg.out_dir / name, ignore_errors=True)
    cfg.out_dir.mkdir(parents=True, exist_ok=True)

    def rng(name: str) -> random.Random:
        return random.Random(f"{cfg.seed}-{name}")  # independent stream per source

    fake = Faker("de_DE")
    fake.seed_instance(cfg.seed)
    defects = DefectLog()
    files: dict[str, list[Path]] = {}

    log.info("CRM ...")
    crm_data = crm.build(cfg, rng("crm"), fake, defects)
    files["crm"] = [crm.write(cfg, crm_data)]

    log.info("Agency ...")
    files["agency"] = agency.write(cfg, rng("agency"), crm_data.agency_signups, defects)

    log.info("Bank ...")
    entries = bank.build(cfg, rng("bank"), crm_data, defects)
    files["bank"] = bank.write(cfg, entries, defects)

    log.info("Donation API ...")
    donation_rows = donations.build(cfg, rng("api"), fake, crm_data, defects)
    files["api"] = [donations.write(cfg, donation_rows)]

    log.info("Petitions ...")
    signature_rows = petitions.build(cfg, rng("petitions"), fake, crm_data, defects)
    files["petitions"] = petitions.write(cfg, signature_rows)

    log.info("Web events ...")
    events = web_events.build(cfg, rng("web"), donation_rows, signature_rows, defects)
    out = web_events.write(cfg, events)
    files["web_events"] = sorted(out.rglob("*.parquet"))

    log.info("Finance ...")
    totals = finance.build(cfg, rng("finance"), entries, donation_rows, defects)
    files["finance"] = [finance.write(cfg, totals)]

    _write_answer_key(cfg, defects)
    _summary(
        files,
        {
            "crm": f"{len(crm_data.supporters):,} supporters, {len(crm_data.mandates):,} mandates, "
            f"{len(crm_data.consents):,} consents",
            "agency": f"{len(crm_data.agency_signups):,} sign-ups",
            "bank": f"{len(entries):,} entries",
            "api": f"{len(donation_rows):,} donations",
            "petitions": f"{len(signature_rows):,} signatures",
            "web_events": f"{len(events):,} events",
            "finance": f"{len(totals):,} month x account rows",
        },
    )
    return files


def _write_answer_key(cfg: Settings, defects: DefectLog) -> None:
    lines = [
        "# Answer key: planted data-quality defects",
        "",
        "Spoiler. Try to find these yourself with dbt tests before reading.",
        "",
    ]
    for source, items in defects.items.items():
        lines.append(f"## {source}")
        lines.extend(f"- {text}" for text in items)
        lines.append("")
    (cfg.out_dir / "ANSWER_KEY.md").write_text("\n".join(lines), encoding="utf-8")


def _summary(files: dict[str, list[Path]], rows: dict[str, str]) -> None:
    log.info("%-11s %6s %10s  %s", "source", "files", "size", "content")
    for name, paths in files.items():
        size = sum(p.stat().st_size for p in paths) / 1_048_576
        log.info("%-11s %6d %8.1f MB  %s", name, len(paths), size, rows[name])


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the Seewind source systems")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scale", type=float, default=1.0, help="row count multiplier")
    parser.add_argument("--out", type=Path, default=Path("data/sources"))
    parser.add_argument(
        "--end",
        type=date.fromisoformat,
        default=Settings.end,
        help="last day the source systems deliver (YYYY-MM-DD)",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"
    )
    started = time.perf_counter()
    run(Settings(seed=args.seed, scale=args.scale, out_dir=args.out, end=args.end))
    log.info("done in %.1f s -> %s", time.perf_counter() - started, args.out.resolve())


if __name__ == "__main__":
    main()
