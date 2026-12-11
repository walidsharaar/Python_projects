-- Donor dimension: one row per person (duplicate CRM records merged), without personal data
-- (no name, email, address or IBAN), plus an 'UNKNOWN' member for donations no one matches.
-- Attributes come from the person's oldest record; mandates and consent cover all records.

with identity as (

    select * from {{ ref('int_supporter_identity') }}

),

supporters as (

    select * from {{ ref('stg_crm__supporters') }}

),

survivors as (

    select s.*
    from supporters as s
    inner join identity as i on s.supporter_id = i.supporter_id
    where i.is_surviving_record

),

records as (

    select
        person_id,
        count(*)                                              as supporter_records,
        min(s.created_at)                                     as first_created_at
    from identity as i
    inner join supporters as s on i.supporter_id = s.supporter_id
    group by person_id

),

mandates as (

    select
        i.person_id,
        min(m.signed_date)                                    as first_mandate_date,
        count(*)                                              as mandates,
        count(case when not m.is_cancelled then 1 end)        as open_mandates,
        sum(case when not m.is_cancelled then m.annual_amount end)  as open_annual_amount
    from {{ ref('stg_crm__mandates') }} as m
    inner join identity as i on m.supporter_id = i.supporter_id
    group by i.person_id

),

email_consent as (

    -- the latest email consent decision across all of the person's records
    select person_id, is_granted as has_email_consent
    from (
        select
            i.person_id,
            c.is_granted,
            row_number() over (
                partition by i.person_id order by c.changed_at desc, c.consent_id desc
            )                                                 as rn
        from {{ ref('stg_crm__consents') }} as c
        inner join identity as i on c.supporter_id = i.supporter_id
        where c.is_current and c.channel = 'email'
    ) as latest
    where rn = 1

)

select
    s.supporter_id                                            as person_id,
    r.supporter_records,
    s.source_channel                                          as first_channel,
    s.status,
    s.is_erased,
    cast(date_trunc('month', {{ date_in_tz('r.first_created_at', 'Europe/Berlin') }}) as date)
                                                              as cohort_month,
    left(s.postcode, 1)                                       as postcode_zone,  -- region only
    case
        when s.birth_date is null then 'unknown'
        when {{ full_years_between('s.birth_date', 'current_date') }} < 30 then 'under 30'
        when {{ full_years_between('s.birth_date', 'current_date') }} < 50 then '30-49'
        when {{ full_years_between('s.birth_date', 'current_date') }} < 70 then '50-69'
        else '70+'
    end                                                       as age_band,
    coalesce(c.has_email_consent, false)                      as has_email_consent,
    m.first_mandate_date,
    coalesce(m.mandates, 0)                                   as mandates,
    coalesce(m.open_mandates, 0) > 0                          as has_open_mandate,
    coalesce(m.open_annual_amount, 0)                         as open_annual_amount

from survivors as s
inner join records as r on s.supporter_id = r.person_id
left join mandates as m on s.supporter_id = m.person_id
left join email_consent as c on s.supporter_id = c.person_id

union all

select
    'UNKNOWN'                as person_id,
    0                        as supporter_records,
    'unknown'                as first_channel,
    'unknown'                as status,
    false                    as is_erased,
    null                     as cohort_month,
    null                     as postcode_zone,
    'unknown'                as age_band,
    false                    as has_email_consent,
    null                     as first_mandate_date,
    0                        as mandates,
    false                    as has_open_mandate,
    0                        as open_annual_amount
