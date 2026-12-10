"""dlt sources for the Seewind file-based systems: CRM, agency, bank, petitions, web, finance.

Raw-layer rules (see docs/ingestion.md):
- Land data as delivered: no cleaning, no deduplication, values stay text where the file is text.
- Every row carries _source_file and _loaded_at, so staging can trace and dedupe it.
- File drops (agency, bank, petitions, web) are append-only and load each file once,
  remembered by name and checksum in the pipeline state. Full exports (CRM, finance) replace.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import dlt
import pyarrow as pa
import pyarrow.parquet as pq
from openpyxl import load_workbook

from . import camt053

CRM_TABLES = {
    "supporters": "supporter_id",
    "mandates": "mandate_id",
    "consents": "consent_id",
    "campaigns": "campaign_code",
}
FINANCE_HEADER_ROW = 4


def _column_name(header: str) -> str:
    """'Betrag (EUR)' -> 'betrag_eur'. Without this, dlt turns the ')' into 'betrag_eurx'."""
    return "_".join(re.findall(r"[a-z0-9]+", header.lower()))


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _unseen(paths: list[Path], root: Path) -> Iterator[tuple[Path, str]]:
    """Yield files this resource has not loaded yet; record them in the resource state.

    A file whose name was seen with a different checksum is loaded again: the supplier
    re-delivered it with new content, and raw keeps both versions.
    """
    seen: dict[str, str] = dlt.current.resource_state().setdefault("loaded_files", {})
    for path in paths:
        name = path.relative_to(root).as_posix()
        digest = _checksum(path)
        if seen.get(name) == digest:
            continue
        yield path, name
        seen[name] = digest


def _loaded_at() -> datetime:
    return datetime.now(UTC)


def _as_text(value) -> str | None:
    """Excel cells come back typed; raw stores what a person would read in the cell."""
    if value is None:
        return None
    if isinstance(value, datetime):
        midnight = value.time() == datetime.min.time()
        return value.date().isoformat() if midnight else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


@dlt.source(name="seewind_files")
def seewind_files(sources_dir: Path):
    """All file-based source systems under data/sources/."""
    root = Path(sources_dir)
    loaded_at = _loaded_at()

    def crm_table(table: str, key: str):
        @dlt.resource(name=f"crm_{table}", write_disposition="replace", primary_key=key)
        def _crm():
            path = root / "crm" / "seewind_crm.sqlite"
            con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            try:
                for row in con.execute(f"SELECT * FROM {table}"):  # noqa: S608 (fixed names)
                    yield {
                        **dict(row),
                        "_source_file": "crm/seewind_crm.sqlite",
                        "_loaded_at": loaded_at,
                    }
            finally:
                con.close()

        return _crm

    @dlt.resource(name="agency_signups", write_disposition="append")
    def agency_signups():
        paths = sorted((root / "agency").glob("*.csv"))
        for path, name in _unseen(paths, root):
            # utf-8-sig strips the BOM; every value stays text, including '12,00' and 'DE91 ...'
            with path.open(encoding="utf-8-sig", newline="") as fh:
                rows = [
                    {**row, "_source_file": name, "_source_row": i, "_loaded_at": loaded_at}
                    for i, row in enumerate(csv.DictReader(fh, delimiter=";"), start=2)
                ]
            yield rows

    @dlt.resource(name="bank_files", write_disposition="append")
    def bank():
        paths = sorted((root / "bank").glob("*.xml"))
        for path, name in _unseen(paths, root):
            statements, entries = camt053.parse(path)
            extra = {"_source_file": name, "_loaded_at": loaded_at}
            yield dlt.mark.with_table_name([{**s, **extra} for s in statements], "bank_statements")
            yield dlt.mark.with_table_name([{**e, **extra} for e in entries], "bank_entries")

    @dlt.resource(name="petition_signatures", write_disposition="append")
    def petition_signatures():
        paths = sorted((root / "petitions").glob("*.jsonl.gz"))
        for path, name in _unseen(paths, root):
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                rows = [
                    {
                        **json.loads(line),
                        "_source_file": name,
                        "_source_row": i,
                        "_loaded_at": loaded_at,
                    }
                    for i, line in enumerate(fh, start=1)
                    if line.strip()
                ]
            yield rows

    @dlt.resource(name="web_events", write_disposition="append")
    def web_events():
        base = root / "web_events"
        paths = sorted(base.rglob("*.parquet"))
        for path, name in _unseen(paths, root):
            table = pq.read_table(path)
            # Hive partition values live in the folder names, not in the file
            parts = dict(p.split("=", 1) for p in path.relative_to(base).parts[:-1])
            n = table.num_rows
            for col, value in parts.items():
                table = table.append_column(col, pa.array([int(value)] * n, pa.int64()))
            table = table.append_column("_source_file", pa.array([name] * n, pa.string()))
            table = table.append_column(
                "_loaded_at", pa.array([loaded_at] * n, pa.timestamp("us", tz="UTC"))
            )
            yield table

    @dlt.resource(name="finance_ledger", write_disposition="replace")
    def finance_ledger():
        path = root / "finance" / "Erloese_Spenden_Konten.xlsx"
        name = path.relative_to(root).as_posix()
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            for ws in wb.worksheets:
                rows = ws.iter_rows(min_row=FINANCE_HEADER_ROW, values_only=True)
                header = [_column_name(str(h)) for h in next(rows)]
                for i, values in enumerate(rows, start=FINANCE_HEADER_ROW + 1):
                    if all(v is None for v in values):
                        continue
                    # header names stay as delivered ('Betrag' vs 'Betrag (EUR)'), Summe row too
                    record = {h: _as_text(v) for h, v in zip(header, values, strict=False)}
                    yield {
                        **record,
                        "_sheet": ws.title,
                        "_source_row": i,
                        "_source_file": name,
                        "_loaded_at": loaded_at,
                    }
        finally:
            wb.close()

    resources = [crm_table(t, k) for t, k in CRM_TABLES.items()]
    return [*resources, agency_signups, bank, petition_signatures, web_events, finance_ledger]
