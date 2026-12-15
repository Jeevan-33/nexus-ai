# Development image only. Production images come in Phase 11.
FROM python:3.12.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 nexus
WORKDIR /srv/backend
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY --chown=nexus:nexus app ./app
COPY --chown=nexus:nexus migrations ./migrations
COPY --chown=nexus:nexus alembic.ini .
USER nexus
# Inside the container it listens on all interfaces; compose publishes to 127.0.0.1 only
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8010", "--reload"]
