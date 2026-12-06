"""Source 4: online donations from the payment provider "PayFlow".

The provider exposes a REST API (see api_server.py). The generator writes the API's
backing data to donations.json; the ingestion must read it through the API, never the file.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from faker import Faker

from .common import DefectLog, Settings, ascii_slug, random_datetime, weighted
from .crm import CAMPAIGNS, Crm

AMOUNTS = {10: 15, 15: 8, 20: 18, 25: 12, 30: 10, 50: 15, 75: 4, 100: 10, 150: 2, 250: 3, 500: 1}
METHODS = {"card": 35, "paypal": 40, "sepa": 20, "applepay": 5}
COUNTRIES = {"DE": 90, "AT": 5, "CH": 3, "NL": 2}
MONTH_WEIGHT = {
    1: 0.8,
    2: 0.7,
    3: 0.9,
    4: 0.8,
    5: 0.8,
    6: 0.9,
    7: 0.8,
    8: 0.8,
    9: 0.9,
    10: 1.0,
    11: 1.4,
    12: 2.6,
}
UTM_SOURCES = {"newsletter": 30, "facebook": 20, "instagram": 20, "google": 20, "tiktok": 10}


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _campaign(rng: random.Random, when: date) -> str | None:
    running = [
        c[0]
        for c in CAMPAIGNS
        if c[2] == "online" and c[3] <= when and (c[4] is None or when <= c[4])
    ]
    if running and rng.random() < 0.65:
        return rng.choice(running)
    return None if rng.random() < 0.5 else "BASIS"


def build(
    cfg: Settings, rng: random.Random, fake: Faker, crm: Crm, defects: DefectLog
) -> list[dict]:
    known = [s for s in crm.supporters if s["email"] and s["status"] == "active"]
    end_ts = datetime(cfg.end.year, cfg.end.month, cfg.end.day, 23, 59, 59, tzinfo=UTC)
    donations = []
    lowercase_ccy = 0
    while len(donations) < cfg.n(30_000):
        created = random_datetime(rng, cfg.start, cfg.end).replace(tzinfo=UTC)
        if rng.random() > MONTH_WEIGHT[created.month] / 2.6:
            continue
        if rng.random() < 0.4:
            s = rng.choice(known)
            email = s["email"].strip()
            email = email.upper() if rng.random() < 0.05 else email
            donor = {
                "email": email,
                "first_name": s["first_name"],
                "last_name": s["last_name"],
                "country": "DE",
            }
        else:
            first, last = fake.first_name(), fake.last_name()
            donor = {
                "email": f"{ascii_slug(first)}.{ascii_slug(last)}{rng.randint(1, 999)}"
                f"@{rng.choice(['gmail.com', 'web.de', 'gmx.de', 'gmx.at'])}",
                "first_name": first,
                "last_name": last,
                "country": weighted(rng, COUNTRIES),
            }
        if rng.random() < 0.1:
            amount = f"{rng.randint(5, 300)}.{rng.choice(['00', '50', '99'])}"
        else:
            amount = f"{weighted(rng, AMOUNTS)}.00"
        currency = "EUR"
        if rng.random() < 0.005:
            currency = "eur"
            lowercase_ccy += 1

        status = "succeeded"
        updated = created + timedelta(seconds=rng.randint(2, 90))
        roll = rng.random()
        if end_ts - created < timedelta(days=3) and roll < 0.3:
            status = "pending"
        elif roll < 0.05:
            status = "failed"
        elif roll < 0.08:
            refund_at = created + timedelta(days=rng.randint(1, 60), hours=rng.randint(0, 23))
            if refund_at <= end_ts:
                status, updated = "refunded", refund_at

        campaign = _campaign(rng, created.date())
        utm = None
        if rng.random() > 0.3:
            source = weighted(rng, UTM_SOURCES)
            utm = {
                "source": source,
                "medium": "email"
                if source == "newsletter"
                else ("cpc" if source == "google" else "social"),
                "campaign": (campaign or "always_on").lower(),
            }
        donations.append(
            {
                "id": f"don_{rng.getrandbits(48):012x}",
                "created_at": _iso(created),
                "updated_at": _iso(updated),
                "status": status,
                "amount": amount,
                "currency": currency,
                "payment_method": weighted(rng, METHODS),
                "recurring": False,
                "donor": donor,
                "campaign_code": campaign,
                "utm": utm,
            }
        )
    donations.sort(key=lambda d: (d["updated_at"], d["id"]))
    refunded = sum(d["status"] == "refunded" for d in donations)
    defects.add(
        "api",
        f'amount is a string ("25.00"); {lowercase_ccy} records have currency '
        "'eur' in lower case.",
    )
    defects.add(
        "api",
        f"{refunded} donations were refunded later: same id, status changes to "
        "'refunded' and updated_at moves forward. A full reload hides this; "
        "incremental loads must merge on id.",
    )
    defects.add(
        "api",
        "About 40 % of donors are existing CRM supporters, matched only by "
        "email (sometimes upper-cased). Timestamps are UTC with 'Z'.",
    )
    return donations


def write(cfg: Settings, donations: list[dict]) -> Path:
    path = cfg.out_dir / "api" / "donations.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(donations, ensure_ascii=False), encoding="utf-8")
    return path
