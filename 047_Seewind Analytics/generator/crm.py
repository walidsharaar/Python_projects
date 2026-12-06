"""Source 1: fundraising CRM, delivered as a SQLite database.

Tables: supporters, mandates (SEPA direct debit), consents (GDPR consent history), campaigns.
"""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from faker import Faker

from .common import (
    DefectLog,
    Settings,
    ascii_slug,
    german_iban,
    money,
    random_datetime,
    weighted,
)

CHANNELS = {"agency": 35, "online": 30, "petition": 20, "event": 10, "mail": 5}
MANDATE_SHARE = {"agency": 1.0, "online": 0.3, "petition": 0.08, "event": 0.4, "mail": 0.15}
AMOUNTS = {5: 10, 10: 25, 12: 15, 15: 15, 20: 15, 25: 8, 30: 6, 50: 5, 100: 1}
FREQUENCIES = {"M": 75, "Q": 15, "Y": 10}  # CRM codes: monthly, quarterly, yearly
DOMAINS = {
    "web.de": 22,
    "gmx.de": 22,
    "gmail.com": 25,
    "t-online.de": 12,
    "posteo.de": 5,
    "outlook.de": 8,
    "icloud.com": 6,
}
CANCEL_REASONS = [
    "Finanzielle Gründe",
    "Kein Interesse mehr",
    "Unterstützt andere Organisation",
    "Umzug ins Ausland",
    "Ohne Angabe",
    "Unzufrieden mit Kontakt",
]

# code, name, channel, start, end, budget_eur, owner_team
CAMPAIGNS = [
    ("BASIS", "Allgemeine Spenden", "all", date(2019, 1, 1), None, None, "Fundraising"),
    ("HT-NORD", "Haustürwerbung Nord", "agency", date(2019, 1, 1), None, 420000, "Fundraising"),
    ("HT-SUED", "Haustürwerbung Süd", "agency", date(2022, 3, 1), None, 380000, "Fundraising"),
    (
        "MEER24",
        "Meere ohne Plastik 2024",
        "online",
        date(2024, 3, 1),
        date(2024, 8, 31),
        85000,
        "Kampagnen",
    ),
    (
        "WALD24",
        "Urwälder schützen",
        "online",
        date(2024, 9, 1),
        date(2024, 11, 30),
        60000,
        "Kampagnen",
    ),
    (
        "XMAS24",
        "Weihnachtsmailing 2024",
        "online",
        date(2024, 11, 15),
        date(2024, 12, 31),
        40000,
        "CRM",
    ),
    (
        "KLIMA25",
        "Klimagerechtigkeit jetzt",
        "online",
        date(2025, 2, 1),
        date(2025, 6, 30),
        95000,
        "Kampagnen",
    ),
    (
        "PLASTIK25",
        "Einwegplastik stoppen",
        "online",
        date(2025, 7, 1),
        date(2025, 10, 31),
        70000,
        "Kampagnen",
    ),
    (
        "XMAS25",
        "Weihnachtsmailing 2025",
        "online",
        date(2025, 11, 15),
        date(2025, 12, 31),
        45000,
        "CRM",
    ),
    (
        "WATT26",
        "Wattenmeer bewahren",
        "online",
        date(2026, 3, 1),
        date(2026, 7, 31),
        90000,
        "Kampagnen",
    ),
    (
        "MOOR26",
        "Moore sind Klimaschützer",
        "online",
        date(2026, 8, 1),
        date(2026, 12, 31),
        75000,
        "Kampagnen",
    ),
    ("INFO", "Infostände und Events", "event", date(2019, 1, 1), None, 30000, "Events"),
]


@dataclass
class Crm:
    supporters: list[dict] = field(default_factory=list)
    mandates: list[dict] = field(default_factory=list)
    consents: list[dict] = field(default_factory=list)
    agency_signups: list[dict] = field(default_factory=list)


def active_campaign(rng: random.Random, channel: str, when: date) -> str:
    if channel == "agency":
        return rng.choice(["HT-NORD", "HT-SUED"]) if when >= date(2022, 3, 1) else "HT-NORD"
    if channel == "event":
        return "INFO"
    running = [
        c[0]
        for c in CAMPAIGNS
        if c[2] == "online" and c[3] <= when and (c[4] is None or when <= c[4])
    ]
    return rng.choice(running) if running and rng.random() < 0.7 else "BASIS"


