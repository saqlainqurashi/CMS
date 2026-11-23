FROM python:3.12-slim
WORKDIR /service
COPY pyproject.toml requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
RUN useradd --uid 10001 --create-home communication
USER communication
EXPOSE 8003
CMD ["uvicorn", "app.main:factory", "--factory", "--host", "0.0.0.0", "--port", "8003", "--no-access-log"]
