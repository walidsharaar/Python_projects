-- Staging for CRM consents: one row per consent change (GDPR history per supporter and
-- channel). The latest row per supporter and channel is the current consent.

with source as (

    select * from {{ source('raw', 'crm_consents') }}

),

renamed as (

    select
        consent_id,
        trim(supporter_id)                                  as supporter_id,
        lower(trim(channel))                                as channel,
        lower(trim(status))                                 as status,
        lower(trim(status)) = 'granted'                     as is_granted,
        -- Berlin local time without a zone, like every CRM timestamp
        cast(changed_at as timestamp) at time zone 'Europe/Berlin'  as changed_at,
        -- flag the current row per supporter and channel; history stays available
        row_number() over (
            partition by trim(supporter_id), lower(trim(channel))
            order by cast(changed_at as timestamp) desc, consent_id desc
        ) = 1                                               as is_current,
        _loaded_at

    from source

)

select * from renamed