def _email(rng: random.Random, first: str, last: str, taken: set[str]) -> str:
    base = f"{ascii_slug(first)}.{ascii_slug(last)}"
    if rng.random() < 0.35:
        base += str(rng.randint(1, 99))
    email = f"{base}@{weighted(rng, DOMAINS)}"
    while email in taken:
        email = f"{base}{rng.randint(100, 999)}@{weighted(rng, DOMAINS)}"
    taken.add(email)
    return email


def _ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def build(cfg: Settings, rng: random.Random, fake: Faker, defects: DefectLog) -> Crm:
    crm = Crm()
    taken: set[str] = set()
    n = cfg.n(10_000)
    mandate_no = 0

    for i in range(1, n + 1):
        channel = weighted(rng, CHANNELS)
        created = random_datetime(rng, cfg.history_start, cfg.end)
        female = rng.random() < 0.54
        first = fake.first_name_female() if female else fake.first_name_male()
        last = fake.last_name()
        has_email = rng.random() > 0.08
        supporter = {
            "supporter_id": f"SW-{i:06d}",
            "salutation": "Frau" if female else "Herr",
            "first_name": first,
            "last_name": last,
            "email": _email(rng, first, last, taken) if has_email else None,
            "phone": fake.phone_number() if rng.random() < 0.45 else None,
            "street": fake.street_address(),
            "postcode": fake.postcode(),
            "city": fake.city(),
            "country_code": "DE",
            "birth_date": date(rng.randint(1934, 2006), rng.randint(1, 12), rng.randint(1, 28)),
            "source_channel": channel,
            "status": "active",
            "created_at": created,
            "updated_at": created + timedelta(days=rng.randint(0, 400)),
        }
        supporter["updated_at"] = min(
            supporter["updated_at"], datetime.combine(cfg.end, datetime.max.time())
        )
        crm.supporters.append(supporter)

        if has_email:
            crm.consents.append(
                {
                    "supporter_id": supporter["supporter_id"],
                    "channel": "email",
                    "status": "granted",
                    "changed_at": created,
                }
            )
            if rng.random() < 0.2:
                withdrawn = created + timedelta(days=rng.randint(10, 900))
                if withdrawn.date() <= cfg.end:
                    crm.consents.append(
                        {
                            "supporter_id": supporter["supporter_id"],
                            "channel": "email",
                            "status": "withdrawn",
                            "changed_at": withdrawn,
                        }
                    )
        for ch, share in (("post", 0.6), ("phone", 0.15)):
            if rng.random() < share:
                crm.consents.append(
                    {
                        "supporter_id": supporter["supporter_id"],
                        "channel": ch,
                        "status": "granted",
                        "changed_at": created,
                    }
                )

        if rng.random() >= MANDATE_SHARE[channel]:
            continue

        mandate_no += 1
        signed = created.date()
        agency_ref = None
        if channel == "agency":
            # The fundraiser signs the donor up on the street; the CRM record is created
            # when the agency file is imported a few days later.
            signed = created.date() - timedelta(days=rng.randint(3, 10))
            agency_ref = "pending"  # numbered in signing order after the loop
        cancelled = None
        reason = None
        if rng.random() < 0.32:
            cancelled = signed + timedelta(days=int(rng.expovariate(1 / 420)) + 20)
            if cancelled > cfg.end:
                cancelled = None
            else:
                reason = rng.choice(CANCEL_REASONS)
        holder = f"{first} {last}"
        if rng.random() < 0.08:
            holder = f"{fake.first_name()} {last}"  # spouse's account
        mandate = {
            "mandate_id": f"SWM{mandate_no:07d}",
            "supporter_id": supporter["supporter_id"],
            "iban": german_iban(rng),
            "account_holder": holder,
            "amount": float(money(weighted(rng, AMOUNTS))),
            "frequency": weighted(rng, FREQUENCIES),
            "signed_date": signed,
            "cancelled_date": cancelled,
            "cancel_reason": reason,
            "campaign_code": active_campaign(rng, channel, signed),
            "agency_ref": agency_ref,
            "created_at": created,
        }
        crm.mandates.append(mandate)
        if agency_ref and cfg.start <= signed <= cfg.end:
            # Snapshot: the agency file shows the data as captured on the street,
            # before any later CRM changes.
            crm.agency_signups.append(
                {
                    "supporter": dict(supporter),
                    "mandate": dict(mandate),
                    "fundraiser_id": f"W{rng.randint(101, 164)}",
                    "booth": rng.random() < 0.2,
                }
            )

    _number_agency_refs(crm)
    _plant_defects(cfg, rng, fake, crm, defects, taken)
    return crm


