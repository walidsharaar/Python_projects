-- Staging for website events: one row per event. The tracking pipeline delivers
-- at least once, so exact repeats of an event_id are removed here (a technical duplicate,
-- not a business decision). event_ts is UTC without a zone marker.

with source as (

    select * from {{ source('raw', 'web_events') }}

),

deduplicated as (

    select *
    from source
    qualify row_number() over (partition by event_id order by _source_file, _loaded_at) = 1

),

renamed as (

    select
        event_id,
        event_ts at time zone 'UTC'                         as event_at,
        anonymous_id,
        session_id,
        lower(event_name)                                   as event_name,
        page_path,
        lower(device_type)                                  as device_type,
        referrer,
        lower(utm_source)                                   as utm_source,
        lower(utm_campaign)                                 as utm_campaign,
        -- links to the other systems
        donation_id,
        signature_id,
        _loaded_at

    from deduplicated

)

select * from renamed
