-- Identity resolution: maps every CRM supporter record to one person.
-- The CRM holds the same person twice when they signed up again later (new record, new id).
-- Two records are one person when first name, last name, street and postcode match after
-- normalising case, spaces and umlaut spellings (Müller = Mueller). The oldest record is the
-- surviving one and gives the person its id. Erased records (no name, no street) never merge.

with supporters as (

    select * from {{ ref('stg_crm__supporters') }}

),

keyed as (

    select
        supporter_id,
        created_at,
        case
            when is_erased or street is null or first_name is null or last_name is null
                then 'record:' || supporter_id
            else
                lower(first_name) || '|'
                || replace(replace(replace(replace(lower(last_name),
                    'ä', 'ae'), 'ö', 'oe'), 'ü', 'ue'), 'ß', 'ss') || '|'
                || lower(street) || '|'
                || coalesce(postcode, '')
        end                                                   as match_key
    from supporters

),

ranked as (

    select
        supporter_id,
        match_key,
        -- the oldest record of a person survives; ids are a stable tie-breaker
        first_value(supporter_id) over (
            partition by match_key order by created_at, supporter_id
        )                                                     as person_id,
        count(*) over (partition by match_key)                as records_in_person
    from keyed

)

select
    supporter_id,
    person_id,
    supporter_id = person_id                                  as is_surviving_record,
    records_in_person,
    match_key
from ranked
