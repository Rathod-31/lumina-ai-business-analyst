# AI-Powered Business Analyst

A multi-agent system that turns plain-English business questions into safe SQL,
document-grounded (RAG) context, analytics, charts, and multi-format reports.
Runs fully local via Ollama with cloud LLM fallbacks (Groq, Gemini).

> Built phase-by-phase against `PROJECT_ROADMAP.md`. Golden rule: **small step → run its test → only advance on green.**

## Status

| Phase | Scope | State |
|------:|-------|-------|
| 0 | Scaffolding & environment | ✅ in progress |
| 1 | Infra + DB schema + sample data + base classes | ⬜ |
| 2 | LLM manager + fallback + router + cache | ⬜ |
| 3 | RAG system (local) | ⬜ |
| 4 | Database layer + SQL safety + semantic layer | ⬜ |
| 5 | Tools + MCP + agents + LangGraph + memory + eval | ⬜ |
| 6 | FastAPI backend + security + Celery + metrics | ⬜ |
| 7 | Reports + visualization | ⬜ |
| 8 | Frontend (Streamlit) | ⬜ |
| 9 | DevOps + CI/CD + testing + E2E | ⬜ |

## Tech stack

LangGraph · Groq / Gemini / Ollama · Qdrant + ChromaDB + FAISS · PostgreSQL / MySQL / SQLite ·
FastAPI · Celery + Redis · Prometheus + Grafana · Streamlit · MCP.

## Project layout

```
ai-business-analyst/
├── agents/            # Planner, SQL, RAG, Analytics, Viz, Report agents
├── graph/             # LangGraph state, conditions, main graph, subgraphs
├── rag/               # loaders, chunking, embeddings, vectorstores, retrieval, evaluation, pipeline
├── database/          # connectors, schema registry, SQL safety, semantic layer
├── llm/               # LLM clients, fallback manager, router, cache
├── memory/            # short-term + long-term memory
├── tools/             # sql/rag/calculator/web/file tools + MCP server
├── api/               # FastAPI app (routes, middleware, schemas)
├── reports/           # PDF/HTML/JSON/MD/email generators
├── visualization/     # chart config + types
├── tasks/             # Celery tasks
├── monitoring/        # health checks, metrics
├── frontend/          # Streamlit app (pages, components)
├── tests/             # unit, integration, agent_tests, load_tests
├── docker/            # Dockerfiles
├── config/            # settings, logging, prompts (+ versioning)
├── migrations/        # Alembic
└── sample_data/       # generated sample data + docs
```

## Getting started (Windows / PowerShell)

```powershell
cd C:\temp\ai-business-analyst

# 1. Create & activate a virtual environment (Python 3.11 recommended)
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install Phase 0 dependencies (install per-phase, not all at once)
pip install -r requirements.txt

# 3. Create your local env file
copy .env.example .env      # then edit values

# 4. Smoke test the config
python -c "from config.settings import settings; print(settings.APP_NAME)"
python -c "from config.logging_config import get_logger; get_logger().info('ok')"
```

> Note: activate the environments and install dependencies **per phase** as you
> progress through the roadmap. Later phases require Docker (Postgres, Redis,
> Qdrant, ChromaDB, Ollama, Prometheus, Grafana, Nginx).

## Configuration

All configuration is environment-driven. Copy `.env.example` to `.env` and fill
in real values. Settings are validated and exposed via `config/settings.py`
(`from config.settings import settings`). Prompts are versioned under
`config/prompts/templates/<name>/v<N>.txt` and loaded through
`config/prompts/registry.py`.

## Ground rules

1. One feature = working + tested before the next.
2. Sample data only.
3. Exact folder structure per roadmap.
4. Warn before the UI phase.

## License

Internal / educational project.
