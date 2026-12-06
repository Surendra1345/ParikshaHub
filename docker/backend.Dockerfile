# One image for the gateway, every backend service and migrations; Compose chooses the command.
FROM python:3.13-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app app
COPY backend/migrations migrations
COPY backend/alembic.ini backend/migrate.py ./

FROM base AS test
COPY backend/requirements-dev.txt backend/pyproject.toml ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY backend/tests tests
CMD ["sh", "-c", "ruff check . && pytest -q -p no:cacheprovider"]

FROM base AS runtime
RUN useradd --system app
USER app
