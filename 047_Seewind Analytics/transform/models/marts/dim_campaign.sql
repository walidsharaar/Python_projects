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

select
    'UNKNOWN'                as campaign_code,
    'No campaign recorded'   as campaign_name,
    'unknown'                as channel,
    null                     as owner_team,
    null                     as start_date,
    null                     as end_date,
    null                     as budget_eur
