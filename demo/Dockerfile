FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements/test-linux-py311.lock /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && pip check
COPY agents/ agents/
COPY analytics/ analytics/
COPY api/ api/
COPY config/ config/
COPY database/ database/
COPY governance/ governance/
COPY graph/ graph/
COPY integrations/ integrations/
COPY llm/ llm/
COPY memory/ memory/
COPY monitoring/ monitoring/
COPY rag/ rag/
COPY reports/ reports/
COPY sample_data/generate.py sample_data/generate.py
COPY tools/ tools/
COPY visualization/ visualization/
COPY demo/ demo/
RUN useradd --create-home demo && chown demo /app
USER demo
EXPOSE 10000
CMD ["python", "-m", "uvicorn", "demo.app:app", "--host", "0.0.0.0", "--port", "10000", "--workers", "1", "--limit-concurrency", "24", "--no-access-log"]
