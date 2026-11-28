select 'sales' as fact, line_key from {{ ref('fact_sales') }} where line_total <= 0 or quantity <= 0
union all
select 'returns', line_key from {{ ref('fact_returns') }} where line_total <= 0 or quantity <= 0
