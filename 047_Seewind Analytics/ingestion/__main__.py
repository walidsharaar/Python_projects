"""Load every Seewind source system into the raw schema of the DuckDB warehouse.

uv run python -m ingestion                  # files + PayFlow API (starts the local mock)
uv run python -m ingestion --full-refresh   # drop raw tables and state, load everything again
uv run python -m ingestion --api-url http://127.0.0.1:8000   # use an API that is already running
"""

from __future__ import annotations

import argparse
import logging
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import dlt

from .payflow import payflow
from .sources import seewind_files

DATASET = "raw"
log = logging.getLogger("ingestion")


@contextmanager
def local_payflow(sources_dir: Path, token: str):
    """Run the PayFlow mock from the generator in a background thread for this load."""
    from generator.api_server import serve

    logging.getLogger("payflow-api").setLevel(logging.WARNING)  # one line per request is noise
    server = serve(sources_dir / "api" / "donations.json", "127.0.0.1", 0, token, 0.05, None)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()


def make_pipeline(duckdb_path: Path, pipelines_dir: Path, refresh: bool = False) -> dlt.Pipeline:
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    return dlt.pipeline(
        pipeline_name="seewind_raw",
        pipelines_dir=str(pipelines_dir),
        destination=dlt.destinations.duckdb(str(duckdb_path)),
        dataset_name=DATASET,
        refresh="drop_sources" if refresh else None,
    )


def _keep_text(source: dlt.sources.DltSource) -> dlt.sources.DltSource:
    # Raw keeps timestamps as delivered text (offsets, 'Z' or none); staging parses them.
    source.schema.remove_type_detection("iso_timestamp")
    return source


def load(
    sources_dir: Path,
    duckdb_path: Path,
    pipelines_dir: Path,
    api_url: str | None = None,
    full_refresh: bool = False,
) -> dict[str, int]:
    """Run both sources and return the row count of every raw table."""
    pipeline = make_pipeline(duckdb_path, pipelines_dir, refresh=full_refresh)
    token = os.environ.get("PAYFLOW_API_TOKEN", "local-dev-token")

    info = pipeline.run(_keep_text(seewind_files(sources_dir)), loader_file_format="parquet")
    log.info("files: %s", info)

    if api_url:
        info = pipeline.run(_keep_text(payflow(api_url, token)))
    else:
        with local_payflow(sources_dir, token) as url:
            info = pipeline.run(_keep_text(payflow(url, token)))
    log.info("payflow: %s", info)

    return row_counts(pipeline)


def row_counts(pipeline: dlt.Pipeline) -> dict[str, int]:
    with pipeline.sql_client() as client:
        tables = client.execute_sql(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_name NOT LIKE '\\_dlt%%' ESCAPE '\\' "
            "ORDER BY table_name",
            DATASET,
        )
        return {
            name: client.execute_sql(f'SELECT count(*) FROM {DATASET}."{name}"')[0][0]
            for (name,) in tables
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Load Seewind sources into DuckDB raw")
    parser.add_argument("--sources", type=Path, default=Path("data/sources"))
    parser.add_argument(
        "--duckdb", type=Path, default=Path(os.environ.get("DUCKDB_PATH", "data/seewind.duckdb"))
    )
    parser.add_argument("--pipelines-dir", type=Path, default=Path("data/.dlt"))
    parser.add_argument("--api-url", default=os.environ.get("PAYFLOW_API_URL"))
    parser.add_argument("--full-refresh", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"
    )
    if not (args.sources / "crm" / "seewind_crm.sqlite").exists():
        parser.error(f"no sources in {args.sources}; run: uv run python -m generator")

    started = time.perf_counter()
    counts = load(args.sources, args.duckdb, args.pipelines_dir, args.api_url, args.full_refresh)
    log.info("%-26s %10s", "raw table", "rows")
    for table, n in counts.items():
        log.info("%-26s %10s", table, f"{n:,}")
    log.info("done in %.1f s -> %s", time.perf_counter() - started, args.duckdb.resolve())


if __name__ == "__main__":
    main()
