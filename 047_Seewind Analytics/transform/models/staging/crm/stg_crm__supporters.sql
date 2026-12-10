-- Staging for CRM supporters: one row per supporter record. Duplicates are kept on purpose;
-- matching them to one person is identity resolution and belongs in intermediate.
-- Only rename, cast and clean here, so every fix to the raw data is visible in one place.

with source as (

    select * from {{ source('raw', 'crm_supporters') }}

),

renamed as (

    select
        -- keys
        trim(supporter_id)                                  as supporter_id,

        -- name and address
        trim(salutation)                                    as salutation,
        trim(first_name)                                    as first_name,
        trim(last_name)                                     as last_name,
        trim(street)                                        as street,
        -- postcodes are text: '01067' lost its leading zero in the CRM export ('1067')
        lpad(trim(postcode), 5, '0')                        as postcode,
        trim(city)                                          as city,
        upper(trim(country_code))                           as country_code,

        -- contact: the same address appears upper-cased or with a trailing space,
        -- and '' is not an email, so it becomes null
        nullif(lower(trim(email)), '')                      as email,

        -- profile
        case
            when try_cast(birth_date as date) = date '1900-01-01' then null  -- CRM placeholder
            when try_cast(birth_date as date) > current_date then null       -- impossible
            else try_cast(birth_date as date)
        end                                                 as birth_date,
        lower(trim(source_channel))                         as source_channel,
        lower(trim(status))                                 as status,
        -- erased records keep their history but must never reach a report with personal data
        coalesce(lower(trim(status)) = 'erased', false)     as is_erased,

        -- the CRM stores Berlin local time without a zone; make it an absolute timestamp
        cast(created_at as timestamp) at time zone 'Europe/Berlin'  as created_at,
        cast(updated_at as timestamp) at time zone 'Europe/Berlin'  as updated_at,

        -- lineage
        _loaded_at

    from source

)

select * from renamed
