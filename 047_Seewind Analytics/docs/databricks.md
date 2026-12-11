# Running Seewind on Databricks

The same dlt loader and the same dbt models run on Databricks. The few SQL functions that
differ between DuckDB and Databricks (time zones, date parsing, the calendar table, ages)
live in `transform/macros/cross_db.sql` and are chosen per adapter with `adapter.dispatch`.
Every other line of SQL is shared.

| | DuckDB (local, CI) | Databricks |
|---|---|---|
| Raw load | `python -m ingestion` | `python -m ingestion --destination databricks` |
| dbt | `dbt build` | `dbt build --target databricks` |
| Storage | one `.duckdb` file | Delta tables in Unity Catalog: `<catalog>.raw`, `.staging`, `.intermediate`, `.marts` |
| Cost | free | Free Edition |

## 1. One-time setup (about 15 minutes)

1. Create a Databricks **Free Edition** account (search "Databricks Free Edition", sign up with
   your email). You get one workspace with a serverless SQL warehouse.
2. **Connection details:** in the workspace, open **SQL Warehouses** → your warehouse →
   **Connection details**. Copy **Server hostname** and **HTTP path**.
3. **Token:** click your profile picture (top right) → **Settings** → **Developer** →
   **Access tokens** → **Generate new token**. Copy it right away: it is shown only once.
4. **Catalog:** open **Catalog** in the sidebar. Free Edition usually has a catalog called
   `workspace`; if yours has another name, use that.
5. Put the values in `.env` in the project folder (git ignores this file):

```
DATABRICKS_HOST=dbc-xxxxxxxx-xxxx.cloud.databricks.com
DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/xxxxxxxxxxxxxxxx
DATABRICKS_TOKEN=dapi...
DATABRICKS_CATALOG=workspace
```

`DATABRICKS_HOST` has no `https://` in front. Never commit the token.

## 2. Install the Databricks packages

They are an optional dependency group, so CI and the DuckDB setup stay small:

```powershell
uv sync --group databricks
```

Use `--group databricks` on every `uv sync` and `uv run` below; a plain `uv sync` removes
the group again.

## 3. Load and transform (PowerShell, from the project folder)

```powershell
# read .env into this terminal session
Get-Content .env | ForEach-Object {
    if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.+)$') { Set-Item "env:$($matches[1])" $matches[2].Trim() }
}

uv run --group databricks python -m ingestion --destination databricks
uv run --group databricks python -m enrichment --destination databricks

cd transform
$env:DBT_PROFILES_DIR = "."
uv run --group databricks dbt debug --target databricks
uv run --group databricks dbt build --target databricks
```

Expected: the same raw row counts as DuckDB, and the same dbt result as locally
(119 pass, 2 deliberate warnings).

## 4. What differs, and why

| Macro | DuckDB | Databricks |
|---|---|---|
| `local_to_utc` (CRM times) | `cast(x as timestamp) at time zone 'Europe/Berlin'` | `to_utc_timestamp(cast(x as timestamp), 'Europe/Berlin')` |
| `iso_to_timestamp` (PayFlow, petitions) | `cast(x as timestamptz)` | `cast(x as timestamp)` |
| `utc_to_timestamp` (web events) | `x at time zone 'UTC'` | `to_utc_timestamp(cast(x as timestamp), 'UTC')` |
| `date_in_tz` (booking day, cohort month) | `cast(timezone(tz, x) as date)` | `to_date(from_utc_timestamp(x, tz))` |
| `parse_german_date` (agency) | `try_strptime(x, '%d.%m.%Y')` | `to_date(try_to_timestamp(x, 'dd.MM.yyyy'))` |
| `full_years_between` (age) | `date_sub('year', a, b)` | `floor(months_between(b, a) / 12)` |
| `date_spine` (dim_date) | `range(start, end, interval 1 day)` | `explode(sequence(start, end - 1, interval 1 day))` |
| `iso_weekday` | `isodow(x)` | `extract(dayofweek_iso from x)` |
| `regexp_replace_all` (masking ids) | `regexp_replace(x, p, r, 'g')` | `regexp_replace(x, p, r)` |

Incremental models use `merge` on Databricks and `delete+insert` on DuckDB (set in the
model config from `target.type`).

## Status

The DuckDB side is tested (all checks pass; identical results before and after the macros).
The Databricks side has been rendered and parsed as Databricks SQL, but has not yet run
against a live workspace. Expect one or two small fixes on the first run; record them
here, because "what broke when I moved to Databricks" is a good interview story.
