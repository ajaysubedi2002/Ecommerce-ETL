-- Recency / Frequency / Monetary scoring (quintiles, 5 = best) and rule-based segments.
with snapshot as (
    select max(invoice_ts)::date + 1 as snapshot_date from {{ ref('fact_sales') }}
),
base as (
    select f.customer_key,
           (select snapshot_date from snapshot) - max(f.invoice_ts)::date as recency_days,
           count(distinct f.invoice_no)                                   as frequency,
           sum(f.line_total)                                              as monetary
    from {{ ref('fact_sales') }} f
    group by f.customer_key
),
scored as (
    select *,
           ntile(5) over (order by recency_days desc) as r_score,
           ntile(5) over (order by frequency)         as f_score,
           ntile(5) over (order by monetary)          as m_score
    from base
)
select
    customer_key,
    recency_days,
    frequency,
    round(monetary, 2)                          as monetary,
    r_score,
    f_score,
    m_score,
    r_score::text || f_score::text || m_score::text as rfm_code,
    case
        when r_score >= 4 and f_score >= 4 then 'Champions'
        when r_score >= 3 and f_score >= 3 then 'Loyal Customers'
        when r_score >= 4 and f_score <= 2 then 'New & Promising'
        when r_score <= 2 and f_score >= 3 then 'At Risk'
        when r_score <= 2 and f_score <= 2 then 'Hibernating'
        else 'Needs Attention'
    end                                         as segment
from scored
