with sales as (
    select stock_code,
           mode() within group (order by description) as description,
           avg(unit_price)                            as avg_unit_price,
           min(invoice_ts)::date                      as first_sold_date,
           max(invoice_ts)::date                      as last_sold_date
    from {{ source('staging', 'sales') }}
    group by stock_code
),
returns_only as (
    select stock_code, mode() within group (order by description) as description
    from {{ source('staging', 'returns') }}
    where stock_code not in (select stock_code from sales)
    group by stock_code
)
select stock_code, description, round(avg_unit_price, 3) as avg_unit_price,
       first_sold_date, last_sold_date
from sales
union all
select stock_code, description, null, null, null
from returns_only
