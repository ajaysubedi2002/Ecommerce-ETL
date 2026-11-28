with s as (
    select sum(line_total)               as gross_revenue,
           count(distinct invoice_no)    as orders,
           count(distinct customer_key)  as customers,
           count(distinct stock_code)    as products,
           sum(quantity)                 as units_sold,
           min(invoice_ts)::date         as first_date,
           max(invoice_ts)::date         as last_date
    from {{ ref('fact_sales') }}
),
r as (
    select coalesce(sum(line_total), 0)  as returns_value,
           count(distinct invoice_no)    as return_orders
    from {{ ref('fact_returns') }}
)
select
    s.gross_revenue,
    r.returns_value,
    s.gross_revenue - r.returns_value                              as net_revenue,
    s.orders,
    r.return_orders,
    s.customers,
    s.products,
    s.units_sold,
    round(s.gross_revenue / nullif(s.orders, 0), 2)                as avg_order_value,
    round(100 * r.returns_value / nullif(s.gross_revenue, 0), 2)   as return_rate_pct,
    s.first_date,
    s.last_date
from s cross join r
