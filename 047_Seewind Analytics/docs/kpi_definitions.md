# KPI definitions

Written as if agreed with Fundraising and Finance (fictional owners). Every supporter KPI
is computed once, in `marts.fct_supporter_monthly` (one row per person and month), and
every report reads it from there. A "person" is a supporter after duplicate CRM records
are merged (`int_supporter_identity`): 10,300 CRM records are 10,000 people.

## Supporter KPIs

| KPI | Definition | Column | Owner |
|---|---|---|---|
| Aktiver Förderer (Vertrag), active by contract | Person with at least one mandate signed on or before month end and not cancelled by then | `is_active_contract` | Fundraising |
| Aktiver Förderer (zahlend), active by payment | Person with at least one collected, not returned direct debit in the 90 days up to month end | `is_active_paying` | Finance |
| Neuförderer, new supporter | First month of the person's first ever mandate | `is_new` | Fundraising |
| Gekündigt, churned | Active by contract last month, not this month | `is_churned` | Fundraising |
| Reaktivierung, reactivated | Active again after at least 12 months without an active mandate | `is_reactivated` | Fundraising |
| 12-Monats-Bindung, 12-month retention | Share of a monthly cohort (first mandate) still active by contract 12 months later | `rpt_cohort_retention` | Fundraising |
| Rücklastschriftquote, return rate | Returned direct debits ÷ collected direct debits, by collection month | `int_direct_debit_collections` | Finance |
| Netto-Spendeneinnahmen, net donation income | Sum of `fact_donation.amount_eur` (returns and refunds negative); must match the finance ledger within 0.5 % per month and account | `fact_donation` | Finance |

## Why there are two "active" numbers

Both are honest. Fundraising asks "who has promised to give?", Finance asks "whose money
arrived?". `rpt_active_supporter_bridge` explains every person of the difference.
November 2026, scale 1.0:

| Step | Supporters |
|---|---:|
| Active by contract (Fundraising) | 3,692 |
| minus: yearly payer between collections | −287 |
| minus: quarterly payer between collections | −186 |
| minus: new, first collection pending | −70 |
| minus: debit returned by bank | −7 |
| plus: paid, mandate already cancelled | +23 |
| **Active by payment (Finance)** | **3,165** |

A test (`assert_active_supporter_bridge_is_complete`) checks every month that the steps
add up exactly.

**Finding for Finance:** the 90-day rule counts 186 quarterly payers as "not paying" in the
months between their collections, because a quarter can be 92 days long. Suggested
decision: measure "paying" against each person's own payment cycle (monthly 35 days,
quarterly 100 days, yearly 380 days). Until Finance agrees, the definition stays as written
and the bridge shows the effect.

## Known gaps and decisions

| Topic | Decision |
|---|---|
| Duplicate CRM records | Merged by normalised name + street + postcode; the oldest record survives. Email is not used for merging because duplicates often have a different or missing email. |
| GDPR-erased records | Never merged, never matched by email, no personal data in marts. They keep their mandates and payments, so totals stay correct. |
| Online donors not in the CRM | `person_id = 'UNKNOWN'` in `fact_donation`; about 60 % of online gifts. Counted in income, not in supporter KPIs. |
| Mandate upgrades | The CRM overwrites amounts in place; `snap_crm__mandates` keeps the history from the first snapshot run onwards. |
| Cash at info stands (account 4130) | No source system; cannot be reconciled and is excluded from the reconciliation test. |
| Reporting window | `kpi_start_month` to `kpi_end_month` in `dbt_project.yml` (Jan 2024 to Nov 2026). History before is used to set flags correctly at the start. |
