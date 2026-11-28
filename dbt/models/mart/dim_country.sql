with countries as (
    select country from {{ source('staging', 'sales') }}
    union
    select country from {{ source('staging', 'returns') }}
)
select
    md5(country)                     as country_key,
    country                          as country_name,
    country = 'United Kingdom'       as is_domestic
from countries
