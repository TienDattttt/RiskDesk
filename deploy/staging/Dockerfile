# Reuse the installed runtime; never rebuild or replace the production image tag.
ARG RUNTIME_IMAGE=riskdesk-backend:1.0.0
FROM ${RUNTIME_IMAGE}
USER root
COPY backend/app/ /app/app/
COPY backend/alembic/ /app/alembic/
COPY backend/alembic.ini /app/alembic.ini
COPY deploy/staging/*.py /app/staging/
RUN mkdir -p /app/storage/mail && chown 10001:10001 /app/storage/mail
ENV PYTHONPATH=/app
USER 10001:10001
