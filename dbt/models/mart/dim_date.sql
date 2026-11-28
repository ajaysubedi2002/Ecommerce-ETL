with bounds as (
    select min(invoice_ts)::date as d0, max(invoice_ts)::date as d1
    from (
        select invoice_ts from {{ source('staging', 'sales') }}
        union all
        select invoice_ts from {{ source('staging', 'returns') }}
    ) t
)
select
    to_char(d, 'YYYYMMDD')::int                as date_key,
    d::date                                    as date,
    extract(year from d)::int                  as year,
    extract(quarter from d)::int               as quarter,
    extract(month from d)::int                 as month,
    to_char(d, 'Mon')                          as month_name,
    date_trunc('month', d)::date               as month_start,
    extract(isodow from d)::int                as day_of_week,
    to_char(d, 'Dy')                           as day_name,
    extract(isodow from d) in (6, 7)           as is_weekend
from bounds, generate_series(d0, d1, interval '1 day') as d
