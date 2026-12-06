# Architecture

## Data flow

```
Source systems          Ingestion       Warehouse (DuckDB → BigQuery)              BI
─────────────────       ─────────       ───────────────────────────────────        ──────────
CRM (supporters)   ┐                    raw          → as delivered, no changes
Bank (SEPA debits) │                    staging      → renamed, typed, 1:1 per source
Agency (door-to-   ├──→  dlt (Python) → intermediate → dedup, joins, business logic  → Looker
  door sign-ups)   │                    marts        → Kimball star schema              Studio
Donation API       │
Petitions          │
Finance ledger     ┘
```

## Layers

| Layer | Owner | Rule |
|---|---|---|
| raw | dlt | Never modified. Append or merge only. |
| staging | dbt | One model per source table. Rename, cast, no joins. |
| intermediate | dbt | Business logic, deduplication, joins. Not exposed to BI. |
| marts | dbt | Facts and dimensions. The only layer BI reads. |

## Folders

| Folder | Purpose |
|---|---|
| `generator/` | Generator for the synthetic source systems |
| `ingestion/` | dlt pipelines: sources → `raw` |
| `transform/` | dbt project |
| `tests/` | Python tests |
| `docs/` | Architecture and decision records |