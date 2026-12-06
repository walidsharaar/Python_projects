"""Tests for the synthetic source generator.

Run: uv run pytest -q
"""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
from openpyxl import load_workbook

from generator.__main__ import run
from generator.api_server import serve
from generator.common import Settings, iban_is_valid

NS = {"c": "urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"}
SCALE = 0.05


@pytest.fixture(scope="module")
def sources(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("run1") / "sources"
    run(Settings(scale=SCALE, out_dir=out))
    return out


def _hashes(root: Path) -> dict[str, str]:
    # xlsx files are zip archives with write timestamps, so they are compared by content elsewhere
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.suffix != ".xlsx" and p.suffix != ".sqlite"
    }


def test_same_seed_gives_identical_files(sources: Path, tmp_path: Path) -> None:
    again = tmp_path / "sources"
    run(Settings(scale=SCALE, out_dir=again))
    assert _hashes(sources) == _hashes(again)


def test_every_source_system_is_written(sources: Path) -> None:
    assert (sources / "crm" / "seewind_crm.sqlite").exists()
    assert list((sources / "agency").glob("*.csv"))
    assert list((sources / "bank").glob("*.xml"))
    assert (sources / "api" / "donations.json").exists()
    assert list((sources / "petitions").glob("*.jsonl.gz"))
    assert list((sources / "web_events").rglob("*.parquet"))
    assert (sources / "finance" / "Erloese_Spenden_Konten.xlsx").exists()
    assert "## finance" in (sources / "ANSWER_KEY.md").read_text(encoding="utf-8")


def test_crm_mandates_reference_existing_supporters(sources: Path) -> None:
    con = sqlite3.connect(sources / "crm" / "seewind_crm.sqlite")
    orphans = con.execute("""
        SELECT count(*) FROM mandates m
        LEFT JOIN supporters s USING (supporter_id)
        WHERE s.supporter_id IS NULL
    """).fetchone()[0]
    con.close()
    assert orphans == 0


def test_agency_schema_drift_and_ibans(sources: Path) -> None:
    files = sorted((sources / "agency").glob("*.csv"))
    headers = {}
    invalid = 0
    for f in files:
        with f.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, delimiter=";")
            headers[f.name] = reader.fieldnames
            invalid += sum(not iban_is_valid(r["IBAN"]) for r in reader)
    assert "Kanal" not in headers[files[0].name]
    assert "Kanal" in headers[files[-1].name]
    assert invalid > 0  # planted typos exist


def _bank_direct_debits_by_month(bank_dir: Path) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for f in bank_dir.glob("*.xml"):
        if "KORREKTUR" in f.name:  # duplicate delivery
            continue
        for ntry in ET.parse(f).getroot().iterfind(".//c:Ntry", NS):
            if ntry.findtext("c:BkTxCd/c:Domn/c:Fmly/c:Cd", namespaces=NS) != "RDDT":
                continue
            amount = Decimal(ntry.findtext("c:Amt", namespaces=NS))
            sign = 1 if ntry.findtext("c:CdtDbtInd", namespaces=NS) == "CRDT" else -1
            totals[ntry.findtext("c:BookgDt/c:Dt", namespaces=NS)[:7]] += sign * amount
    return totals


def test_finance_reconciles_with_bank_except_planted_month(sources: Path) -> None:
    bank = _bank_direct_debits_by_month(sources / "bank")
    wb = load_workbook(sources / "finance" / "Erloese_Spenden_Konten.xlsx", read_only=True)
    mismatches = []
    for ws in wb.worksheets:
        for month, account, _, amount in ws.iter_rows(min_row=5, values_only=True):
            if account != 4100:
                continue
            key = f"{month:%Y-%m}"
            if abs(Decimal(str(amount)) - bank[key]) > Decimal("0.01"):
                mismatches.append(key)
    assert mismatches == ["2025-09"]


def test_web_events_are_readable_with_duckdb(sources: Path) -> None:
    pattern = (sources / "web_events" / "**" / "*.parquet").as_posix()
    with duckdb.connect() as con:
        total, distinct = con.execute(
            "SELECT count(*), count(DISTINCT event_id) "
            "FROM read_parquet(?, hive_partitioning = true)",
            [pattern],
        ).fetchone()
    assert total > distinct > 0  # duplicates are planted


@pytest.fixture(scope="module")
def api(sources: Path):
    server = serve(sources / "api" / "donations.json", "127.0.0.1", 0, "test-token", 0.0, None)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _get(url: str, token: str | None = "test-token") -> dict:
    request = urllib.request.Request(url)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


def test_api_requires_token(api: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as err:
        _get(f"{api}/v1/donations", token=None)
    assert err.value.code == 401


def test_api_pagination_returns_every_record_once(api: str, sources: Path) -> None:
    expected = json.loads((sources / "api" / "donations.json").read_text(encoding="utf-8"))
    seen, page = [], 1
    while page:
        body = _get(f"{api}/v1/donations?page={page}&page_size=200")
        seen.extend(d["id"] for d in body["data"])
        page = body["next_page"]
    assert sorted(seen) == sorted(d["id"] for d in expected)


def test_api_updated_since_filters(api: str) -> None:
    body = _get(f"{api}/v1/donations?updated_since=2026-11-01T00:00:00Z&page_size=500")
    assert body["total"] > 0
    assert all(d["updated_at"] > "2026-11-01T00:00:00Z" for d in body["data"])
