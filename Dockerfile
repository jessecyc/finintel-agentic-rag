# syntax=docker/dockerfile:1
# FinIntel API / UI image (CPU-only). Python 3.13 matches the locally verified environment.
FROM python:3.13-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m venv /opt/venv && /opt/venv/bin/pip install ".[ml,llm]"

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH" \
    FININTEL_DATA_DIR=/app/data FININTEL_MODEL_CACHE_DIR=/app/data/models HF_HUB_DISABLE_TELEMETRY=1
COPY --from=build /opt/venv /opt/venv
RUN useradd --create-home --uid 10001 finintel && mkdir -p /app/data && chown -R finintel /app
WORKDIR /app
COPY --chown=finintel evaluations ./evaluations
USER finintel
EXPOSE 8000 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=4).status == 200 else 1)"
CMD ["finintel", "serve", "--host", "0.0.0.0", "--port", "8000"]
