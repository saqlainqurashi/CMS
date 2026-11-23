# syntax=docker/dockerfile:1
# Build context is the REPOSITORY ROOT (the service reuses the shared banking schema + financial rules from ./data_seed):
#   docker build -f services/banking-simulator-service/Dockerfile .
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /service
COPY data_seed /opt/data_seed
RUN pip install /opt/data_seed
COPY services/banking-simulator-service/pyproject.toml ./
RUN pip install "fastapi>=0.115" "uvicorn[standard]>=0.30" "sqlalchemy>=2.0" "psycopg[binary]>=3.2" "alembic>=1.13" "pydantic>=2.6" "pydantic-settings>=2.3" "pyjwt>=2.8" "httpx>=0.27" tzdata
COPY services/banking-simulator-service/app ./app
COPY services/banking-simulator-service/migrations ./migrations
COPY services/banking-simulator-service/alembic.ini ./
RUN useradd --system --uid 10003 --no-create-home service
USER service
EXPOSE 8006
HEALTHCHECK --interval=15s --timeout=3s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8006/health', timeout=2)"
CMD ["sh", "-c", "if [ \"${RUN_MIGRATIONS:-true}\" = true ]; then python -m alembic upgrade head; fi && exec uvicorn app.main:factory --factory --host 0.0.0.0 --port 8006 --no-server-header"]
