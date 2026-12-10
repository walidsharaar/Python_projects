-- Staging for the finance workbook: one row per month and general-ledger account.
-- The 'Summe' total row of each sheet is dropped, and the amount column, named 'Betrag'
-- in 2024 and 'Betrag (EUR)' later, becomes one column.

with source as (

    select * from {{ source('raw', 'finance_ledger') }}

),

renamed as (

    select
        cast(monat as date)                                 as month,
        cast(konto as integer)                              as account,
        trim(kontobezeichnung)                              as account_name,
        cast(coalesce(betrag_eur, betrag) as decimal(12, 2))  as amount,
        _sheet,
        _loaded_at

    from source
    where monat <> 'Summe'

)

select * from renamed
