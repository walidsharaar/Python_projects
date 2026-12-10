-- Campaign dimension: one row per CRM campaign, plus an 'UNKNOWN' member so every
-- donation joins to a campaign even when none was recorded.

select
    campaign_code,
    campaign_name,
    channel,
    owner_team,
    start_date,
    end_date,
    budget_eur
from {{ ref('stg_crm__campaigns') }}

union all

select 'UNKNOWN', 'No campaign recorded', 'unknown', null, null, null, null
