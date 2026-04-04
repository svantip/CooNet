FROM python:3.12-slim

RUN useradd --create-home --uid 1000 appuser

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev curl && \
    rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
COPY mcp-server/ /tmp/mcp-server
RUN pip install --no-cache-dir /tmp/mcp-server -r requirements.txt && \
    python -m spacy download hr_core_news_lg && \
    rm -rf /tmp/mcp-server

COPY --chown=appuser:appuser backend/ .

USER appuser

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/api/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
