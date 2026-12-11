"""Unit tests for the archiver: it must ship every cell faithfully and nothing else."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

from terminradar.archiver import (
    CSV_SHEET_NAME,
    cell_to_text,
    discover_files,
    read_csv_rows,
    read_excel_rows,
    read_source_file,
)
from terminradar.sqlscript import deployment_scripts, split_batches

ROOT = Path(__file__).resolve().parents[1]
PLANNING = ROOT / "data" / "raw" / "planning"
MASTER = ROOT / "data" / "raw" / "master" / "projekte_stamm.csv"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("   ", None),
        (datetime(2027, 3, 15), "2027-03-15"),            # real Excel date
        (date(2027, 3, 15), "2027-03-15"),
        (datetime(2027, 3, 15, 8, 30), "2027-03-15 08:30:00"),
        ("15.03.2027", "15.03.2027"),                     # date typed as text stays text
        (45, "45"),
        (0.45, "0.45"),
        (48500000.0, "48500000"),
        ("45%", "45%"),
    ],
)
def test_cell_to_text(value, expected):
    assert cell_to_text(value) == expected


def _sheet_rows(path: Path, sheet_prefix: str = "Projektliste"):
    return [r for r in read_excel_rows(path) if r.sheet_name.startswith(sheet_prefix)]


def test_all_sheets_are_shipped_including_legend():
    sheets = {r.sheet_name for r in read_excel_rows(PLANNING / "Projektplanung_2026_KW45.xlsx")}
    assert sheets == {"Projektliste", "Legende"}  # choosing the sheet is SQL's job


def test_title_rows_are_kept_and_row_numbers_match_excel():
    rows = _sheet_rows(PLANNING / "Projektplanung_2026_KW46.xlsx")
    assert rows[0].row_no == 1 and "Stand KW46" in json.loads(rows[0].cells)[0]
    header = next(r for r in rows if "Projekt-Nr" in json.loads(r.cells))
    assert header.row_no == 4  # title, export note, blank row (skipped), header
    assert 3 not in {r.row_no for r in rows}  # fully empty row is not shipped


def test_renamed_columns_are_shipped_unchanged():
    header = json.loads(_sheet_rows(PLANNING / "Projektplanung_2026_KW47.xlsx")[0].cells)
    assert "Plan-Ende" in header and "Fortschritt" in header


def test_text_dates_and_real_dates_are_distinguishable():
    rows = _sheet_rows(PLANNING / "Projektplanung_2026_KW48.xlsx")
    values = [c for r in rows[1:] for c in json.loads(r.cells) if c]
    assert any(len(v) == 10 and v[2] == "." for v in values)  # dd.mm.yyyy text
    assert any(len(v) == 10 and v[4] == "-" for v in values)  # ISO from real date


def test_renamed_sheet_and_fraction_progress_in_kw49():
    rows = _sheet_rows(PLANNING / "Projektplanung_2026_KW49.xlsx")
    assert {r.sheet_name for r in rows} == {"Projektliste KW49"}
    header = json.loads(rows[0].cells)
    progress = [json.loads(r.cells)[header.index("Fortschritt %")] for r in rows[1:]]
    assert max(float(p) for p in progress) <= 1.0


def test_master_csv_is_read_with_german_format_untouched():
    rows = read_csv_rows(MASTER)
    assert rows[0].sheet_name == CSV_SHEET_NAME
    header, first = json.loads(rows[0].cells), json.loads(rows[1].cells)
    assert header[0] == "Projekt-Nr"  # BOM removed by utf-8-sig
    assert first[header.index("Budget EUR")] == "48.500.000,00"


def test_source_file_hash_is_stable():
    a = read_source_file(PLANNING / "Projektplanung_2026_KW45.xlsx")
    b = read_source_file(PLANNING / "Projektplanung_2026_KW45.xlsx")
    assert a.file_hash == b.file_hash and len(a.file_hash) == 64


def test_discover_skips_excel_lock_files(tmp_path: Path):
    wb = Workbook()
    wb.save(tmp_path / "Projektplanung_2026_KW50.xlsx")
    (tmp_path / "~$Projektplanung_2026_KW50.xlsx").write_bytes(b"lock")
    (tmp_path / "notes.txt").write_text("x")
    assert [p.name for p in discover_files((tmp_path,))] == ["Projektplanung_2026_KW50.xlsx"]


def test_unsupported_file_type_is_refused(tmp_path: Path):
    path = tmp_path / "plan.pdf"
    path.write_bytes(b"%PDF")
    with pytest.raises(ValueError):
        read_source_file(path)


def test_sql_scripts_split_on_go():
    assert split_batches("SELECT 1;\nGO\n  go  \nSELECT 2;\nGO") == ["SELECT 1;", "SELECT 2;"]


def test_deployment_order_is_numbered():
    names = [p.name for p in deployment_scripts()]
    assert names == sorted(names) and names[0].startswith("01_")
