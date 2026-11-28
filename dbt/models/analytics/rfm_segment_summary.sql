with s as (select * from {{ ref('rfm_segments') }}),
total as (select count(*) as customers, sum(monetary) as revenue from s)
select
    segment,
    count(*)                                        as customers,
    round(100.0 * count(*) / total.customers, 1)    as customer_share_pct,
    round(sum(monetary), 2)                         as revenue,
    round(100 * sum(monetary) / total.revenue, 1)   as revenue_share_pct,
    round(avg(recency_days), 0)                     as avg_recency_days,
    round(avg(frequency), 1)                        as avg_orders,
    round(avg(monetary), 2)                         as avg_monetary
from s cross join total
group by segment, total.customers, total.revenue
