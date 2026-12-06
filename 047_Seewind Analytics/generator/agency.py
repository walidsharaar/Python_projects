"""Source 2: door-to-door fundraising agency "StrassenWerk GmbH".

Delivers one CSV per ISO week with the donors signed up on the street. Typical German
Excel export: semicolon separator, UTF-8 with BOM, dd.mm.yyyy dates, decimal comma.
"""

from __future__ import annotations

import csv
import random
from collections import defaultdict
from datetime import date
from pathlib import Path

from .common import DefectLog, Settings, break_iban, format_iban

RHYTHM = {"M": "monatlich", "Q": "vierteljährlich", "Y": "jährlich"}
SCHEMA_CHANGE = date(2025, 6, 30)  # Monday of 2025-KW27: the agency adds a "Kanal" column
BASE_COLUMNS = [
    "Agentur_Ref",
    "Datum",
    "Werber_ID",
    "Anrede",
    "Vorname",
    "Nachname",
    "Strasse",
    "PLZ",
    "Ort",
    "E-Mail",
    "IBAN",
    "Betrag",
    "Rhythmus",
    "Kampagne",
]


def _row(item: dict, rng: random.Random, broken: list[str]) -> dict:
    s, m = item["supporter"], item["mandate"]
    iban = m["iban"]
    if rng.random() < 0.01:
        iban = break_iban(iban)
        broken.append(m["agency_ref"])
    return {
        "Agentur_Ref": m["agency_ref"],
        "Datum": m["signed_date"].strftime("%d.%m.%Y"),
        "Werber_ID": item["fundraiser_id"],
        "Kanal": "Infostand" if item["booth"] else "Haustür",
        "Anrede": s["salutation"],
        "Vorname": s["first_name"],
        "Nachname": s["last_name"],
        "Strasse": s["street"] or "",
        "PLZ": s["postcode"] or "",
        "Ort": s["city"] or "",
        "E-Mail": (s["email"] or "").strip(),
        "IBAN": format_iban(iban),
        "Betrag": f"{m['amount']:.2f}".replace(".", ","),
        "Rhythmus": RHYTHM[m["frequency"]],
        "Kampagne": m["campaign_code"],
    }


def write(cfg: Settings, rng: random.Random, signups: list[dict], defects: DefectLog) -> list[Path]:
    out = cfg.out_dir / "agency"
    out.mkdir(parents=True, exist_ok=True)
    by_week: dict[tuple[int, int], list[dict]] = defaultdict(list)
    broken: list[str] = []
    for item in sorted(signups, key=lambda x: x["mandate"]["agency_ref"]):
        iso = item["mandate"]["signed_date"].isocalendar()
        by_week[(iso.year, iso.week)].append(_row(item, rng, broken))

    # Resubmitted rows: some sign-ups appear again in the following week's file
    weeks = sorted(by_week)
    resent = 0
    for prev, nxt in zip(weeks, weeks[1:], strict=False):
        for row in by_week[prev]:
            if rng.random() < 0.02:
                by_week[nxt].append(dict(row))
                resent += 1

    paths = []
    for year, week in weeks:
        monday = date.fromisocalendar(year, week, 1)
        columns = list(BASE_COLUMNS)
        if monday >= SCHEMA_CHANGE:
            columns.insert(3, "Kanal")
        path = out / f"strassenwerk_neuspender_{year}-KW{week:02d}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns, delimiter=";", extrasaction="ignore")
            writer.writeheader()
            writer.writerows(by_week[(year, week)])
        paths.append(path)

    defects.add(
        "agency",
        f"{resent} rows were delivered again in the following week's file (same Agentur_Ref).",
    )
    defects.add(
        "agency",
        f"{len(broken)} IBANs have wrong check digits (typos on the tablet): "
        + ", ".join(broken[:10])
        + ("…" if len(broken) > 10 else "")
        + ".",
    )
    iso = SCHEMA_CHANGE.isocalendar()
    defects.add(
        "agency",
        f"Schema drift: from {iso.year}-KW{iso.week:02d} a new column 'Kanal' "
        "appears in 4th "
        "position. IBANs are formatted with spaces; Betrag uses a decimal comma; "
        "files are UTF-8 with BOM and ';' separated.",
    )
    defects.add(
        "agency",
        "Join key to the CRM is Agentur_Ref = mandates.agency_ref. The CRM "
        "record is created 3–10 days after the sign-up date.",
    )
    return paths
