{# Generic test: the combination of columns is unique (like dbt_utils.unique_combination_of_columns, no package needed). #}
{% test unique_combination(model, columns) %}
select {{ columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}
