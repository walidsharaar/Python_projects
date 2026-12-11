"""Classify bank-transfer purpose texts and load the result into raw.remittance_categories.

uv run python -m enrichment                       # DuckDB; LLM if ANTHROPIC_API_KEY is set
uv run python -m enrichment --destination databricks

Run after `python -m ingestion` and before `dbt build`. Only texts that have not been
classified yet are sent, so repeat runs cost nothing.
"""

from __future__ import annotations

import argparse
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

import dlt

from ingestion.__main__ import make_pipeline

from .classifier import classify, llm_from_env

log = logging.getLogger("enrichment")
TABLE = "remittance_categories"


def _existing(pipeline: dlt.Pipeline, table: str) -> tuple[list[str], set[str]]:
    with pipeline.sql_client() as client:
        texts = [
            row[0]
            for row in client.execute_sql(
                f"SELECT DISTINCT remittance_info FROM {client.make_qualified_table_name(table)} "
                "WHERE family_code = 'RCDT' AND remittance_info IS NOT NULL"
            )
        ]
        try:
            done = {
                row[0]
                for row in client.execute_sql(
                    f"SELECT remittance_text FROM {client.make_qualified_table_name(TABLE)}"
                )
            }
        except Exception:  # first run: the table does not exist yet
            done = set()
    return texts, done


def run(duckdb_path: Path, pipelines_dir: Path, destination: str = "duckdb") -> int:
    pipeline = make_pipeline(duckdb_path, pipelines_dir, destination=destination)
    texts, done = _existing(pipeline, "bank_entries")
    llm, model = llm_from_env()
    rows = [r for r in classify(texts, llm=llm) if r["remittance_text"] not in done]
    if not rows:
        log.info("nothing new to classify")
        return 0
    now = datetime.now(UTC)
    for row in rows:
        row.update(model=model if row["method"] == "llm" else None, classified_at=now)

    resource = dlt.resource(
        rows,
        name=TABLE,
        write_disposition="merge",
        primary_key="remittance_text",
        columns={"model": {"data_type": "text"}},  # null when the rules classified
    )
    pipeline.run(resource, schema=dlt.Schema("enrichment"))
    by_method: dict[str, int] = {}
    for row in rows:
        by_method[row["method"]] = by_method.get(row["method"], 0) + 1
    log.info("classified %d new texts %s (model: %s)", len(rows), by_method, model or "rules")
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Classify transfer purposes")
    parser.add_argument(
        "--duckdb", type=Path, default=Path(os.environ.get("DUCKDB_PATH", "data/seewind.duckdb"))
    )
    parser.add_argument("--pipelines-dir", type=Path, default=Path("data/.dlt"))
    parser.add_argument("--destination", choices=["duckdb", "databricks"], default="duckdb")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"
    )
    run(args.duckdb, args.pipelines_dir, args.destination)


if __name__ == "__main__":
    main()
