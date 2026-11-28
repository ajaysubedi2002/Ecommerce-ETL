with s as (
    select stock_code,
           sum(line_total)              as gross_revenue,
           sum(quantity)                as units_sold,
           count(distinct invoice_no)   as orders,
           count(distinct customer_key) as customers
    from {{ ref('fact_sales') }}
    group by 1
),
r as (
    select stock_code, sum(quantity) as units_returned, sum(line_total) as returns_value
    from {{ ref('fact_returns') }}
    group by 1
)
select
    p.stock_code,
    p.description,
    s.gross_revenue,
    s.units_sold,
    s.orders,
    s.customers,
    coalesce(r.units_returned, 0)                                          as units_returned,
    coalesce(r.returns_value, 0)                                           as returns_value,
    round(100.0 * coalesce(r.units_returned, 0) / nullif(s.units_sold, 0), 2) as return_rate_pct,
    rank() over (order by s.gross_revenue desc)                            as revenue_rank
from s
join {{ ref('dim_product') }} p using (stock_code)
left join r using (stock_code)
