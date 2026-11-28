-- Share of each first-purchase-month cohort that buys again N months later.
with orders as (
    select distinct customer_key, date_trunc('month', invoice_ts)::date as order_month
    from {{ ref('fact_sales') }}
),
cohorts as (
    select customer_key, min(order_month) as cohort_month from orders group by 1
),
activity as (
    select c.cohort_month,
           ((extract(year from o.order_month) - extract(year from c.cohort_month)) * 12
             + extract(month from o.order_month) - extract(month from c.cohort_month))::int as month_number,
           o.customer_key
    from orders o join cohorts c using (customer_key)
),
sizes as (select cohort_month, count(*) as cohort_size from cohorts group by 1)
select
    a.cohort_month,
    a.month_number,
    count(distinct a.customer_key)                                   as active_customers,
    s.cohort_size,
    round(100.0 * count(distinct a.customer_key) / s.cohort_size, 1) as retention_pct
from activity a
join sizes s using (cohort_month)
group by a.cohort_month, a.month_number, s.cohort_size
