"""End-to-end test against a real SQL Server.

Runs only when TERMINRADAR_IT=1 (it deploys into the database from .env and
imports the sample files). Every assertion is one business story we promise.

    $env:TERMINRADAR_IT = "1"; pytest -m integration -v
"""

from __future__ import annotations

import os

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("TERMINRADAR_IT") != "1", reason="set TERMINRADAR_IT=1 to run"),
]


@pytest.fixture(scope="module")
def conn():
    from terminradar import db
    from terminradar.cli import main
    from terminradar.config import get_settings

    settings = get_settings()
    db.deploy(settings)
    assert main(["import"]) == 0
    with db.connect(settings) as connection:
        yield connection


def scalar(conn, sql: str, *params):
    return conn.execute(sql, *params).fetchval()


def test_five_weekly_versions_released(conn):
    assert scalar(conn, "SELECT COUNT(*) FROM report.dim_version") == 5
    assert scalar(conn, "SELECT version_label FROM report.dim_version WHERE is_baseline = 1") == "2026-KW45"


def test_header_found_below_title_rows_kw46(conn):
    assert scalar(conn, """SELECT rows_accepted FROM report.import_log
                           WHERE file_name LIKE '%KW46%' AND process_status = 'PROCESSED'""") == 85


def test_renamed_columns_kw47_mapped_and_duplicate_flagged(conn):
    assert scalar(conn, "SELECT COUNT(*) FROM report.fact_check_finding WHERE file_name LIKE '%KW47%' AND check_code = 'C07'") == 1


@pytest.mark.parametrize("code", ["C01", "C02", "C05", "C08", "C11"])
def test_kw48_findings(conn, code):
    assert scalar(conn, "SELECT COUNT(*) FROM report.fact_check_finding WHERE file_name LIKE '%KW48%' AND check_code = ?", code) >= 1


def test_kw49_fraction_rescaled_and_missing_project_detected(conn):
    assert scalar(conn, "SELECT COUNT(*) FROM report.fact_check_finding WHERE file_name LIKE '%KW49%' AND check_code = 'C10'") == 1
    assert scalar(conn, """SELECT project_id FROM report.fact_check_finding
                           WHERE file_name LIKE '%KW49%' AND check_code = 'C09'""") == "P-2026-016"
    assert scalar(conn, "SELECT MAX(progress_pct) FROM planning.milestone_plan") == 100


def test_version_diff_shows_added_project(conn):
    assert scalar(conn, """SELECT COUNT(DISTINCT project_id) FROM report.fact_version_diff
                           WHERE change_type = 'ADDED' AND project_id = 'P-2026-019'""") == 1


def test_predecessor_slip_creates_sequence_conflict(conn):
    assert scalar(conn, """SELECT COUNT(*) FROM report.fact_sequence_impact AS s
                           JOIN report.dim_version AS v ON v.version_id = s.version_id
                           WHERE v.is_latest = 1 AND s.predecessor_project_id = 'P-2026-002'
                             AND s.has_conflict = 1""") >= 1


def test_reimport_is_idempotent(conn):
    from terminradar.cli import main

    before = scalar(conn, "SELECT COUNT(*) FROM planning.milestone_plan")
    assert main(["import"]) == 0
    assert scalar(conn, "SELECT COUNT(*) FROM planning.milestone_plan") == before
