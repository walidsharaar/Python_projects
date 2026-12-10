-- Staging for petition signatures: one row per signature. The export switched timestamp
-- format on 2025-10-01 (local with offset -> UTC with 'Z'); parsing as a zoned timestamp reads
-- both correctly. Double signatures are kept here and handled in intermediate.

with source as (

    select * from {{ source('raw', 'petition_signatures') }}

),

renamed as (

    select
        -- keys
        signature_id,
        trim(petition__id)                                  as petition_id,

        -- signature
        {{ iso_to_timestamp('signed_at') }}              as signed_at,
        trim(petition__title)                               as petition_title,
        nullif(upper(trim(petition__campaign_code)), '')    as campaign_code,
        coalesce(newsletter_opt_in, false)                  as has_newsletter_opt_in,
        lower(client)                                       as client,

        -- person (personal data)
        nullif(lower(trim(person__email)), '')              as email,
        trim(person__first_name)                            as first_name,
        trim(person__last_name)                             as last_name,
        lpad(trim(person__postcode), 5, '0')                as postcode,

        -- attribution: null for direct visits
        lower(tracking__utm_source)                         as utm_source,
        lower(tracking__utm_medium)                         as utm_medium,
        lower(tracking__utm_campaign)                       as utm_campaign,

        _source_file,
        _loaded_at

    from source

)

select * from renamed
