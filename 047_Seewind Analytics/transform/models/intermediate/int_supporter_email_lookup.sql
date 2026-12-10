-- One CRM supporter per email address, so online donations and petitions can be linked
-- to the CRM. Duplicate supporter records can share an email; the oldest record wins
-- until proper identity resolution exists. Erased records are never matched.

select
    email,
    min(supporter_id)                as supporter_id,
    count(*)                         as supporter_records_with_email

from {{ ref('stg_crm__supporters') }}
where email is not null
  and not is_erased
group by email
