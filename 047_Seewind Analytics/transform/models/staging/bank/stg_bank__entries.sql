-- Staging for camt.053 bank entries: one row per booked entry, typed and signed.
-- The bank sent the 2025-03 statement twice (same MsgId). Entries from a repeated
-- statement are flagged here; downstream models keep only the first delivery.

with source as (

    select * from {{ source('raw', 'bank_entries') }}

),

first_delivery as (

    -- the first file per statement message id; '..._2025-03.xml' sorts before '..._KORREKTUR.xml'
    select msg_id, min(_source_file) as first_file
    from source
    group by msg_id

),

renamed as (

    select
        -- keys
        trim(s.bank_ref)                                    as bank_ref,
        trim(s.entry_ref)                                   as entry_ref,
        trim(s.msg_id)                                      as msg_id,

        -- booking
        cast(s.booking_date as date)                        as booking_date,
        cast(s.value_date as date)                          as value_date,
        cast(s.amount as decimal(12, 2))                    as amount,
        upper(s.currency)                                   as currency,
        s.credit_debit,
        -- money in is positive, money out (returns, charges) negative
        case when s.credit_debit = 'CRDT' then 1 else -1 end
            * cast(s.amount as decimal(12, 2))              as signed_amount,

        -- what kind of entry (ISO bank transaction codes)
        s.family_code,
        s.sub_family_code,
        case
            when s.family_code = 'RDDT' and s.credit_debit = 'CRDT' then 'direct_debit'
            when s.family_code = 'RDDT' and s.credit_debit = 'DBIT' then 'direct_debit_return'
            when s.family_code = 'RCDT' then 'transfer'
            when s.family_code = 'MDOP' then 'bank_charge'
            else 'other'
        end                                                 as entry_type,

        -- references
        nullif(s.end_to_end_id, 'NOTPROVIDED')              as end_to_end_id,
        s.mandate_id,
        s.return_reason_code,
        s.return_info,
        s.remittance_info,
        -- transfers carry the supporter id only in free text, and only sometimes
        nullif(regexp_extract(s.remittance_info, '(SW-[0-9]{6})', 1), '')  as remittance_supporter_id,

        -- payer (personal data)
        s.debtor_name,
        s.debtor_iban,

        -- delivery
        s._source_file <> f.first_file                      as is_duplicate_delivery,
        s._source_file,
        s._loaded_at

    from source as s
    inner join first_delivery as f on s.msg_id = f.msg_id

)

select * from renamed
