-- By definition every customer is active in their first cohort month.
select cohort_month, retention_pct
from {{ ref('cohort_retention') }}
where month_number = 0 and retention_pct <> 100
