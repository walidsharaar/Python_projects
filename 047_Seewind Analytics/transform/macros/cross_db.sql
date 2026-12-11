{#-
  Cross-database helpers: the same models run on DuckDB (local, CI) and Databricks.
  Each macro dispatches on the adapter: duckdb__<name> or default__<name> (Databricks / Spark SQL).
  Only the few functions that differ between the two dialects live here.
-#}

{#- Local wall-clock text/timestamp without a zone (e.g. CRM, Berlin) -> absolute UTC instant. -#}
{% macro local_to_utc(expr, tz) -%}
    {{ return(adapter.dispatch('local_to_utc')(expr, tz)) }}
{%- endmacro %}
{% macro duckdb__local_to_utc(expr, tz) -%}
    (cast({{ expr }} as timestamp) at time zone '{{ tz }}')
{%- endmacro %}
{% macro default__local_to_utc(expr, tz) -%}
    to_utc_timestamp(cast({{ expr }} as timestamp), '{{ tz }}')
{%- endmacro %}


{#- ISO-8601 text with 'Z' or an offset (PayFlow, petitions) -> absolute instant. -#}
{% macro iso_to_timestamp(expr) -%}
    {{ return(adapter.dispatch('iso_to_timestamp')(expr)) }}
{%- endmacro %}
{% macro duckdb__iso_to_timestamp(expr) -%}
    cast({{ expr }} as timestamptz)
{%- endmacro %}
{% macro default__iso_to_timestamp(expr) -%}
    cast({{ expr }} as timestamp)
{%- endmacro %}


{#- Timestamp without a zone that is known to be UTC (web tracking) -> absolute instant. -#}
{% macro utc_to_timestamp(expr) -%}
    {{ return(adapter.dispatch('utc_to_timestamp')(expr)) }}
{%- endmacro %}
{% macro duckdb__utc_to_timestamp(expr) -%}
    ({{ expr }} at time zone 'UTC')
{%- endmacro %}
{% macro default__utc_to_timestamp(expr) -%}
    to_utc_timestamp(cast({{ expr }} as timestamp), 'UTC')
{%- endmacro %}


{#- Calendar date of an instant as seen in a time zone (bookings in UTC, cohorts in Berlin). -#}
{% macro date_in_tz(expr, tz) -%}
    {{ return(adapter.dispatch('date_in_tz')(expr, tz)) }}
{%- endmacro %}
{% macro duckdb__date_in_tz(expr, tz) -%}
    cast(timezone('{{ tz }}', {{ expr }}) as date)
{%- endmacro %}
{% macro default__date_in_tz(expr, tz) -%}
    to_date(from_utc_timestamp({{ expr }}, '{{ tz }}'))
{%- endmacro %}


{#- German date text 'dd.mm.yyyy' -> date; null when it does not parse. -#}
{% macro parse_german_date(expr) -%}
    {{ return(adapter.dispatch('parse_german_date')(expr)) }}
{%- endmacro %}
{% macro duckdb__parse_german_date(expr) -%}
    cast(try_strptime({{ expr }}, '%d.%m.%Y') as date)
{%- endmacro %}
{% macro default__parse_german_date(expr) -%}
    to_date(try_to_timestamp({{ expr }}, 'dd.MM.yyyy'))
{%- endmacro %}


{#- Completed years between two dates (an age), not year boundaries crossed. -#}
{% macro full_years_between(start_date, end_date) -%}
    {{ return(adapter.dispatch('full_years_between')(start_date, end_date)) }}
{%- endmacro %}
{% macro duckdb__full_years_between(start_date, end_date) -%}
    date_sub('year', {{ start_date }}, {{ end_date }})
{%- endmacro %}
{% macro default__full_years_between(start_date, end_date) -%}
    cast(floor(months_between({{ end_date }}, {{ start_date }}) / 12) as int)
{%- endmacro %}


{#- One row per day, column date_day, from start_date (inclusive) to end_date (exclusive). -#}
{% macro date_spine(start_date, end_date) -%}
    {{ return(adapter.dispatch('date_spine')(start_date, end_date)) }}
{%- endmacro %}
{% macro duckdb__date_spine(start_date, end_date) -%}
    select cast(range as date) as date_day
    from range(date '{{ start_date }}', date '{{ end_date }}', interval 1 day)
{%- endmacro %}
{% macro default__date_spine(start_date, end_date) -%}
    select explode(sequence(date '{{ start_date }}', date_sub(date '{{ end_date }}', 1),
                            interval 1 day)) as date_day
{%- endmacro %}


{#- ISO weekday, Monday = 1 ... Sunday = 7. -#}
{% macro iso_weekday(expr) -%}
    {{ return(adapter.dispatch('iso_weekday')(expr)) }}
{%- endmacro %}
{% macro duckdb__iso_weekday(expr) -%}
    isodow({{ expr }})
{%- endmacro %}
{% macro default__iso_weekday(expr) -%}
    extract(dayofweek_iso from {{ expr }})
{%- endmacro %}


{#- Replace every match of a regular expression (DuckDB replaces only the first by default). -#}
{% macro regexp_replace_all(expr, pattern, replacement) -%}
    {{ return(adapter.dispatch('regexp_replace_all')(expr, pattern, replacement)) }}
{%- endmacro %}
{% macro duckdb__regexp_replace_all(expr, pattern, replacement) -%}
    regexp_replace({{ expr }}, '{{ pattern }}', '{{ replacement }}', 'g')
{%- endmacro %}
{% macro default__regexp_replace_all(expr, pattern, replacement) -%}
    regexp_replace({{ expr }}, '{{ pattern }}', '{{ replacement }}')
{%- endmacro %}
