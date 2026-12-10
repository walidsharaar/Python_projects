-- Calendar dimension: one row per day from the oldest CRM record to the end of next year.
-- The day list comes from a cross-database macro (DuckDB range / Databricks sequence).

with days as (

    {{ date_spine('2019-01-01', '2028-01-01') }}

)

select
    date_day,
    year(date_day)                                  as year,
    quarter(date_day)                               as quarter,
    month(date_day)                                 as month,
    cast(year(date_day) as string) || '-'
        || lpad(cast(month(date_day) as string), 2, '0')  as year_month,
    cast(date_trunc('month', date_day) as date)     as month_start,
    case month(date_day)
        when 1 then 'January' when 2 then 'February' when 3 then 'March'
        when 4 then 'April' when 5 then 'May' when 6 then 'June'
        when 7 then 'July' when 8 then 'August' when 9 then 'September'
        when 10 then 'October' when 11 then 'November' when 12 then 'December'
    end                                             as month_name,
    weekofyear(date_day)                            as iso_week,
    {{ iso_weekday('date_day') }}                            as iso_weekday,
    {{ iso_weekday('date_day') }} in (6, 7)                  as is_weekend

from days
