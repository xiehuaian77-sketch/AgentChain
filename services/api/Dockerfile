FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

COPY pyproject.toml ./
RUN pip install --prefer-binary --retries 10 --timeout 60 \
    "fastapi>=0.115.0,<1.0.0" \
    "uvicorn[standard]>=0.32.0,<1.0.0" \
    "pydantic>=2.10.0,<3.0.0" \
    "pydantic-settings>=2.7.0,<3.0.0" \
    "sqlalchemy>=2.0.36,<2.1.0" \
    "alembic>=1.14.0,<2.0.0" \
    "psycopg[binary]>=3.2.3,<4.0.0" \
    "httpx>=0.28.0,<1.0.0" \
    "eth-account>=0.13.4,<1.0.0" \
    "eth-abi>=5.0.0,<7.0.0" \
    "eth-utils>=5.0.0,<7.0.0" \
    "pyjwt>=2.10.0,<3.0.0" \
    "langgraph>=0.3.0,<2.0.0"

COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser alembic ./alembic
COPY --chown=appuser:appuser app ./app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
