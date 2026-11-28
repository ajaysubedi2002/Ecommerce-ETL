-- Guards the old bug where AOV divided revenue by line items instead of invoices.
with expected as (
    select round(sum(line_total) / count(distinct invoice_no), 2) as aov from {{ ref('fact_sales') }}
)
select k.avg_order_value, e.aov
from {{ ref('kpi_summary') }} k cross join expected e
where k.avg_order_value <> e.aov
