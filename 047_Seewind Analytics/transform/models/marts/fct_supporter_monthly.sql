-- Supporter monthly fact: one row per person and month (periodic snapshot), for every
-- person who ever signed a mandate. All supporter KPIs read their flags from here, so
-- "active", "new" and "churned" are defined once. Definitions: docs/kpi_definitions.md.
-- History is computed from the first CRM month so flags are right at the window start;
-- only months in the reporting window (vars kpi_start_month .. kpi_end_month) are kept.

with identity as (

    select supporter_id, person_id from {{ ref('int_supporter_identity') }}

),

mandates as (

    select
        i.person_id,
        m.mandate_id,
        m.signed_date,
        m.cancelled_date,
        m.annual_amount,
        m.frequency
    from {{ ref('stg_crm__mandates') }} as m
    inner join identity as i on m.supporter_id = i.supporter_id

),

months as (

    select
        date_day                                              as month_start,
        last_day(date_day)                                    as month_end,
        year(date_day) * 12 + month(date_day)                 as month_index
    from {{ ref('dim_date') }}
    where date_day = month_start
      and date_day <= date '{{ var("kpi_end_month") }}'

),

persons as (

    select person_id, min(signed_date) as first_mandate_date
    from mandates
    group by person_id

),

grid as (

    select p.person_id, p.first_mandate_date, mo.*
    from persons as p
    cross join months as mo

),

contract as (

    -- mandates in force at month end: signed by then and not yet cancelled
    select
        g.person_id,
        g.month_start,
        count(*)                                              as active_mandates,
        sum(m.annual_amount)                                  as annual_amount,
        count(case when m.frequency = 'monthly' then 1 end)   as monthly_mandates,
        count(case when m.frequency = 'quarterly' then 1 end) as quarterly_mandates,
        max(m.signed_date)                                    as latest_signed_date
    from grid as g
    inner join mandates as m
        on m.person_id = g.person_id
        and m.signed_date <= g.month_end
        and (m.cancelled_date is null or m.cancelled_date > g.month_end)
    group by g.person_id, g.month_start

),

collections as (

    select m.person_id, c.collection_date, c.is_returned
    from {{ ref('int_direct_debit_collections') }} as c
    inner join mandates as m on c.mandate_id = m.mandate_id

),

payments as (

    -- collections in the 90 days up to month end
    select
        g.person_id,
        g.month_start,
        count(case when not c.is_returned then 1 end)         as paid_collections,
        count(case when c.is_returned then 1 end)             as returned_collections
    from grid as g
    inner join collections as c
        on c.person_id = g.person_id
        and c.collection_date <= g.month_end
        and c.collection_date > g.month_end - interval 90 day
    group by g.person_id, g.month_start

),

flags as (

    select
        g.person_id,
        g.month_start,
        g.month_end,
        g.month_index,
        g.first_mandate_date,
        coalesce(ct.active_mandates, 0)                       as active_mandates,
        coalesce(ct.annual_amount, 0)                         as annual_amount,
        coalesce(ct.monthly_mandates, 0)                      as monthly_mandates,
        coalesce(ct.quarterly_mandates, 0)                    as quarterly_mandates,
        ct.latest_signed_date,
        coalesce(p.paid_collections, 0)                       as paid_collections,
        coalesce(p.returned_collections, 0)                   as returned_collections,
        coalesce(ct.active_mandates, 0) > 0                   as is_active_contract,
        coalesce(p.paid_collections, 0) > 0                   as is_active_paying
    from grid as g
    left join contract as ct
        on g.person_id = ct.person_id and g.month_start = ct.month_start
    left join payments as p
        on g.person_id = p.person_id and g.month_start = p.month_start

),

history as (

    select
        *,
        lag(is_active_contract) over (
            partition by person_id order by month_start
        )                                                     as was_active_last_month,
        max(case when is_active_contract then month_index end) over (
            partition by person_id order by month_start
            rows between unbounded preceding and 1 preceding
        )                                                     as last_active_month_index
    from flags

)

select
    person_id,
    month_start,
    month_end,
    is_active_contract,
    is_active_paying,
    active_mandates,
    cast(annual_amount as decimal(12, 2))                     as annual_amount,
    paid_collections,
    returned_collections,
    -- first month of the person's first ever mandate
    month_start = cast(date_trunc('month', first_mandate_date) as date)
        and is_active_contract                                as is_new,
    coalesce(was_active_last_month, false) and not is_active_contract  as is_churned,
    is_active_contract
        and not coalesce(was_active_last_month, false)
        and month_index - last_active_month_index >= 12       as is_reactivated,
    -- why someone with a contract has no payment in the last 90 days (for the bridge)
    case
        when not is_active_contract or is_active_paying then null
        when latest_signed_date > month_end - interval 60 day then 'new, first collection pending'
        when returned_collections > 0 then 'debit returned by bank'
        -- a quarter can be 92 days, so the 90-day rule misses quarterly payers in between
        when monthly_mandates = 0 and quarterly_mandates > 0
            then 'quarterly payer between collections'
        when monthly_mandates = 0 then 'yearly payer between collections'
        else 'no collection in 90 days'
    end                                                       as unpaid_reason

from history
where month_start >= date '{{ var("kpi_start_month") }}'
