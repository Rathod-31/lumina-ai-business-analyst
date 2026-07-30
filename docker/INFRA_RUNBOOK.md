# Infrastructure Runbook (Phase 1)

Bring services up **one at a time** and verify each before starting the next
(golden rule). All commands run from the project root.

## 1. Start services individually

```bash
docker compose up -d postgres     && python scripts/health_check.py postgres
docker compose up -d redis        && python scripts/health_check.py redis
docker compose up -d qdrant       && python scripts/health_check.py qdrant
docker compose up -d chromadb     && python scripts/health_check.py chromadb
docker compose up -d ollama       && python scripts/health_check.py ollama
docker compose up -d prometheus   && python scripts/health_check.py prometheus
docker compose up -d grafana      && python scripts/health_check.py grafana
docker compose up -d nginx        && python scripts/health_check.py nginx
```

Check container health at any time:

```bash
docker compose ps        # STATUS column should show "healthy"
```

## 2. Pull Ollama models (step 1.3)

```bash
docker exec -it aba-ollama ollama pull llama3:8b
docker exec -it aba-ollama ollama pull bge-large      # embeddings (Phase 3.4)
docker exec -it aba-ollama ollama pull nomic-embed-text   # fallback embeddings
docker exec -it aba-ollama ollama list                # confirm models present
```

## 3. Service map

| Service | Port | Purpose |
|---|---|---|
| Postgres | 5432 | business + system tables |
| Redis | 6379 | cache + Celery broker |
| Qdrant | 6333/6334 | primary vector store |
| ChromaDB | 8000 | mirror vector store |
| Ollama | 11434 | local LLM + embeddings |
| Prometheus | 9090 | metrics scraping |
| Grafana | 3000 | dashboards (admin/admin) |
| Nginx | 80 | reverse proxy |

## 4. Full health check

```bash
python scripts/health_check.py          # all services, exits non-zero if any down
```

## Tear down

```bash
docker compose down          # keep volumes
docker compose down -v       # also drop data volumes
```
