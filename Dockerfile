FROM caddy:2-alpine AS caddy-bin

FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Taipei \
    CLOUD_DATA_DIR=/data \
    UV_NO_CACHE=1 \
    UV_PYTHON_PREFERENCE=only-system \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY --from=caddy-bin /usr/bin/caddy /usr/bin/caddy
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY scripts ./scripts
COPY deploy ./deploy

RUN pip install --no-cache-dir "uv==0.13.7" \
    && uv sync --frozen --no-dev --no-editable --no-python-downloads \
    && uv pip install --python /opt/venv/bin/python --no-cache "gunicorn==23.0.0"

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8080'); urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz/', timeout=4)"

CMD ["python", "/app/scripts/cloud_entrypoint.py"]
