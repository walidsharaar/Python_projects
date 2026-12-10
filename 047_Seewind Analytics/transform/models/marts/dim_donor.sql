-- Donor dimension: one row per CRM supporter record, without personal data (no name,
-- email, address or IBAN), plus an 'UNKNOWN' member for donations no supporter matches.
-- Duplicate people are still separate rows until identity resolution is built.

with supporters as (

    select * from {{ ref('stg_crm__supporters') }}

),

mandates as (

    select
        supporter_id,
        min(signed_date)                                  as first_mandate_date,
        count(*)                                          as mandates,
        count(*) filter (where not is_cancelled)          as open_mandates,
        sum(annual_amount) filter (where not is_cancelled)  as open_annual_amount
    from {{ ref('stg_crm__mandates') }}
    group by supporter_id

),

email_consent as (

    select supporter_id, is_granted as has_email_consent
    from {{ ref('stg_crm__consents') }}
    where is_current and channel = 'email'

)

select
    s.supporter_id,
    s.source_channel,
    s.status,
    s.is_erased,
    cast(date_trunc('month', {{ date_in_tz('s.created_at', 'Europe/Berlin') }}) as date)
                                                          as cohort_month,
    left(s.postcode, 1)                                   as postcode_zone,  -- region, not address
    case
        when s.birth_date is null then 'unknown'
        when {{ full_years_between('s.birth_date', 'current_date') }} < 30 then 'under 30'
        when {{ full_years_between('s.birth_date', 'current_date') }} < 50 then '30-49'
        when {{ full_years_between('s.birth_date', 'current_date') }} < 70 then '50-69'
        else '70+'
    end                                                   as age_band,
    coalesce(c.has_email_consent, false)                  as has_email_consent,
    m.first_mandate_date,
    coalesce(m.mandates, 0)                               as mandates,
    coalesce(m.open_mandates, 0) > 0                      as has_open_mandate,
    coalesce(m.open_annual_amount, 0)                     as open_annual_amount

from supporters as s
left join mandates as m on s.supporter_id = m.supporter_id
left join email_consent as c on s.supporter_id = c.supporter_id

union all

select 'UNKNOWN', 'unknown', 'unknown', false, null, null, 'unknown', false, null, 0, false, 0
