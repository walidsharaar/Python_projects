"""Shared settings and helpers for the synthetic source systems."""

from __future__ import annotations

import random
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Settings:
    """Run settings. Everything is derived from the seed, so runs are reproducible."""

    seed: int = 42
    scale: float = 1.0
    start: date = date(2024, 1, 1)  # first day delivered by the source systems
    end: date = date(2026, 11, 30)  # last day delivered by the source systems
    history_start: date = date(2019, 1, 1)  # CRM records go back further than the deliveries
    out_dir: Path = Path("data/sources")

    def n(self, base: int) -> int:
        """Scale a base row count."""
        return max(1, round(base * self.scale))


@dataclass
class DefectLog:
    """Collects planted data-quality defects for the answer key."""

    items: dict[str, list[str]] = field(default_factory=dict)

    def add(self, source: str, text: str) -> None:
        self.items.setdefault(source, []).append(text)


def money(value: float | str | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(CENT, ROUND_HALF_UP)


def weighted(rng: random.Random, options: dict):
    keys = list(options)
    return rng.choices(keys, weights=[options[k] for k in keys], k=1)[0]


def random_datetime(rng: random.Random, start: date, end: date) -> datetime:
    """Uniform datetime between start 00:00 and end 23:59:59, daytime-weighted."""
    day = start + timedelta(days=rng.randrange((end - start).days + 1))
    hour = rng.choices(
        range(24),
        weights=[1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 8, 8, 8, 8, 8, 8, 9, 10, 11, 11, 9, 5, 2],
    )[0]
    return datetime(day.year, day.month, day.day, hour, rng.randrange(60), rng.randrange(60))


def month_starts(start: date, end: date) -> Iterator[date]:
    current = date(start.year, start.month, 1)
    while current <= end:
        yield current
        current = date(current.year + current.month // 12, current.month % 12 + 1, 1)


def month_end(d: date) -> date:
    nxt = date(d.year + d.month // 12, d.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def add_business_days(d: date, n: int) -> date:
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def collection_day(year: int, month: int) -> date:
    """SEPA direct debit due date: the 1st, moved to the next business day (and past 1 Jan)."""
    d = date(year, month, 2 if month == 1 else 1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def ascii_slug(text: str) -> str:
    text = text.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "".join(ch for ch in text if ch.isalnum())


def iban_is_valid(iban: str) -> bool:
    compact = iban.replace(" ", "").upper()
    if len(compact) < 15 or not compact[:2].isalpha():
        return False
    rearranged = compact[4:] + compact[:4]
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(digits) % 97 == 1


def german_iban(rng: random.Random) -> str:
    """Valid German IBAN: DEkk + 8-digit bank code + 10-digit account number."""
    bban = f"{rng.randrange(10_000_000, 99_999_999)}{rng.randrange(10**10):010d}"
    check = 98 - int("".join(str(int(ch, 36)) for ch in bban + "DE00")) % 97
    return f"DE{check:02d}{bban}"


def break_iban(iban: str) -> str:
    """Return the IBAN with wrong check digits (a typo a fundraiser could make)."""
    check = int(iban[2:4])
    return f"{iban[:2]}{(check + 7) % 100:02d}{iban[4:]}"


def format_iban(iban: str) -> str:
    return " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))
