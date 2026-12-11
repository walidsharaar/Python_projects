# 048 · Terminradar

**Weekly project planning files → SQL Server (T-SQL) → Power BI.**
Detect schedule slips early, compare planning versions precisely and show how a delay
changes the order in which projects can go live.

Scenario: a business unit plans energy-transition projects (substations, wind farms,
battery storage, grid connections) in a hand-maintained Excel file and sends a new
version every Monday. A colleague built the management report from it by hand:
**3 h/week, ~138 h/year**, and the KW49 report still showed two red projects as amber/green
([current-state analysis](docs/01_current_state_analysis.md)).

## What it does

| Requirement | Solution |
|---|---|
| Take over project lists from central planning files automatically | Archiver lands every file (all sheets, all cells) in SQL Server; T-SQL finds the sheet and header row itself |
| Survive changed source files | Column mapping via alias table (not position), tolerant date/number parsing, clear rejection reasons, `reprocess` without resending files |
| Merge sources, check completeness and plausibility | Planning rows checked against the project master; 17 file and row checks (reject vs. warn), 10 % release gate per week |
| Compare planning versions in T-SQL | Every week is a plan version; `planning.fn_compare_versions(@a, @b)`: added / removed / rescheduled |
| Spot schedule slips early | Slip vs. baseline and previous week; **early warning** when progress lags behind elapsed time |
| Show impact on project order | Commissioning rank baseline vs. now; **recursive CTE** cascades predecessor delays through dependency chains |
| Dashboards for monitoring and management | Power BI star schema, DAX measures, "compare with any week" via disconnected table + `TREATAS` |
| Automated refresh, documentation for handover | Task Scheduler + Power BI Service refresh via gateway; runbook, ADRs, data model docs |

## Architecture

```
Excel / CSV ──► archiver (Python, raw cells as JSON) ──► landing
                                                            │  T-SQL: sheet, header, alias mapping,
                                                            ▼  typing, checks, release gate
                                    ref (aliases, settings, ⏱ temporal project master)
                                    planning (plan_version, milestone_plan)
                                    ops (runs, check catalogue, findings)
                                                            │
                                                            ▼
                                    report.* views ──► Power BI model + DAX ──► Service
```
Details: [docs/02_architecture.md](docs/02_architecture.md)

## Quick start (Windows)

```powershell
.\run.ps1 setup      # .venv, packages, .env from template
.\run.ps1 sql-up     # SQL Server 2022 in Docker (or use a local instance, see .env.example)
.\run.ps1 all        # generate sample data, deploy database, import
.\run.ps1 test       # lint + unit tests
.\run.ps1 it         # integration tests against SQL Server
.\run.ps1 demo       # live demo: renamed column -> rejected -> alias -> reprocess
```
Requires Python 3.11+, [ODBC Driver 18 for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server),
Docker Desktop **or** SQL Server 2019+ (Express/Developer). Power BI Desktop for the report.

## Sample data

`scripts/generate_sample_data.py` (deterministic) creates 19 projects, five weekly files KW45–KW49 2026
with realistic drift (title rows, renamed columns, text dates, "45%", fractions, renamed sheet,
duplicate, unknown project, missing project), the project master CSV and the legacy manual report.
By KW49: 6 projects slipped (max. 84 days), 5 dependency conflicts.

## Repository

```
sql/                 01–30 idempotent deployment scripts, demo/ queries
src/terminradar/     archiver, db access, CLI (python -m terminradar …)
scripts/             sample data generator, live-demo file
powerbi/m/           Power Query: parameters, report queries, fnReadPlanningFile
powerbi/dax/         measures.dax
tests/               unit tests + integration tests (real SQL Server)
docs/                analysis, architecture, Power BI guide, runbook, ADRs, demo script (DE)
```

## Documentation

1. [Current-state analysis](docs/01_current_state_analysis.md)
2. [Architecture & data model](docs/02_architecture.md)
3. [Power BI build guide](docs/03_powerbi_build_guide.md)
4. [Runbook](docs/04_runbook.md)
5. [Architecture decisions](docs/05_decisions.md)
6. [Demo script (Deutsch)](docs/06_demo_script.md)
