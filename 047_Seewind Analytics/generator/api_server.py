"""Local mock of the PayFlow donations REST API.

    uv run python -m generator.api_server            # http://127.0.0.1:8000
    uv run python -m generator.api_server --as-of 2026-06-30   # pretend it is mid-2026

Endpoints
    GET /health
    GET /v1/donations?updated_since=<ISO-8601>&page=<n>&page_size=<1..500>
        Header: Authorization: Bearer <token>   (env PAYFLOW_API_TOKEN, default below)

Behaves like a real provider: bearer auth (401), page-based pagination, and occasional
HTTP 429 "Too Many Requests" with a Retry-After header, so the client has to retry.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DEFAULT_TOKEN = "local-dev-token"
MAX_PAGE_SIZE = 500

log = logging.getLogger("payflow-api")


def _parse_ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def make_handler(
    donations: list[dict], token: str, flaky_rate: float, as_of: datetime | None
) -> type[BaseHTTPRequestHandler]:
    rng = random.Random()
    visible = [d for d in donations if as_of is None or _parse_ts(d["updated_at"]) <= as_of]

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: dict, headers: dict | None = None) -> None:
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            url = urlparse(self.path)
            if url.path == "/health":
                return self._send(200, {"status": "ok", "records": len(visible)})
            if url.path != "/v1/donations":
                return self._send(404, {"error": "not_found"})
            if self.headers.get("Authorization") != f"Bearer {token}":
                return self._send(401, {"error": "unauthorized"})
            if rng.random() < flaky_rate:
                return self._send(429, {"error": "rate_limited"}, {"Retry-After": "1"})

            query = parse_qs(url.query)
            try:
                page = int(query.get("page", ["1"])[0])
                page_size = int(query.get("page_size", ["100"])[0])
                since = _parse_ts(query["updated_since"][0]) if "updated_since" in query else None
            except (ValueError, KeyError):
                return self._send(400, {"error": "bad_request"})
            if page < 1 or not 1 <= page_size <= MAX_PAGE_SIZE:
                return self._send(
                    400,
                    {"error": "bad_request", "detail": f"page >= 1, page_size 1..{MAX_PAGE_SIZE}"},
                )

            rows = (
                visible
                if since is None
                else [d for d in visible if _parse_ts(d["updated_at"]) > since]
            )
            start = (page - 1) * page_size
            chunk = rows[start : start + page_size]
            has_more = start + page_size < len(rows)
            return self._send(
                200,
                {
                    "data": chunk,
                    "page": page,
                    "page_size": page_size,
                    "total": len(rows),
                    "next_page": page + 1 if has_more else None,
                },
            )

        def log_message(self, fmt: str, *args) -> None:
            log.info("%s %s", self.address_string(), fmt % args)

    return Handler


def serve(
    data_file: Path, host: str, port: int, token: str, flaky_rate: float, as_of: datetime | None
) -> ThreadingHTTPServer:
    donations = json.loads(data_file.read_text(encoding="utf-8"))
    handler = make_handler(donations, token, flaky_rate, as_of)
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock PayFlow donations API")
    parser.add_argument("--data", type=Path, default=Path("data/sources/api/donations.json"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--flaky-rate",
        type=float,
        default=0.05,
        help="share of requests answered with HTTP 429 (default 0.05)",
    )
    parser.add_argument("--as-of", help="hide records updated after this date (YYYY-MM-DD)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    as_of = _parse_ts(f"{args.as_of}T23:59:59Z") if args.as_of else None
    token = os.environ.get("PAYFLOW_API_TOKEN", DEFAULT_TOKEN)
    server = serve(args.data, args.host, args.port, token, args.flaky_rate, as_of)
    log.info(
        "PayFlow mock API on http://%s:%s (as_of=%s)", args.host, args.port, args.as_of or "latest"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("stopped")


if __name__ == "__main__":
    main()
