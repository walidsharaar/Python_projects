-- Staging for the AI enrichment output: one row per distinct masked transfer purpose text.

select
    remittance_text,
    lower(category)                                           as category,
    method,
    model,
    classified_at
from {{ source('raw', 'remittance_categories') }}
