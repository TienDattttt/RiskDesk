# syntax=docker/dockerfile:1
FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1

ENV PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp/matplotlib \
    JUPYTER_RUNTIME_DIR=/tmp/jupyter \
    MPLBACKEND=Agg \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1
WORKDIR /app
COPY requirements-lock.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install --cache-dir=/root/.cache/pip --only-binary=:all: -r requirements-lock.txt \
    && python -m pip check
COPY e2e_fin_distress.ipynb ./
COPY data/raw/ ./data/raw/
USER 10001:10001
CMD ["jupyter", "execute", "--kernel_name=python3", "--timeout=1200", "/app/e2e_fin_distress.ipynb"]
