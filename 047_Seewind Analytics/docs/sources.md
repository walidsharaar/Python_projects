# Source systems

Seewind e.V. receives data from seven systems. Each one is owned by a different team or
supplier, delivers in its own format and has its own quirks. All data is synthetic and
produced by `generator/` (`uv run python -m generator`), into `data/sources/` (git-ignored).

| # | System | Owner | Format | Delivery | Grain |
|---|---|---|---|---|---|
| 1 | Fundraising CRM | CRM team | SQLite database | Full export | supporter, mandate, consent, campaign |
| 2 | StrassenWerk GmbH | External agency | CSV (`;`, UTF-8 BOM) | One file per ISO week | sign-up |
| 3 | House bank | Finance / bank | ISO 20022 camt.053 XML | One statement per month | booked account entry |
| 4 | PayFlow | Payment provider | REST API (JSON) | Pull, incremental by `updated_since` | online donation |
| 5 | Petition platform | Campaigns team | JSON Lines, gzip | One file per month | signature |
| 6 | Website tracking | Digital team | Parquet, Hive-partitioned | Partition per month | event |
| 7 | Finance ledger | Finance | Excel (.xlsx) | One workbook, sheet per year | month × GL account |

## 1. Fundraising CRM: `crm/seewind_crm.sqlite`

The system of record for supporters.

- `supporters`: one row per supporter record (`supporter_id`, e.g. `SW-000123`). Contact data,
  `source_channel` (agency, online, petition, event, mail), `status`, `created_at`, `updated_at`.
- `mandates`: SEPA direct debit mandates (`mandate_id`, e.g. `SWM0000123`). Amount, frequency,
  signed and cancelled dates, campaign, and `agency_ref` for agency sign-ups.
- `consents`: GDPR consent history per channel (email, post, phone). Latest row wins.
- `campaigns`: campaign master data with budgets.

## 2. Agency: `agency/strassenwerk_neuspender_<year>-KW<week>.csv`

Door-to-door and info-stand fundraising agency. Every week it sends the donors it signed up.
The CRM team imports these files by hand. `Agentur_Ref` identifies a sign-up.

## 3. Bank: `bank/camt053_<IBAN>_<yyyy-mm>.xml`

Monthly account statements in the standard ISO 20022 format used by German banks.
Each `<Ntry>` is a booked entry: direct debit collections (family `RDDT`), bank transfers
(`RCDT`) and charges (`MDOP`). Debits reference the mandate (`MndtId`) and a per-collection
`EndToEndId`. Namespace: `urn:iso:std:iso:20022:tech:xsd:camt.053.001.08`.

## 4. PayFlow API: `GET /v1/donations`

One-off online donations (card, PayPal, SEPA, Apple Pay). Start the local mock with
`uv run python -m generator.api_server` and authenticate with
`Authorization: Bearer <PAYFLOW_API_TOKEN>` (local default: `local-dev-token`).

| Parameter | Meaning |
|---|---|
| `updated_since` | ISO-8601 timestamp; only records changed after it |
| `page`, `page_size` | Page-based pagination, `page_size` 1..500 |

The response contains `data`, `total` and `next_page` (`null` on the last page). Expect
HTTP 429 with `Retry-After` under load: clients must retry. `--as-of YYYY-MM-DD` makes the
mock behave as if it were an earlier date, for testing incremental loads.

## 5. Petitions: `petitions/signatures_<yyyy-mm>.jsonl.gz`

One JSON object per line with nested `petition`, `person` and `tracking` objects.
`newsletter_opt_in` is the only consent captured here.

## 6. Web events: `web_events/event_year=<y>/event_month=<m>/*.parquet`

Page views and conversion events from the website. `donation_completed` carries the PayFlow
`donation_id`; `petition_signed` carries the `signature_id`. Timestamps are UTC.

## 7. Finance: `finance/Erloese_Spenden_Konten.xlsx`

The official monthly revenue per general-ledger account, as reported to the board.
Analytics numbers must reconcile with it.

| Account | Meaning | Source system |
|---|---|---|
| 4100 | Direct debit donations | Bank (camt.053) |
| 4110 | Online donations | PayFlow |
| 4120 | Bank transfers | Bank (camt.053) |
| 4130 | Cash at info stands | none |

## How the systems connect

```
CRM.supporters ──< CRM.mandates ──< Bank entries        (MndtId = mandate_id)
                        │
                        └── agency_ref = Agency.Agentur_Ref
CRM.supporters ~~ PayFlow.donor.email ~~ Petitions.person.email   (email match only)
PayFlow.id = Web.donation_id      Petitions.signature_id = Web.signature_id
Bank + PayFlow ──(monthly sums)──> Finance ledger                  (reconciliation)
```

`──<` is a real key; `~~` is a fuzzy match that needs cleaning first.
