-- Donation fact: one row per money movement from a donor. Grain: donation_key.
-- Positive = money in, negative = money back (returned debits, refunds). Bank charges are
-- excluded. Dates follow the finance ledger's rules, so totals reconcile with account
-- 4100 (direct debits), 4110 (online) and 4120 (transfers).

with bank as (

    select * from {{ ref('stg_bank__entries') }}
    where not is_duplicate_delivery            -- the 2025-03 statement was delivered twice
      and entry_type <> 'bank_charge'

),

mandates as (

    select mandate_id, supporter_id, campaign_code from {{ ref('stg_crm__mandates') }}

),

online as (

    select * from {{ ref('stg_payflow__donations') }}
    where status in ('succeeded', 'refunded')  -- failed and pending never moved money

),

emails as (

    select email, supporter_id from {{ ref('int_supporter_email_lookup') }}

),

bank_movements as (

    select
        'bank-' || b.bank_ref                             as donation_key,
        'bank'                                            as source_system,
        b.entry_type                                      as donation_type,
        b.booking_date                                    as donation_date,
        coalesce(m.supporter_id, b.remittance_supporter_id)  as supporter_id,
        m.campaign_code,
        b.mandate_id,
        null                                              as online_donation_id,
        b.return_reason_code,
        b.signed_amount                                   as amount_eur,
        case when b.entry_type = 'transfer' then 4120 else 4100 end  as ledger_account
    from bank as b
    left join mandates as m on b.mandate_id = m.mandate_id

),

online_gifts as (

    -- the gift, on the day it was made (UTC, as finance books it)
    select
        'payflow-' || o.donation_id                       as donation_key,
        'payflow'                                         as source_system,
        'online'                                          as donation_type,
        cast(timezone('UTC', o.created_at) as date)       as donation_date,
        e.supporter_id,
        o.campaign_code,
        null                                              as mandate_id,
        o.donation_id                                     as online_donation_id,
        null                                              as return_reason_code,
        o.amount                                          as amount_eur,
        4110                                              as ledger_account
    from online as o
    left join emails as e on o.donor_email = e.email

),

online_refunds as (

    -- the refund, on the day it happened, as a separate negative movement
    select
        'payflow-refund-' || o.donation_id,
        'payflow',
        'online_refund',
        cast(timezone('UTC', o.updated_at) as date),
        e.supporter_id,
        o.campaign_code,
        null,
        o.donation_id,
        null,
        -o.amount,
        4110
    from online as o
    left join emails as e on o.donor_email = e.email
    where o.status = 'refunded'

),

movements as (

    select * from bank_movements
    union all
    select * from online_gifts
    union all
    select * from online_refunds

)

select
    donation_key,
    source_system,
    donation_type,
    donation_date,
    coalesce(supporter_id, 'UNKNOWN')                     as supporter_id,
    coalesce(campaign_code, 'UNKNOWN')                    as campaign_code,
    mandate_id,
    online_donation_id,
    return_reason_code,
    cast(amount_eur as decimal(12, 2))                    as amount_eur,
    ledger_account,
    supporter_id is not null                              as is_matched_to_supporter

from movements
