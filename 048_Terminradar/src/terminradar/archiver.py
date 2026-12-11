"""Read source files *as they are* – no cleaning, no mapping, no guessing.

Design decision (see docs/decisions.md, ADR-001):
Python only ships raw cells. Every row of every sheet goes to SQL Server as a
JSON array of strings. Finding the header, mapping renamed columns, typing and
plausibility checks all happen in T-SQL, where the business rules live, are
versioned with the database and can be read by the next analyst without Python.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from openpyxl import load_workbook

SUPPORTED_SUFFIXES = {".xlsx", ".xlsm", ".csv"}
CSV_SHEET_NAME = "csv"


@dataclass(frozen=True)
class RawRow:
    sheet_name: str
    row_no: int  # 1-based, identical to the row number the user sees in Excel
    cells: str  # JSON array, e.g. '["P-2026-001","Planung","2026-03-01",null]'


@dataclass(frozen=True)
class SourceFile:
    path: Path
    file_hash: str
    size_bytes: int
    modified_at: datetime
    rows: list[RawRow]


def cell_to_text(value: object) -> str | None:
    """Serialise one cell value deterministically.

    Dates become ISO text (yyyy-mm-dd) so T-SQL can tell a *real* Excel date
    from a date someone typed as text (dd.mm.yyyy) – both are parsed later.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time(0) else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return format(value, ".10g")
    text = str(value)
    return text if text.strip() else None


def _row_json(values) -> str | None:
    cells = [cell_to_text(v) for v in values]
    while cells and cells[-1] is None:  # trim trailing empty cells
        cells.pop()
    if not cells:
        return None  # fully empty row
    return json.dumps(cells, ensure_ascii=False)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_excel_rows(path: Path) -> list[RawRow]:
    # data_only=True: we want the values the user sees, not the formulas.
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        rows: list[RawRow] = []
        for ws in wb.worksheets:
            for row_no, values in enumerate(ws.iter_rows(values_only=True), start=1):
                cells = _row_json(values)
                if cells is not None:
                    rows.append(RawRow(ws.title, row_no, cells))
        return rows
    finally:
        wb.close()


def read_csv_rows(path: Path, delimiter: str = ";", encoding: str = "utf-8-sig") -> list[RawRow]:
    with path.open(encoding=encoding, newline="") as fh:
        return [
            RawRow(CSV_SHEET_NAME, row_no, cells)
            for row_no, values in enumerate(csv.reader(fh, delimiter=delimiter), start=1)
            if (cells := _row_json(values)) is not None
        ]


def read_source_file(path: Path) -> SourceFile:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"Unsupported file type: {path.name}")
    rows = read_csv_rows(path) if suffix == ".csv" else read_excel_rows(path)
    stat = path.stat()
    return SourceFile(
        path=path,
        file_hash=sha256_of(path),
        size_bytes=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime).replace(microsecond=0),
        rows=rows,
    )


def discover_files(folders: tuple[Path, ...]) -> list[Path]:
    """All supported files, skipping Excel lock files (~$...) that appear while a file is open."""
    files: list[Path] = []
    for folder in folders:
        if folder.exists():
            files += sorted(
                p for p in folder.iterdir()
                if p.suffix.lower() in SUPPORTED_SUFFIXES and not p.name.startswith("~$")
            )
    return files
