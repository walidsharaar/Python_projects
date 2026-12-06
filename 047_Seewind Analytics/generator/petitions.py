"""Source 5: petition platform, delivered as monthly gzipped JSON Lines files.

One JSON object per line, with nested objects (petition, person, tracking).
"""

from __future__ import annotations

import gzip
import json
import random
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from faker import Faker

from .common import DefectLog, Settings, ascii_slug, weighted
from .crm import Crm

BERLIN = ZoneInfo("Europe/Berlin")
FORMAT_CHANGE = date(2025, 10, 1)  # vendor switched timestamps from local+offset to UTC "Z"

# id, title, campaign, start, end, popularity
PETITIONS = [
    (
        "P-2401",
        "Stoppt Tiefseebergbau in der Nordsee",
        "MEER24",
        date(2024, 3, 4),
        date(2024, 9, 30),
        5,
    ),
    (
        "P-2402",
        "Keine neuen Ölbohrungen im Wattenmeer",
        "MEER24",
        date(2024, 5, 13),
        date(2024, 12, 31),
        3,
    ),
    (
        "P-2403",
        "Urwaldschutz ins EU-Lieferkettengesetz",
        "WALD24",
        date(2024, 9, 2),
        date(2025, 2, 28),
        4,
    ),
    ("P-2501", "Tempolimit 120 jetzt", "KLIMA25", date(2025, 2, 3), date(2025, 7, 31), 6),
    (
        "P-2502",
        "Mehrwegpflicht für Lieferdienste",
        "PLASTIK25",
        date(2025, 7, 1),
        date(2025, 12, 31),
        4,
    ),
    ("P-2503", "Pestizidfreie Kommunen", "BASIS", date(2025, 4, 14), date(2025, 10, 31), 2),
    (
        "P-2601",
        "Wattenmeer als Weltnaturerbe sichern",
        "WATT26",
        date(2026, 3, 2),
        date(2026, 9, 30),
        5,
    ),
    (
        "P-2602",
        "Moorschutzgesetz für Niedersachsen",
        "MOOR26",
        date(2026, 8, 3),
        date(2026, 11, 30),
        3,
    ),
]
UTM = {"facebook": 25, "instagram": 25, "newsletter": 20, "whatsapp": 15, "direct": 15}


def _signed_at(rng: random.Random, start: date, end: date) -> datetime:
    days = min(int(rng.expovariate(1 / 25)), (end - start).days)  # most sign in the first weeks
    local = datetime(start.year, start.month, start.day, tzinfo=BERLIN) + timedelta(
        days=days,
        hours=rng.choice(range(7, 24)),
        minutes=rng.randrange(60),
        seconds=rng.randrange(60),
    )
    return local


def _fmt(ts: datetime) -> str:
    if ts.date() >= FORMAT_CHANGE:
        return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ts.isoformat()


def build(
    cfg: Settings, rng: random.Random, fake: Faker, crm: Crm, defects: DefectLog
) -> list[dict]:
    known = [s for s in crm.supporters if s["email"] and s["status"] == "active"]
    weights = {p[0]: p[5] for p in PETITIONS}
    by_id = {p[0]: p for p in PETITIONS}
    rows = []
    for _ in range(cfg.n(60_000)):
        pid, title, campaign, start, end, _ = by_id[weighted(rng, weights)]
        end = min(end, cfg.end)
        signed = _signed_at(rng, start, end)
        if signed.date() > cfg.end:
            continue
        if rng.random() < 0.25:
            s = rng.choice(known)
            person = {
                "email": s["email"].strip(),
                "first_name": s["first_name"],
                "last_name": s["last_name"],
                "postcode": s["postcode"],
            }
        else:
            first, last = fake.first_name(), fake.last_name()
            person = {
                "email": f"{ascii_slug(first)}{rng.randint(1, 9999)}@"
                f"{rng.choice(['gmail.com', 'web.de', 'gmx.de', 'posteo.de'])}",
                "first_name": first,
                "last_name": last,
                "postcode": fake.postcode(),
            }
        if rng.random() < 0.1:
            person["postcode"] = None
        source = weighted(rng, UTM)
        rows.append(
            {
                "signature_id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                "signed_at": signed,
                "petition": {"id": pid, "title": title, "campaign_code": campaign},
                "person": person,
                "newsletter_opt_in": rng.random() < 0.35,
                "tracking": None
                if source == "direct"
                else {
                    "utm_source": source,
                    "utm_medium": "email" if source == "newsletter" else "social",
                    "utm_campaign": campaign.lower(),
                },
                "client": weighted(rng, {"web": 70, "app": 30}),
            }
        )

    # Double submissions: the same person signs the same petition again minutes later
    doubles = []
    for row in rng.sample(rows, k=len(rows) // 50):
        dup = json.loads(json.dumps(row, default=str))
        dup["signature_id"] = str(uuid.UUID(int=rng.getrandbits(128), version=4))
        dup["signed_at"] = row["signed_at"] + timedelta(minutes=rng.randint(1, 15))
        if rng.random() < 0.5:
            dup["person"]["email"] = dup["person"]["email"].upper()
        doubles.append(dup)
    rows.extend(doubles)
    rows.sort(key=lambda r: r["signed_at"])

    defects.add(
        "petitions",
        f"{len(doubles)} double signatures: same petition + same email "
        "(sometimes upper-cased) within 15 minutes, new signature_id.",
    )
    defects.add(
        "petitions",
        "Timestamp format changes on 2025-10-01: before, local time with "
        "offset (+01:00 winter / +02:00 summer); after, UTC with 'Z'.",
    )
    defects.add(
        "petitions",
        "About 10 % of signatures have person.postcode = null; tracking is "
        "null for direct visits. About 25 % of signers are CRM supporters "
        "(match by email).",
    )
    return rows


def write(cfg: Settings, rows: list[dict]) -> list[Path]:
    out = cfg.out_dir / "petitions"
    out.mkdir(parents=True, exist_ok=True)
    by_month: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_month[f"{row['signed_at']:%Y-%m}"].append(row)
    paths = []
    for month, items in sorted(by_month.items()):
        path = out / f"signatures_{month}.jsonl.gz"
        # mtime=0 keeps the files byte-identical between runs
        with gzip.GzipFile(path, "wb", mtime=0) as gz:
            for row in items:
                record = dict(row, signed_at=_fmt(row["signed_at"]))
                gz.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
        paths.append(path)
    return paths
