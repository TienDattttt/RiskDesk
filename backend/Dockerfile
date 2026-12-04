# syntax=docker/dockerfile:1
FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

FROM base AS wheels
COPY backend/pyproject.toml backend/README.md backend/constraints-runtime.txt ./
COPY backend/app/ ./app/
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip wheel --only-binary=:all: --constraint constraints-runtime.txt --wheel-dir=/wheels '.[data]'

FROM base AS application
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl; \
    curl --fail --silent --show-error --location \
        https://packages.microsoft.com/config/debian/12/packages-microsoft-prod.deb \
        --output /tmp/packages-microsoft-prod.deb; \
    dpkg -i /tmp/packages-microsoft-prod.deb; \
    rm /tmp/packages-microsoft-prod.deb; \
    apt-get update; \
    ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 libgomp1; \
    apt-get purge -y --auto-remove curl; \
    rm -rf /var/lib/apt/lists/*; \
    groupadd --gid 10001 app; \
    useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app; \
    mkdir -p /model-artifacts /app/storage/reports /app/storage/beat /app/.cache/matplotlib; \
    chown app:app /model-artifacts /app/storage/reports /app/storage/beat /app/.cache/matplotlib

RUN --mount=type=bind,from=wheels,source=/wheels,target=/wheels \
    python -m pip install --no-index --find-links=/wheels --no-cache-dir 'financial-distress-backend[data]'

COPY backend/alembic.ini ./
COPY backend/alembic/ ./alembic/
COPY backend/scripts/ ./scripts/

ENV MPLCONFIGDIR=/app/.cache/matplotlib
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]

FROM application AS tracking
USER root
COPY backend/constraints-tracking.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install --constraint constraints-tracking.txt "financial-distress-backend[mlflow]" \
    && mkdir -p /mlflow && chown app:app /mlflow
USER 10001:10001

FROM application AS runtime
COPY release/runtime/ ./release/runtime/
COPY release/bankruptcy/ ./release/bankruptcy/
COPY data/raw/a86d37d960c74890d39299d3e400802f832cc789/data/ ./data/raw/a86d37d960c74890d39299d3e400802f832cc789/data/

FROM wheels AS test-wheels
COPY backend/constraints-test.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip wheel --only-binary=:all: --constraint constraints-runtime.txt \
        --constraint constraints-test.txt --wheel-dir=/wheels '.[test]'

FROM runtime AS test
USER root
RUN --network=none --mount=type=bind,from=test-wheels,source=/wheels,target=/wheels \
    python -m pip install --no-index --find-links=/wheels --no-cache-dir 'financial-distress-backend[test]' \
    && python -m pip check
ENV PIP_NO_INDEX=1
USER 10001:10001
