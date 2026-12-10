-- Calendar dimension: one row per day from the oldest CRM record to the end of next year.

with days as (

    select cast(range as date) as date_day
    from range(date '2019-01-01', date '2028-01-01', interval 1 day)

)

select
    date_day,
    year(date_day)                                  as year,
    quarter(date_day)                               as quarter,
    month(date_day)                                 as month,
    strftime(date_day, '%Y-%m')                     as year_month,
    cast(date_trunc('month', date_day) as date)     as month_start,
    strftime(date_day, '%B')                        as month_name,
    weekofyear(date_day)                            as iso_week,
    isodow(date_day)                                as iso_weekday,
    isodow(date_day) in (6, 7)                      as is_weekend

from days
