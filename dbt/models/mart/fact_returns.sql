-- Cancelled invoice lines. quantity / line_total are positive amounts returned.
select
    line_key,
    invoice_no,
    to_char(invoice_ts, 'YYYYMMDD')::int  as date_key,
    invoice_ts,
    customer_key,
    stock_code,
    md5(country)                          as country_key,
    quantity,
    unit_price,
    line_total
from {{ source('staging', 'returns') }}
