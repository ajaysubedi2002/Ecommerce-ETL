with s as (
    select country_key,
           sum(line_total)              as gross_revenue,
           count(distinct invoice_no)   as orders,
           count(distinct customer_key) as customers
    from {{ ref('fact_sales') }}
    group by 1
),
r as (
    select country_key, sum(line_total) as returns_value
    from {{ ref('fact_returns') }}
    group by 1
),
total as (select sum(gross_revenue) as t from s)
select
    c.country_name,
    c.is_domestic,
    s.gross_revenue,
    coalesce(r.returns_value, 0)                           as returns_value,
    s.orders,
    s.customers,
    round(s.gross_revenue / nullif(s.orders, 0), 2)        as avg_order_value,
    round(100 * s.gross_revenue / total.t, 2)              as revenue_share_pct
from s
join {{ ref('dim_country') }} c using (country_key)
left join r using (country_key)
cross join total
