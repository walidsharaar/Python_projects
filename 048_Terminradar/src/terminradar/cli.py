"""Command line entry point.

    python -m terminradar deploy-db     # create/upgrade database objects
    python -m terminradar import         # land new files + run T-SQL processing
    python -m terminradar status         # last processed files and findings
    python -m terminradar reprocess      # re-run rejected files after a fix
"""

from __future__ import annotations

import argparse
import logging
import sys

from . import db
from .archiver import discover_files, read_source_file
from .config import get_settings

log = logging.getLogger("terminradar")


def cmd_deploy(_: argparse.Namespace) -> int:
    db.deploy(get_settings())
    log.info("database is up to date")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    settings = get_settings()
    files = discover_files(settings.inbox_dirs)
    if not files:
        log.warning("no files found in %s", ", ".join(str(d) for d in settings.inbox_dirs))
        return 0

    with db.connect(settings) as conn:
        run_id = db.start_run(conn)
        new = skipped = 0
        try:
            for path in files:
                source = read_source_file(path)
                if db.is_known(conn, source.file_hash) and not args.force:
                    skipped += 1
                    log.info("skip  %s (unchanged, already landed)", path.name)
                    continue
                file_id = db.land_file(conn, run_id, source)
                new += 1
                log.info("land  %s -> file_id=%s, %s rows", path.name, file_id, len(source.rows))
            db.process_pending(conn, run_id)
        except Exception as exc:  # record the failure, then fail loudly for the scheduler
            db.finish_run(conn, run_id, "FAILED", new, skipped, repr(exc))
            log.exception("import run %s failed", run_id)
            return 1
        db.finish_run(conn, run_id, "SUCCEEDED", new, skipped)
        log.info("run %s finished: %s new, %s skipped", run_id, new, skipped)
        _print_status(conn)
    return 0


def cmd_reprocess(args: argparse.Namespace) -> int:
    with db.connect(get_settings()) as conn:
        db.reprocess(conn, args.file_id)
        _print_status(conn)
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    with db.connect(get_settings()) as conn:
        _print_status(conn)
    return 0


def _print_status(conn) -> None:
    rows = db.fetch_status(conn)
    print(f"\n{'id':>4}  {'file':<40} {'status':<10} {'ok':>4} {'rej':>4} {'R':>3} {'W':>3}  message")
    for r in rows:
        print(f"{r.file_id:>4}  {r.file_name:<40} {r.process_status:<10} {r.rows_accepted or 0:>4} "
              f"{r.rows_rejected or 0:>4} {r.findings_reject:>3} {r.findings_warn:>3}  {r.message or ''}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="terminradar", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("deploy-db", help="create or upgrade all database objects").set_defaults(func=cmd_deploy)
    p_import = sub.add_parser("import", help="land new source files and process them")
    p_import.add_argument("--force", action="store_true", help="re-land files even if unchanged")
    p_import.set_defaults(func=cmd_import)
    sub.add_parser("status", help="show the latest processed files").set_defaults(func=cmd_status)
    p_re = sub.add_parser("reprocess", help="re-run rejected files (or one file) from the landed raw cells")
    p_re.add_argument("--file-id", type=int, default=None, help="only this file_id (default: all REJECTED)")
    p_re.set_defaults(func=cmd_reprocess)

    args = parser.parse_args(argv)
    logging.basicConfig(level=get_settings().log_level,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
