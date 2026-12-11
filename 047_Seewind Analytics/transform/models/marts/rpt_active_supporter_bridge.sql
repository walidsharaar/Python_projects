-- The "two honest numbers" report. Fundraising counts supporters with a mandate in force
-- (active by contract); Finance counts supporters whose money arrived in the last 90 days
-- (active by payment). This bridge explains every supporter of the difference, per month:
-- start at contract, subtract each reason for no payment, add payers without a contract.

with monthly as (

    select * from {{ ref('fct_supporter_monthly') }}

),

steps as (

    select month_start, 1 as step, 'Active by contract (Fundraising)' as bucket,
           count(case when is_active_contract then 1 end) as supporters
    from monthly group by month_start

    union all

    select month_start, 2 as step, 'minus: ' || unpaid_reason as bucket, -count(*) as supporters
    from monthly
    where unpaid_reason is not null
    group by month_start, unpaid_reason

    union all

    select month_start, 3 as step, 'plus: paid, mandate already cancelled' as bucket,
           count(case when is_active_paying and not is_active_contract then 1 end) as supporters
    from monthly group by month_start

    union all

    select month_start, 4 as step, 'Active by payment (Finance)' as bucket,
           count(case when is_active_paying then 1 end) as supporters
    from monthly group by month_start

)

select month_start, step, bucket, supporters
from steps
