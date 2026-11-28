FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src:/app/app

WORKDIR /app

# psycopg[binary] ships its own libpq, so no compiler or system packages are needed
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY pyproject.toml README.md ./
COPY src ./src
COPY sql ./sql
COPY dbt ./dbt
COPY app ./app
COPY .streamlit ./.streamlit
COPY data/sample ./data/sample

# run as a non-root user; dbt needs write access to target/ and logs/
RUN groupadd -r app && useradd -r -g app -d /app app \
    && mkdir -p /app/logs /app/dbt/target /app/data/raw \
    && chown -R app:app /app
USER app

# default: one pipeline run (compose overrides this for the dashboard service)
CMD ["python", "-m", "ecommerce_pipeline", "run", "--triggered-by", "docker"]
