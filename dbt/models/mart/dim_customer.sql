-- customer_key is a salted SHA-256 hash: no raw customer IDs leave staging.
with buyers as (
    select customer_key,
           mode() within group (order by country) as primary_country,
           min(invoice_ts)::date                  as first_purchase_date,
           max(invoice_ts)::date                  as last_purchase_date,
           count(distinct invoice_no)             as total_orders,
           sum(line_total)                        as total_revenue
    from {{ source('staging', 'sales') }}
    group by customer_key
),
returners as (
    select customer_key,
           mode() within group (order by country) as primary_country,
           count(distinct invoice_no)             as return_orders,
           sum(line_total)                        as returns_value
    from {{ source('staging', 'returns') }}
    group by customer_key
),
all_customers as (
    select customer_key from buyers
    union
    select customer_key from returners
)
select
    c.customer_key,
    coalesce(b.primary_country, r.primary_country)           as primary_country,
    b.first_purchase_date,
    b.last_purchase_date,
    coalesce(b.total_orders, 0)                              as total_orders,
    round(coalesce(b.total_revenue, 0), 2)                   as total_revenue,
    round(b.total_revenue / nullif(b.total_orders, 0), 2)    as avg_order_value,
    coalesce(r.return_orders, 0)                             as return_orders,
    round(coalesce(r.returns_value, 0), 2)                   as returns_value
from all_customers c
left join buyers b using (customer_key)
left join returners r using (customer_key)
