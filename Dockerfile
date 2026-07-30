FROM python:3.11-slim
LABEL maintainer="Lumina AI Team"
LABEL version="1.0.0"
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    git \
    libgomp1 \
    libffi-dev \
    libssl-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt
RUN python -c "\
from sentence_transformers import SentenceTransformer; \
print('[model] Downloading all-MiniLM-L6-v2...'); \
SentenceTransformer('all-MiniLM-L6-v2'); \
print('[model] Done')"
RUN python -c "\
from sentence_transformers import CrossEncoder; \
print('[model] Downloading CrossEncoder...'); \
CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2'); \
print('[model] Done')"
COPY analytics/   ./analytics/
COPY agents/      ./agents/
COPY api/         ./api/
COPY config/      ./config/
COPY database/    ./database/
COPY frontend/    ./frontend/
COPY graph/       ./graph/
COPY llm/         ./llm/
COPY monitoring/  ./monitoring/
COPY rag/         ./rag/
COPY reports/     ./reports/
COPY sample_data/ ./sample_data/
COPY scripts/     ./scripts/
COPY alembic.ini  .
COPY .env         .
RUN mkdir -p \
    /app/storage/chromadb \
    /app/storage/documents \
    /app/storage/reports \
    /app/storage/logs && \
    chmod -R 755 /app/storage
EXPOSE 8000
HEALTHCHECK \
    --interval=30s \
    --timeout=10s \
    --start-period=120s \
    --retries=5 \
    CMD curl -f http://localhost:8000/health || exit 1
CMD ["uvicorn", "api.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--log-level", "info"]
