# syntax=docker/dockerfile:1
# Seed-admin service. Build context is the repository root (it also bundles the policy service's loader), see compose.yml.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# Layout mirrors the repo so seed code that resolves ../services/... keeps working.
WORKDIR /srv/data_seed
COPY data_seed/pyproject.toml ./
COPY data_seed/seed ./seed
COPY data_seed/migrations ./migrations
COPY data_seed/alembic.ini ./
RUN pip install -e ".[admin]"
# Policy fixtures run through the owning service's code, in its own virtualenv (see seed/policies.py).
COPY services/policy-strategy-service/requirements.lock /srv/services/policy-strategy-service/requirements.lock
COPY services/policy-strategy-service/app /srv/services/policy-strategy-service/app
RUN python -m venv /srv/services/policy-strategy-service/.venv \
 && /srv/services/policy-strategy-service/.venv/bin/pip install --no-deps -r /srv/services/policy-strategy-service/requirements.lock
# Delinquency sync and collections case creation run through those services' own code and settings, each in its own virtualenv.
COPY services/delinquency-service/requirements.lock /srv/services/delinquency-service/requirements.lock
COPY services/delinquency-service/app /srv/services/delinquency-service/app
COPY services/collections-service/requirements.lock /srv/services/collections-service/requirements.lock
COPY services/collections-service/app /srv/services/collections-service/app
RUN for svc in delinquency-service collections-service; do \
      python -m venv /srv/services/$svc/.venv \
      && /srv/services/$svc/.venv/bin/pip install --no-deps -r /srv/services/$svc/requirements.lock; \
    done
RUN useradd --system --uid 10001 --create-home service \
 && mkdir -p data reports && chown -R service /srv/data_seed/data /srv/data_seed/reports
USER service
EXPOSE 8005
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8005/health', timeout=2)"
CMD ["uvicorn", "seed.admin.app:app", "--host", "0.0.0.0", "--port", "8005", "--no-server-header"]
