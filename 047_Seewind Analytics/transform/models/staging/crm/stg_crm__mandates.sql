-- Staging for CRM mandates: one row per SEPA direct-debit mandate (a supporter's permission
-- to collect a fixed amount regularly). Clean and type only; which mandates count as
-- "active" in a month is business logic and belongs in intermediate.

with source as (

    select * from {{ source('raw', 'crm_mandates') }}

),

renamed as (

    select
        -- keys
        trim(mandate_id)                                    as mandate_id,
        trim(supporter_id)                                  as supporter_id,
        nullif(upper(trim(campaign_code)), '')              as campaign_code,
        -- join key to the street-fundraising agency files (Agentur_Ref)
        nullif(upper(trim(agency_ref)), '')                 as agency_ref,

        -- bank account (personal data): one format, no spaces, so it can be compared
        upper(replace(iban, ' ', ''))                       as iban,
        trim(account_holder)                                as account_holder,

        -- money: the CRM stores a floating-point number; money must be exact
        cast(amount as decimal(10, 2))                      as amount,
        case upper(trim(frequency))
            when 'M' then 'monthly'
            when 'Q' then 'quarterly'
            when 'Y' then 'yearly'
        end                                                 as frequency,
        -- one comparable number: 10 EUR monthly = 30 EUR quarterly = 120 EUR a year
        cast(amount as decimal(10, 2)) * case upper(trim(frequency))
            when 'M' then 12
            when 'Q' then 4
            when 'Y' then 1
        end                                                 as annual_amount,

        -- lifecycle
        try_cast(signed_date as date)                       as signed_date,
        try_cast(cancelled_date as date)                    as cancelled_date,
        nullif(trim(cancel_reason), '')                     as cancel_reason,
        cancelled_date is not null                          as is_cancelled,
        -- data-quality flag, not a fix: 3 mandates are cancelled before they were signed
        coalesce(
            try_cast(cancelled_date as date) < try_cast(signed_date as date), false
        )                                                   as is_cancel_before_sign,

        -- the CRM stores Berlin local time without a zone; make it an absolute timestamp
        cast(created_at as timestamp) at time zone 'Europe/Berlin'  as created_at,
        cast(updated_at as timestamp) at time zone 'Europe/Berlin'  as updated_at,

        -- lineage
        _loaded_at

    from source

)

select * from renamed
