-- Staging for StrassenWerk agency sign-ups: one row per delivered CSV line. German formats
-- (dd.mm.yyyy, decimal comma, IBAN with spaces) become standard types. Rows the agency sent
-- again in a later week are flagged, so downstream models can use the first delivery only.

with source as (

    select * from {{ source('raw', 'agency_signups') }}

),

renamed as (

    select
        -- keys
        upper(trim(agentur_ref))                            as agency_ref,
        trim(werber_id)                                     as recruiter_id,

        -- sign-up
        try_strptime(trim(datum), '%d.%m.%Y')::date         as signup_date,
        -- column only exists from 2025-KW27 (schema drift); null before
        lower(trim(kanal))                                  as agency_channel,
        upper(trim(kampagne))                               as campaign_code,
        cast(replace(trim(betrag), ',', '.') as decimal(10, 2))  as amount,
        case lower(trim(rhythmus))
            when 'monatlich' then 'monthly'
            when 'vierteljährlich' then 'quarterly'
            when 'jährlich' then 'yearly'
        end                                                 as frequency,

        -- person (personal data)
        trim(anrede)                                        as salutation,
        trim(vorname)                                       as first_name,
        trim(nachname)                                      as last_name,
        trim(strasse)                                       as street,
        lpad(trim(plz), 5, '0')                             as postcode,
        trim(ort)                                           as city,
        nullif(lower(trim(e_mail)), '')                     as email,
        upper(replace(iban, ' ', ''))                       as iban,

        -- delivery
        row_number() over (
            partition by upper(trim(agentur_ref)) order by _source_file, _source_row
        ) > 1                                               as is_redelivered,
        _source_file,
        _loaded_at

    from source

)

select * from renamed
