"""Source 6: website tracking events, delivered as Hive-partitioned Parquet files.

Layout: web_events/event_year=YYYY/event_month=M/data_0.parquet
event_ts is UTC. donation_completed events carry the PayFlow donation id.
"""

from __future__ import annotations

import random
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd

from .common import DefectLog, Settings, random_datetime, weighted

PAGES = {
    "/": 30,
    "/themen/meere": 12,
    "/themen/klima": 12,
    "/themen/wald": 8,
    "/ueber-uns": 6,
    "/presse": 3,
    "/jobs": 4,
    "/kontakt": 3,
    "/petitionen": 10,
    "/spenden": 12,
}
DEVICES = {"mobile": 62, "desktop": 32, "tablet": 6}
REFERRERS = {"google.com": 40, None: 30, "facebook.com": 10, "instagram.com": 10, "newsletter": 10}


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def build(
    cfg: Settings,
    rng: random.Random,
    donations: list[dict],
    petitions: list[dict],
    defects: DefectLog,
) -> pd.DataFrame:
    events: list[tuple] = []
    counter = 0

    def add(
        ts: datetime,
        anon: str,
        session: str,
        name: str,
        page: str,
        device: str,
        referrer: str | None,
        utm_source: str | None,
        utm_campaign: str | None,
        donation_id: str | None = None,
        signature_id: str | None = None,
    ) -> None:
        nonlocal counter
        counter += 1
        events.append(
            (
                f"evt_{counter:09d}",
                ts.replace(tzinfo=None),
                anon,
                session,
                name,
                page,
                device,
                referrer,
                utm_source,
                utm_campaign,
                donation_id,
                signature_id,
            )
        )

    def visitor() -> tuple[str, str, str]:
        anon = f"a{rng.getrandbits(40):010x}"
        return anon, f"s{rng.getrandbits(40):010x}", weighted(rng, DEVICES)

    # Browsing sessions without conversion
    for _ in range(cfg.n(55_000)):
        anon, session, device = visitor()
        ts = random_datetime(rng, cfg.start, cfg.end).replace(tzinfo=UTC)
        referrer = weighted(rng, REFERRERS)
        for step in range(rng.choice([1, 1, 2, 3, 4, 6])):
            page = weighted(rng, PAGES)
            add(
                ts + timedelta(seconds=step * rng.randint(10, 120)),
                anon,
                session,
                "page_view",
                page,
                device,
                referrer if step == 0 else None,
                None,
                None,
            )
            if page == "/spenden" and rng.random() < 0.3:
                add(
                    ts + timedelta(seconds=step * 120 + 30),
                    anon,
                    session,
                    "donate_click",
                    page,
                    device,
                    None,
                    None,
                    None,
                )

    # Donation funnels that end in a PayFlow donation
    for d in donations:
        anon, session, device = visitor()
        done = _parse_utc(d["created_at"])
        utm = d["utm"] or {}
        start = done - timedelta(minutes=rng.randint(2, 15))
        add(
            start,
            anon,
            session,
            "page_view",
            "/spenden",
            device,
            "newsletter" if utm.get("source") == "newsletter" else None,
            utm.get("source"),
            utm.get("campaign"),
        )
        add(
            start + timedelta(seconds=40),
            anon,
            session,
            "donate_click",
            "/spenden",
            device,
            None,
            utm.get("source"),
            utm.get("campaign"),
        )
        if d["status"] != "failed":
            add(
                done,
                anon,
                session,
                "donation_completed",
                "/spenden/danke",
                device,
                None,
                utm.get("source"),
                utm.get("campaign"),
                donation_id=d["id"],
            )

    # Petition signatures made on the website
    for p in petitions:
        if p["client"] != "web":
            continue
        signed = p["signed_at"].astimezone(UTC)
        anon, session, device = visitor()
        track = p["tracking"] or {}
        slug = f"/petitionen/{p['petition']['id'].lower()}"
        add(
            signed - timedelta(seconds=rng.randint(30, 300)),
            anon,
            session,
            "page_view",
            slug,
            device,
            None,
            track.get("utm_source"),
            track.get("utm_campaign"),
        )
        add(
            signed,
            anon,
            session,
            "petition_signed",
            slug,
            device,
            None,
            track.get("utm_source"),
            track.get("utm_campaign"),
            signature_id=p["signature_id"],
        )

    # At-least-once delivery: some events arrive twice with the same event_id
    dupes = rng.sample(events, k=len(events) // 200)
    events.extend(dupes)

    df = pd.DataFrame(
        events,
        columns=[
            "event_id",
            "event_ts",
            "anonymous_id",
            "session_id",
            "event_name",
            "page_path",
            "device_type",
            "referrer",
            "utm_source",
            "utm_campaign",
            "donation_id",
            "signature_id",
        ],
    )
    df = df[df["event_ts"] <= datetime.combine(cfg.end, datetime.max.time())]
    df = df.sort_values(["event_ts", "event_id"], kind="stable").reset_index(drop=True)
    defects.add(
        "web",
        f"{len(dupes)} events delivered twice (same event_id): at-least-once "
        "delivery from the tracking pipeline.",
    )
    defects.add(
        "web",
        "event_ts is UTC without a time zone marker. donation_completed links to "
        "PayFlow donations via donation_id; petition_signed via signature_id. "
        "Failed donations have no donation_completed event.",
    )
    return df


def write(cfg: Settings, df: pd.DataFrame) -> Path:
    out = cfg.out_dir / "web_events"
    if out.exists():
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        con.execute("SET threads TO 1")  # stable row order and file names
        con.register("events", df)
        con.execute(f"""
            COPY (
                SELECT *, year(event_ts) AS event_year, month(event_ts) AS event_month
                FROM events
                ORDER BY event_ts, event_id
            ) TO '{out.as_posix()}' (FORMAT parquet, PARTITION_BY (event_year, event_month))
        """)
    finally:
        con.close()
    return out
