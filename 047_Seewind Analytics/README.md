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
```

Details: [docs/sources.md](docs/sources.md) (the seven source systems) and
[docs/ingestion.md](docs/ingestion.md) (raw-layer rules, load strategies, row counts).

## Status

- [x] Step 1: repository, tooling, conventions
- [x] Step 2: synthetic source systems
- [x] Step 3: ingestion with dlt, row-count tests, CI
- [ ] Step 4: dbt sources and staging
