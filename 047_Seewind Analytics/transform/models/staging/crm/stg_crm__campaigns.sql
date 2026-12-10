-- Staging for CRM campaigns: one row per campaign. Rename, cast and trim only; no joins,
-- no business logic. This is the worked example for the other staging models.

with source as (

    select * from {{ source('raw', 'crm_campaigns') }}

),

renamed as (

    select
        -- keys
        upper(trim(campaign_code))          as campaign_code,

        -- attributes
        trim(campaign_name)                 as campaign_name,
        lower(trim(channel))                as channel,
        trim(owner_team)                    as owner_team,

        -- dates: the CRM stores them as ISO text
        cast(start_date as date)            as start_date,
        cast(end_date as date)              as end_date,

        -- money
        cast(budget_eur as decimal(12, 2))  as budget_eur,

        -- lineage
        _loaded_at

    from source

)

select * from renamed
