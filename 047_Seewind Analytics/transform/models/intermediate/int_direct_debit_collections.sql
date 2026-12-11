-- One row per direct-debit collection with its outcome: collected, or returned later
-- (Rücklastschrift). Incremental: a normal run only reprocesses collections from the last
-- return_lookback_days, because a return can arrive up to 8 weeks after the collection and
-- must update a row that was already loaded. Merged on end_to_end_id.

{{
    config(
        materialized='incremental',
        unique_key='end_to_end_id',
        incremental_strategy=('merge' if target.type == 'databricks' else 'delete+insert'),
        on_schema_change='append_new_columns'
    )
}}

with bank as (

    select * from {{ ref('stg_bank__entries') }}
    where not is_duplicate_delivery

),

collections as (

    select end_to_end_id, mandate_id, booking_date as collection_date, amount, bank_ref
    from bank
    where entry_type = 'direct_debit'
    {% if is_incremental() %}
      -- reprocess the lookback window so late returns update their collection
      and booking_date >= (
          select max(collection_date) from {{ this }}
      ) - interval {{ var('return_lookback_days') }} day
    {% endif %}

),

returns as (

    select
        end_to_end_id,
        min(booking_date)                                     as return_date,
        min(return_reason_code)                               as return_reason_code
    from bank
    where entry_type = 'direct_debit_return'
    group by end_to_end_id

)

select
    c.end_to_end_id,
    c.mandate_id,
    c.collection_date,
    c.amount,
    r.return_date is not null                                 as is_returned,
    r.return_date,
    r.return_reason_code,
    c.bank_ref
from collections as c
left join returns as r on c.end_to_end_id = r.end_to_end_id
