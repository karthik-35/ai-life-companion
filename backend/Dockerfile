FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/requirements.lock ./
COPY backend/app ./app
RUN pip install -r requirements.lock && pip install --no-deps .
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
RUN useradd --create-home --uid 10001 alc
USER alc
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]

FROM base AS test
USER root
COPY backend/requirements-dev.lock ./
RUN pip install -r requirements-dev.lock
COPY backend/tests ./tests
ENV PYTEST_ADDOPTS="-p no:cacheprovider"
USER alc
CMD ["pytest", "-v"]
