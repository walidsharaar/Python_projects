-- The bridge must explain the whole gap: for every month, starting at "active by contract",
-- subtracting each reason and adding the payers without a contract must land exactly on
-- "active by payment". Returns the months where it does not.

with bridge as (

    select
        month_start,
        sum(case when step in (1, 2, 3) then supporters else 0 end)  as computed,
        sum(case when step = 4 then supporters else 0 end)           as active_by_payment
    from {{ ref('rpt_active_supporter_bridge') }}
    group by month_start

)

select *
from bridge
where computed <> active_by_payment
