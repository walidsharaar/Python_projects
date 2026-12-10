# Seewind e.V. Analytics Platform

End-to-end analytics engineering project for **Seewind e.V.**, a fictional environmental NGO
funded by individual donors. Raw data from CRM, bank, fundraising agency, donation API,
petitions and finance is loaded, modelled and tested so the organisation can answer
questions like *How many active supporters do we have?* and *Does donation revenue
reconcile with the finance ledger?*

> All data is synthetic. Seewind e.V. does not exist.

## Stack

| Layer | Tool |
|---|---|
| Ingestion | Python + dlt |
| Warehouse | DuckDB (local), BigQuery (cloud target) |
| Transformation | dbt Core (staging → intermediate → marts, Kimball star schema) |
| Quality | dbt tests, source freshness, elementary |
| CI/CD | GitHub Actions |
| BI | Looker Studio |

## Repository layout

```
generator/   synthetic source systems (CRM, agency, bank, PayFlow API, petitions, web, finance)
ingestion/   dlt pipelines: source systems → raw schema in DuckDB
transform/   dbt project
docs/        architecture notes and decisions (ADRs)
tests/       Python tests
```

## Quick start

```bash
uv sync
uv run pre-commit install
uv run python -m generator      # synthetic source files → data/sources/
uv run python -m ingestion      # load everything into data/seewind.duckdb (schema raw)
uv run pytest -q                # 13 tests: generator and ingestion
cd transform
$env:DBT_PROFILES_DIR = "."     # PowerShell; bash: export DBT_PROFILES_DIR=.
uv run dbt build                # staging -> intermediate -> marts, 89 checks
uv run dbt docs generate; uv run dbt docs serve   # lineage graph in the browser
```

## dbt models

| Layer | Models | Rule |
|---|---|---|
| staging | one `stg_<source>__<entity>` per raw table | rename, type, clean; flag defects, never hide them |
| intermediate | `int_supporter_email_lookup` | reusable joins and matching logic |
| marts | `fact_donation`, `dim_donor`, `dim_campaign`, `dim_date` | Kimball star schema; no personal data |

`fact_donation` holds one row per money movement (direct debit, return, transfer, online gift,
refund) and reconciles monthly with the finance ledger. Two tests warn on purpose:
3 mandates cancelled before they were signed, and 2025-09 account 4100, where the ledger
is 3.1 % higher than the bank (a manual correction booked twice). Both are findings to
report, not reasons to stop the pipeline.

Details: [docs/sources.md](docs/sources.md) (the seven source systems) and
[docs/ingestion.md](docs/ingestion.md) (raw-layer rules, load strategies, row counts).

## Status

- [x] Step 1: repository, tooling, conventions
- [x] Step 2: synthetic source systems
- [x] Step 3: ingestion with dlt, row-count tests, CI
- [x] Step 4: dbt sources and staging (10 models, every planted defect handled or flagged)
- [x] Step 5: marts (fact_donation, dim_donor, dim_campaign, dim_date) and finance reconciliation
- [ ] Step 6: dbt on Databricks (code ready and dialect-checked; first live run pending, see [docs/databricks.md](docs/databricks.md))