def _number_agency_refs(crm: Crm) -> None:
    """The agency numbers its sign-ups in the order they were signed."""
    agency = sorted(
        (m for m in crm.mandates if m["agency_ref"]),
        key=lambda m: (m["signed_date"], m["mandate_id"]),
    )
    refs = {m["mandate_id"]: f"HT{i:07d}" for i, m in enumerate(agency, start=1)}
    for m in agency:
        m["agency_ref"] = refs[m["mandate_id"]]
    for item in crm.agency_signups:
        item["mandate"]["agency_ref"] = refs[item["mandate"]["mandate_id"]]


def _plant_defects(
    cfg: Settings, rng: random.Random, fake: Faker, crm: Crm, defects: DefectLog, taken: set[str]
) -> None:
    sups = crm.supporters

    # Deceased and GDPR-erased supporters
    deceased = rng.sample(sups, k=max(1, len(sups) // 100))
    for s in deceased:
        s["status"] = "deceased"
    erased = rng.sample([s for s in sups if s["status"] == "active"], k=max(1, len(sups) // 100))
    for s in erased:
        s.update(
            status="erased",
            first_name="ANONYMISIERT",
            last_name="ANONYMISIERT",
            email=None,
            phone=None,
            street=None,
            birth_date=None,
        )
    defects.add(
        "crm",
        f"{len(erased)} supporters are GDPR-erased (status 'erased', names "
        "'ANONYMISIERT'); they keep their mandates and donation history.",
    )

    # Duplicates: the same person registered again later, slightly different
    originals = rng.sample(
        [s for s in sups if s["status"] == "active"], k=max(1, len(sups) * 3 // 100)
    )
    next_id = len(sups) + 1
    variants = {"upper": 0, "space": 0, "none": 0, "same": 0}
    for orig in originals:
        dup = dict(orig)
        dup["supporter_id"] = f"SW-{next_id:06d}"
        next_id += 1
        dup["created_at"] = orig["created_at"] + timedelta(days=rng.randint(30, 500))
        if dup["created_at"].date() > cfg.end:
            dup["created_at"] = datetime.combine(cfg.end, datetime.min.time())
        dup["updated_at"] = dup["created_at"]
        dup["source_channel"] = rng.choice(["petition", "online", "event"])
        dup["phone"] = None
        kind = rng.choice(list(variants)) if orig["email"] else "none"
        if kind == "upper" and orig["email"]:
            dup["email"] = orig["email"][0].upper() + orig["email"][1:]
        elif kind == "space" and orig["email"]:
            dup["email"] = orig["email"] + " "
        elif kind == "none":
            dup["email"] = None
        variants[kind] += 1
        if rng.random() < 0.3:
            dup["last_name"] = (
                orig["last_name"].replace("ü", "ue").replace("ö", "oe").replace("ä", "ae")
            )
        sups.append(dup)
    defects.add(
        "crm",
        f"{len(originals)} duplicate supporters (same first/last name and "
        f"address, created later). Email variants: {variants['upper']} first letter "
        f"upper-cased, {variants['space']} trailing space, {variants['none']} email "
        f"missing, {variants['same']} identical email. Some last names written "
        "with ue/oe/ae instead of umlauts.",
    )

    # Postcodes that lost their leading zero (stored as a number somewhere upstream)
    lost = 0
    for s in sups:
        if s["postcode"] and s["postcode"].startswith("0") and rng.random() < 0.3:
            s["postcode"] = s["postcode"].lstrip("0")
            lost += 1
    defects.add(
        "crm",
        f"{lost} postcodes lost their leading zero (e.g. '1067' instead of "
        "'01067', eastern Germany).",
    )

    # Implausible birth dates
    future = rng.sample([s for s in sups if s["birth_date"]], k=5)
    for s in future:
        s["birth_date"] = date(rng.randint(2030, 2045), rng.randint(1, 12), rng.randint(1, 28))
    placeholder = [s for s in sups if s["birth_date"] and rng.random() < 0.01]
    for s in placeholder:
        s["birth_date"] = date(1900, 1, 1)
    defects.add(
        "crm",
        f"5 birth dates in the future; {len(placeholder)} birth dates are the "
        "placeholder 1900-01-01.",
    )

    # Mandates cancelled before they were signed
    broken = rng.sample([m for m in crm.mandates if m["cancelled_date"]], k=3)
    for m in broken:
        m["cancelled_date"] = m["signed_date"] - timedelta(days=rng.randint(5, 60))
    defects.add(
        "crm",
        "3 mandates have cancelled_date before signed_date: "
        + ", ".join(m["mandate_id"] for m in broken)
        + ".",
    )

    defects.add(
        "crm",
        "Frequency is stored as CRM codes M/Q/Y, not words. created_at/updated_at "
        "are local time (Europe/Berlin) without a time zone.",
    )


DDL = """
CREATE TABLE campaigns (
    campaign_code TEXT PRIMARY KEY,
    campaign_name TEXT NOT NULL,
    channel       TEXT NOT NULL,
    start_date    TEXT NOT NULL,
    end_date      TEXT,
    budget_eur    INTEGER,
    owner_team    TEXT
);
CREATE TABLE supporters (
    supporter_id   TEXT PRIMARY KEY,
    salutation     TEXT,
    first_name     TEXT,
    last_name      TEXT,
    email          TEXT,
    phone          TEXT,
    street         TEXT,
    postcode       TEXT,
    city           TEXT,
    country_code   TEXT,
    birth_date     TEXT,
    source_channel TEXT,
    status         TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE TABLE mandates (
    mandate_id     TEXT PRIMARY KEY,
    supporter_id   TEXT NOT NULL REFERENCES supporters (supporter_id),
    iban           TEXT NOT NULL,
    account_holder TEXT,
    amount         REAL NOT NULL,
    frequency      TEXT NOT NULL,
    signed_date    TEXT NOT NULL,
    cancelled_date TEXT,
    cancel_reason  TEXT,
    campaign_code  TEXT REFERENCES campaigns (campaign_code),
    agency_ref     TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE TABLE consents (
    consent_id   INTEGER PRIMARY KEY,
    supporter_id TEXT NOT NULL REFERENCES supporters (supporter_id),
    channel      TEXT NOT NULL,
    status       TEXT NOT NULL,
    changed_at   TEXT NOT NULL
);
"""


def write(cfg: Settings, crm: Crm) -> Path:
    path = cfg.out_dir / "crm" / "seewind_crm.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(DDL)
        con.executemany(
            "INSERT INTO campaigns VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (c[0], c[1], c[2], c[3].isoformat(), c[4].isoformat() if c[4] else None, c[5], c[6])
                for c in CAMPAIGNS
            ],
        )
        con.executemany(
            "INSERT INTO supporters VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    s["supporter_id"],
                    s["salutation"],
                    s["first_name"],
                    s["last_name"],
                    s["email"],
                    s["phone"],
                    s["street"],
                    s["postcode"],
                    s["city"],
                    s["country_code"],
                    s["birth_date"].isoformat() if s["birth_date"] else None,
                    s["source_channel"],
                    s["status"],
                    _ts(s["created_at"]),
                    _ts(s["updated_at"]),
                )
                for s in crm.supporters
            ],
        )
        con.executemany(
            "INSERT INTO mandates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    m["mandate_id"],
                    m["supporter_id"],
                    m["iban"],
                    m["account_holder"],
                    m["amount"],
                    m["frequency"],
                    m["signed_date"].isoformat(),
                    m["cancelled_date"].isoformat() if m["cancelled_date"] else None,
                    m["cancel_reason"],
                    m["campaign_code"],
                    m["agency_ref"],
                    _ts(m["created_at"]),
                    _ts(
                        max(
                            m["created_at"],
                            datetime.combine(m["cancelled_date"], datetime.min.time()),
                        )
                        if m["cancelled_date"]
                        else m["created_at"]
                    ),
                )
                for m in crm.mandates
            ],
        )
        con.executemany(
            "INSERT INTO consents (supporter_id, channel, status, changed_at) VALUES (?, ?, ?, ?)",
            [
                (c["supporter_id"], c["channel"], c["status"], _ts(c["changed_at"]))
                for c in sorted(crm.consents, key=lambda c: c["changed_at"])
            ],
        )
        con.commit()
    finally:
        con.close()
    return path
