"""Tests for the dlt ingestion into the DuckDB raw schema.

Every expected count is computed straight from the source files, independently of the
loader, so a dropped file, a skipped page or a doubled load makes a test fail.

Run: uv run pytest -q
"""

from __future__ import annotations

import csv
import gzip
import json
import sqlite3
import threading
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest
from openpyxl import load_workbook

from generator.__main__ import run
from generator.api_server import serve
from generator.common import Settings
from ingestion.__main__ import load

SCALE = 0.05
NS = {"c": "urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"}


@pytest.fixture(scope="module")
def sources(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("ingest") / "sources"
    run(Settings(scale=SCALE, out_dir=out))
    return out


@pytest.fixture(scope="module")
def warehouse(sources: Path, tmp_path_factory) -> dict:
    """One full load into a fresh DuckDB file, shared by the tests below."""
    work = tmp_path_factory.mktemp("warehouse")
    db = work / "seewind.duckdb"
    counts = load(sources, db, work / ".dlt")
    return {"db": db, "pipelines": work / ".dlt", "counts": counts}


def expected_counts(src: Path) -> dict[str, int]:
    """Row counts read directly from the delivered files."""
    con = sqlite3.connect(src / "crm" / "seewind_crm.sqlite")
    crm = {
        f"crm_{t}": con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608
        for t in ("supporters", "mandates", "consents", "campaigns")
    }
    con.close()

    agency = 0
    for f in (src / "agency").glob("*.csv"):
        with f.open(encoding="utf-8-sig", newline="") as fh:
            agency += sum(1 for _ in csv.DictReader(fh, delimiter=";"))

    bank_files = list((src / "bank").glob("*.xml"))
    entries = sum(len(ET.parse(f).getroot().findall(".//c:Ntry", NS)) for f in bank_files)

    petitions = 0
    for f in (src / "petitions").glob("*.jsonl.gz"):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            petitions += sum(1 for line in fh if line.strip())

    pattern = (src / "web_events" / "**" / "*.parquet").as_posix()
    with duckdb.connect() as con:
        web = con.execute("SELECT count(*) FROM read_parquet(?)", [pattern]).fetchone()[0]

    wb = load_workbook(src / "finance" / "Erloese_Spenden_Konten.xlsx", read_only=True)
    finance = sum(
        1
        for ws in wb.worksheets
        for row in ws.iter_rows(min_row=5, values_only=True)
        if any(v is not None for v in row)
    )
    wb.close()

    donations = json.loads((src / "api" / "donations.json").read_text(encoding="utf-8"))

    return {
        **crm,
        "agency_signups": agency,
        "bank_statements": len(bank_files),
        "bank_entries": entries,
        "petition_signatures": petitions,
        "web_events": web,
        "finance_ledger": finance,
        "payflow_donations": len(donations),
    }


def test_row_counts_match_the_source_files(sources: Path, warehouse: dict) -> None:
    assert warehouse["counts"] == expected_counts(sources)


def test_second_run_loads_nothing_twice(sources: Path, warehouse: dict) -> None:
    again = load(sources, warehouse["db"], warehouse["pipelines"])
    assert again == warehouse["counts"]


def test_raw_keeps_the_data_as_delivered(warehouse: dict) -> None:
    with duckdb.connect(str(warehouse["db"]), read_only=True) as con:
        # the duplicate bank statement is landed, not silently dropped
        resent = con.execute(
            "SELECT count(DISTINCT _source_file) FROM raw.bank_statements WHERE msg_id = ("
            "  SELECT msg_id FROM raw.bank_statements"
            "  WHERE _source_file LIKE '%KORREKTUR%')"
        ).fetchone()[0]
        # agency schema drift: the new column exists, older files have it empty
        kanal = con.execute(
            "SELECT count(*) FILTER (WHERE kanal IS NULL) > 0, count(kanal) > 0 "
            "FROM raw.agency_signups"
        ).fetchone()
        # timestamps stay text, so both petition formats are still visible
        formats = con.execute(
            "SELECT count(*) FILTER (WHERE signed_at LIKE '%Z') > 0, "
            "       count(*) FILTER (WHERE signed_at LIKE '%+0_:00') > 0 "
            "FROM raw.petition_signatures"
        ).fetchone()
        summe = con.execute(
            "SELECT count(*) FROM raw.finance_ledger WHERE monat = 'Summe'"
        ).fetchone()[0]
    assert resent == 2
    assert kanal == (True, True)
    assert formats == (True, True)
    assert summe == 3  # one total row per sheet; staging must drop it


@contextmanager
def payflow_mock(data: Path, as_of: datetime | None):
    server = serve(data, "127.0.0.1", 0, "local-dev-token", 0.2, as_of)  # 20 % HTTP 429
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()


def test_payflow_incremental_merge_picks_up_refunds(sources: Path, tmp_path: Path) -> None:
    data = sources / "api" / "donations.json"
    donations = json.loads(data.read_text(encoding="utf-8"))
    db, pipelines = tmp_path / "inc.duckdb", tmp_path / ".dlt"

    # First load as of mid-2025, with a flaky API: retries must still get every page
    with payflow_mock(data, datetime(2025, 6, 30, 23, 59, 59, tzinfo=UTC)) as url:
        first = load(sources, db, pipelines, api_url=url)["payflow_donations"]
    # Then the API as of today: only changed rows come back and are merged on id
    with payflow_mock(data, None) as url:
        second = load(sources, db, pipelines, api_url=url)["payflow_donations"]

    with duckdb.connect(str(db), read_only=True) as con:
        refunded = con.execute(
            "SELECT count(*) FROM raw.payflow_donations WHERE status = 'refunded'"
        ).fetchone()[0]
        distinct = con.execute("SELECT count(DISTINCT id) FROM raw.payflow_donations").fetchone()[0]

    assert 0 < first < second == len(donations) == distinct
    assert refunded == sum(d["status"] == "refunded" for d in donations)
