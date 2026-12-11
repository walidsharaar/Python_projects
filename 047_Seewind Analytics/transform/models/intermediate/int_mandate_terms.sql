-- The commercial terms of each mandate, without personal data (no IBAN, no account holder).
-- Source for the snap_crm__mandates snapshot: the CRM overwrites amount and frequency in
-- place, so upgrades and downgrades are only visible if the history is captured.

select
    mandate_id,
    supporter_id,
    amount,
    frequency,
    annual_amount,
    signed_date,
    cancelled_date,
    campaign_code
from {{ ref('stg_crm__mandates') }}
