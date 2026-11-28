with s as (
    select date_trunc('month', invoice_ts)::date as month_start,
           sum(line_total)                       as gross_revenue,
           count(distinct invoice_no)            as orders,
           count(distinct customer_key)          as customers,
           sum(quantity)                         as units_sold
    from {{ ref('fact_sales') }}
    group by 1
),
r as (
    select date_trunc('month', invoice_ts)::date as month_start, sum(line_total) as returns_value
    from {{ ref('fact_returns') }}
    group by 1
),
first_orders as (
    select customer_key, date_trunc('month', min(invoice_ts))::date as month_start
    from {{ ref('fact_sales') }}
    group by 1
),
new_customers as (
    select month_start, count(*) as new_customers from first_orders group by 1
),
bounds as (select max(invoice_ts)::date as last_day from {{ ref('fact_sales') }})
select
    s.month_start,
    to_char(s.month_start, 'Mon YYYY')                                  as month_label,
    s.gross_revenue,
    coalesce(r.returns_value, 0)                                        as returns_value,
    s.gross_revenue - coalesce(r.returns_value, 0)                      as net_revenue,
    s.orders,
    s.customers,
    coalesce(n.new_customers, 0)                                        as new_customers,
    s.units_sold,
    round(s.gross_revenue / nullif(s.orders, 0), 2)                     as avg_order_value,
    s.month_start = date_trunc('month', b.last_day)::date
        and b.last_day < (s.month_start + interval '1 month' - interval '1 day')::date
                                                                        as is_partial_month
from s
left join r using (month_start)
left join new_customers n using (month_start)
cross join bounds b
