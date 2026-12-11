# Ingestion: source systems → `raw`

`uv run python -m ingestion` loads all seven source systems into the `raw` schema of
`data/seewind.duckdb` with [dlt](https://dlthub.com). It starts the PayFlow mock API by
itself unless `PAYFLOW_API_URL` points to one that is already running.

## Rules for the raw layer

1. **Land data as delivered.** No cleaning, no deduplication, no type casting. Amounts like
   `12,00`, IBANs with spaces, upper-cased emails and mixed timestamp formats all arrive in
   `raw` unchanged. Fixing them is the job of dbt staging, where every fix is visible and tested.
2. **Timestamps stay text.** dlt's automatic timestamp detection is switched off, so the
   petition format change (offset → `Z`) and the CRM's local times stay visible.
3. **Every row is traceable.** `_source_file` (and `_source_row` for line-based files) says
   where a row came from; `_loaded_at` says when it arrived (used for source freshness).
4. **Each file is loaded once.** File drops are append-only. The pipeline state remembers
   every file's name and SHA-256 checksum; a re-run skips known files. A file re-delivered
   with new content is loaded again, and raw keeps both versions.
5. **Column names are snake_case.** dlt normalises headers: `Agentur_Ref` → `agentur_ref`,
   `E-Mail` → `e_mail`, nested JSON `donor.email` → `donor__email`.

## Tables

| Raw table | Source | Load strategy | Notes |
|---|---|---|---|
| `crm_supporters`, `crm_mandates`, `crm_consents`, `crm_campaigns` | CRM SQLite | replace | Full export every time |
| `agency_signups` | Agency CSV, weekly | append, per file | `kanal` is empty before 2025-KW27 (schema drift) |
| `bank_statements` | camt.053 XML, monthly | append, per file | One row per statement: balances, declared entry count |
| `bank_entries` | camt.053 XML, monthly | append, per file | One row per `<Ntry>`; the 2025-03 KORREKTUR file is loaded too |
| `payflow_donations` | PayFlow REST API | merge on `id`, incremental on `updated_at` | Refunds replace the earlier version of the row |
| `petition_signatures` | JSON Lines gzip, monthly | append, per file | Nested objects flattened: `person__email`, `petition__id` |
| `web_events` | Parquet, Hive-partitioned | append, per file | `event_year`, `event_month` from the folder names |
| `finance_ledger` | Excel workbook | replace | Rows from row 5 of every sheet, `Summe` rows included, `_sheet` = year |

dlt also writes `_dlt_loads`, `_dlt_pipeline_state` and `_dlt_version`: the load history
and the state that makes the next run incremental.

## PayFlow API

- **Incremental:** the request uses `updated_since` = the highest `updated_at` already
  loaded, minus one second, so rows sharing that timestamp are not missed. dlt drops the
  ones it has already seen. The value is fixed once per run, not per page.
- **Merge:** a refund keeps the donation `id` and moves `updated_at` forward. Merging on
  `id` replaces the old row, so `raw.payflow_donations` holds the latest version of each donation.
- **Retries:** HTTP 429 and 5xx are retried with backoff, honouring `Retry-After`. The tests
  run the mock with 20 % of requests rate-limited.

## Commands

```bash
uv run python -m generator                  # create data/sources/
uv run python -m ingestion                  # load (incremental)
uv run python -m ingestion --full-refresh   # drop raw tables and state, load everything again
uv run pytest -q                            # generator and ingestion tests
```

Row counts at scale 1.0 (seed 42): 10,300 supporters, 5,021 mandates, 18,261 consents,
12 campaigns, 1,269 agency rows, 36 statements with 93,657 bank entries, 30,000 donations,
61,200 signatures, 336,624 web events, 143 ledger rows. A first load takes about 30 seconds,
and a repeat run with no new files about 4 seconds.

## AI enrichment (after the load)

`uv run python -m enrichment` reads the distinct purpose texts of bank transfers from
`raw.bank_entries`, masks supporter ids (`SW-123456` → `SW-ID`), classifies each text into
one of six categories and merges the result into `raw.remittance_categories`. With
`ANTHROPIC_API_KEY` set it asks an LLM; otherwise, or when the API fails, rules decide.
Answers outside the six categories are rejected (tested in `tests/test_enrichment.py`).
Texts already classified are skipped, so repeat runs make no API calls.
