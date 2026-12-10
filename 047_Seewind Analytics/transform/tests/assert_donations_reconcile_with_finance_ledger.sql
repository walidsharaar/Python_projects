-- Finance reconciliation: every month, the donation fact must match the finance ledger
-- within 0.5 % per account (4100 direct debits, 4110 online, 4120 transfers).
-- Account 4130 (cash at info stands) has no source system and is a known gap.
-- Returns one row per month and account that does not reconcile. Severity warn: a gap is
-- reported to Finance, it does not stop the pipeline. Known finding: 2025-09 account 4100,
-- a manual correction booked twice in the ledger.

{{ config(severity='warn', store_failures=true) }}

with analytics as (

    select
        cast(date_trunc('month', donation_date) as date)  as month,
        ledger_account                                    as account,
        sum(amount_eur)                                   as analytics_eur
    from {{ ref('fact_donation') }}
    group by all

),

ledger as (

    select month, account, amount as ledger_eur
    from {{ ref('stg_finance__ledger') }}
    where account in (4100, 4110, 4120)

)

select
    l.month,
    l.account,
    l.ledger_eur,
    coalesce(a.analytics_eur, 0)                          as analytics_eur,
    l.ledger_eur - coalesce(a.analytics_eur, 0)           as difference_eur,
    round(100 * (l.ledger_eur - coalesce(a.analytics_eur, 0)) / nullif(l.ledger_eur, 0), 2)
                                                          as difference_pct
from ledger as l
left join analytics as a on l.month = a.month and l.account = a.account
where abs(l.ledger_eur - coalesce(a.analytics_eur, 0)) > 0.005 * abs(l.ledger_eur)
