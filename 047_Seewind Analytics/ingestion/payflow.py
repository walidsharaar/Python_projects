"""dlt source for the PayFlow donations REST API.

Incremental by updated_at and merged on id: a refund keeps the donation id and moves
updated_at forward, so the next run picks it up and replaces the old version of the row.
HTTP 429 answers are retried with the server's Retry-After by dlt's requests helper.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import dlt
from dlt.sources.helpers.requests import Client

DEFAULT_TOKEN = "local-dev-token"
PAGE_SIZE = 500
START = "2000-01-01T00:00:00Z"


def _since(last_value: str) -> str:
    """The API filters with updated_at > since. Step back one second so rows that share the
    last loaded timestamp are not skipped; dlt drops the ones it has already seen."""
    ts = datetime.fromisoformat(last_value.replace("Z", "+00:00")) - timedelta(seconds=1)
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dlt.source(name="payflow")
def payflow(base_url: str, token: str | None = None):
    token = token or os.environ.get("PAYFLOW_API_TOKEN", DEFAULT_TOKEN)

    @dlt.resource(name="payflow_donations", write_disposition="merge", primary_key="id")
    def donations(
        updated_at=dlt.sources.incremental("updated_at", initial_value=START),  # noqa: B008 (dlt idiom)
    ):
        loaded_at = datetime.now(UTC)
        # Fixed for the whole run: last_value moves while rows are yielded, the query must not
        since = _since(updated_at.last_value)
        # Retries 429 and 5xx with backoff, honouring the server's Retry-After header
        session = Client(request_max_attempts=8, request_backoff_factor=0.5).session
        session.headers["Authorization"] = f"Bearer {token}"
        page = 1
        while page:
            response = session.get(
                f"{base_url.rstrip('/')}/v1/donations",
                params={
                    "updated_since": since,
                    "page": page,
                    "page_size": PAGE_SIZE,
                },
                timeout=30,
            )
            response.raise_for_status()
            body = response.json()
            yield [{**row, "_loaded_at": loaded_at} for row in body["data"]]
            page = body["next_page"]

    return donations
