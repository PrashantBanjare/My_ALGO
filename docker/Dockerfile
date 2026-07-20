ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps (psycopg/asyncpg build needs none extra on slim for wheels, but keep gcc for safety)
RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (better layer caching)
COPY pyproject.toml ./
RUN pip install \
    "fastapi>=0.110" "uvicorn[standard]>=0.29" \
    "pydantic>=2.6" "pydantic-settings>=2.2" \
    "sqlalchemy[asyncio]>=2.0" "asyncpg>=0.29" "alembic>=1.13" \
    "redis>=5.0" "httpx>=0.27" "numpy>=1.26" "pandas>=2.2" "pyyaml>=6.0"

# App source
COPY . .

EXPOSE 8000

# Default: paper mode API + dashboard. Override CMD to run workers/migrations.
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]