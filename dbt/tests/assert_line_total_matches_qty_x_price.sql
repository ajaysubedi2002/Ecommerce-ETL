-- Every fact line must satisfy line_total = quantity * unit_price.
select line_key, quantity, unit_price, line_total
from {{ ref('fact_sales') }}
where abs(quantity * unit_price - line_total) > 0.001
