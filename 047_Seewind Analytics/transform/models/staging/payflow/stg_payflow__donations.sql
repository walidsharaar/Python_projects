-- Staging for PayFlow online donations: one row per donation, latest version (the loader
-- merges on id, so a refund replaces the original row). Amount arrives as text.

with source as (

    select * from {{ source('raw', 'payflow_donations') }}

),

renamed as (

    select
        -- keys
        id                                                  as donation_id,

        -- what happened
        lower(trim(status))                                 as status,
        cast(amount as decimal(10, 2))                      as amount,
        upper(trim(currency))                               as currency,  -- 'eur' appears too
        lower(trim(payment_method))                         as payment_method,
        recurring                                           as is_recurring,
        nullif(upper(trim(campaign_code)), '')              as campaign_code,

        -- PayFlow sends UTC with 'Z'
        cast(created_at as timestamptz)                     as created_at,
        cast(updated_at as timestamptz)                     as updated_at,

        -- donor (personal data); email is the only link to the CRM
        nullif(lower(trim(donor__email)), '')               as donor_email,
        trim(donor__first_name)                             as donor_first_name,
        trim(donor__last_name)                              as donor_last_name,
        upper(trim(donor__country))                         as donor_country,

        -- marketing attribution
        lower(utm__source)                                  as utm_source,
        lower(utm__medium)                                  as utm_medium,
        lower(utm__campaign)                                as utm_campaign,

        _loaded_at

    from source

)

select * from renamed
