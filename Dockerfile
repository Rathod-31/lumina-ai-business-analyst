FROM python:3.11-slim
LABEL maintainer="Lumina AI Team"
LABEL version="1.0.0"
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    git \
    libgomp1 tesseract-ocr tesseract-ocr-eng \
    libffi-dev \
    libssl-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements/ ./requirements/
COPY requirements.txt .
# Match the tested Linux x86-64 CPU stack. Keep other architectures portable.
RUN if [ "$(uname -m)" = x86_64 ]; then \
      pip install --no-cache-dir --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.8.0+cpu && \
      pip install --no-cache-dir -c requirements/full-linux-cpu-py311.lock -r requirements.txt; \
    else pip install --no-cache-dir -r requirements.txt; fi && pip check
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
COPY governance/ ./governance/
COPY integrations/ ./integrations/
COPY memory/ ./memory/
COPY tools/ ./tools/
COPY visualization/ ./visualization/
COPY llm/         ./llm/
COPY monitoring/  ./monitoring/
COPY rag/         ./rag/
COPY reports/     ./reports/
COPY sample_data/ ./sample_data/
COPY scripts/     ./scripts/
COPY alembic.ini  .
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
