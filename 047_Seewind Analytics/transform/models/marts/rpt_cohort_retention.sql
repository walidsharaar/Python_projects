-- Cohort retention: of the people who signed their first mandate in a month, which share
-- is still active by contract N months later, split by the channel that recruited them
-- (for example street fundraising vs online). Up to 24 months after the start.

with monthly as (

    select * from {{ ref('fct_supporter_monthly') }}

),

cohorts as (

    select m.person_id, m.month_start as cohort_month, d.first_channel
    from monthly as m
    inner join {{ ref('dim_donor') }} as d on m.person_id = d.person_id
    where m.is_new

),

followed as (

    select
        c.cohort_month,
        c.first_channel,
        (year(m.month_start) * 12 + month(m.month_start))
            - (year(c.cohort_month) * 12 + month(c.cohort_month))  as months_since_start,
        m.is_active_contract
    from cohorts as c
    inner join monthly as m
        on c.person_id = m.person_id and m.month_start >= c.cohort_month

)

select
    cohort_month,
    first_channel,
    months_since_start,
    count(*)                                                  as cohort_size,
    count(case when is_active_contract then 1 end)            as still_active,
    round(count(case when is_active_contract then 1 end) / count(*), 4)  as retention_rate
from followed
where months_since_start <= 24
group by cohort_month, first_channel, months_since_start
