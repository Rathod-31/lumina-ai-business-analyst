<div align="center">

# 🌟 Lumina AI — Enterprise Business Analyst

### *Your Senior AI Analyst is Ready to Reason*

**A production-grade Multi-Agent AI platform that transforms plain English into SQL queries, RAG-powered insights, and executive-ready reports in seconds.**

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.104-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agents-FF6F00?style=for-the-badge&logo=langchain&logoColor=white)](https://langchain-ai.github.io/langgraph/)
[![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)](LICENSE)

[🚀 Quick Start](#-quick-start) • [✨ Features](#-features) • [🏗️ Architecture](#️-architecture) • [🛠️ Tech Stack](#️-tech-stack) • [📸 Screenshots](#-screenshots)

</div>

---

## 🎯 What is Lumina AI?

**Lumina AI Business Analyst** is an enterprise-grade multi-agent platform that acts as your senior data analyst — 24/7. Ask business questions in plain English and get:

- 📊 **Executable SQL** with safety validation & citations
- 📄 **Document intelligence** via 12-stage RAG pipeline
- 🎯 **3-tier Decision Intelligence** recommendations
- 📈 **Predictive analytics** (forecasting, anomaly detection, churn)
- 📑 **Multi-format reports** (PDF, PPTX, HTML, JSON)

Built with production discipline: containerized deployment, health checks, observability, and 5-tier LLM fallback for maximum reliability.

---

## ✨ Features

### 🤖 8-Agent Orchestrator (LangGraph)
Intelligent workflow with specialized agents:
- **🧭 Planner Agent** — Query intent resolution & routing
- **🗄️ SQL Agent** — Text-to-SQL with safety validation
- **📚 RAG Agent** — Document retrieval & context grounding
- **📊 Analytics Agent** — Statistical computation & metrics
- **🔮 Forecasting Agent** — Time-series predictions
- **🎯 Decision Agent** — 3-tier recommendation engine
- **📈 Visualization Agent** — Chart generation
- **📝 Report Agent** — Multi-format document generation

### 🧠 Advanced RAG Pipeline (12 Stages)
Enterprise-grade retrieval augmented generation:
```
Query → Preprocessing → Embedding → Hybrid Search (BM25 + Vector)
     → RRF Fusion → CrossEncoder Rerank → Context Building
     → Guardrails → Citation → Answer Generation
```

### 🔄 5-Tier LLM Fallback Chain
Never fails — automatic failover:
```
Groq (Fast) → Gemini (Balanced) → Ollama Local (Private) → Cache → Graceful degradation
```

### 🎨 Modern Frontend
- Glassmorphism dark mode UI
- Real-time chat interface
- Interactive dashboards
- Executive console with system architecture visualization

### 🔒 Production-Ready
- ✅ JWT authentication with bcrypt hashing
- ✅ SQL injection prevention (parameterized queries + AST validation)
- ✅ PII detection & redaction
- ✅ Row-level security (RLS)
- ✅ Rate limiting & token budgets
- ✅ Prometheus metrics & LangSmith tracing
- ✅ Health checks on all services

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      🌐 Nginx (Port 80)                     │
│                    Reverse Proxy + Static                    │
└───────────────────────────┬─────────────────────────────────┘
                            │
┌───────────────────────────┴─────────────────────────────────┐
│                   ⚡ FastAPI Backend (79 Routes)             │
│                                                              │
│  ┌────────────┐  ┌────────────┐  ┌──────────────────────┐  │
│  │   Auth     │  │   Chat     │  │  Analytics & Reports │  │
│  └────────────┘  └────────────┘  └──────────────────────┘  │
│                                                              │
│  ┌──────────────────────────────────────────────────────┐  │
│  │        🕸️  LangGraph Orchestrator (8 Agents)          │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                              │
│  ┌────────────┐  ┌────────────┐  ┌──────────────────────┐  │
│  │ 🧠 LLM    │  │  📚 RAG    │  │  🗄️  Database Layer  │  │
│  │  Manager   │  │  Pipeline  │  │  (SQL + Vector DB)   │  │
│  └────────────┘  └────────────┘  └──────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
         │                 │                    │
    ┌────┴────┐      ┌─────┴─────┐       ┌─────┴─────┐
    │  Groq   │      │ ChromaDB  │       │  SQLite   │
    │ Gemini  │      │  Vector   │       │  System   │
    │ Ollama  │      │  Store    │       │    DB     │
    └─────────┘      └───────────┘       └───────────┘
```

---

## 🛠️ Tech Stack

### Backend
| Category | Technology |
|----------|-----------|
| **Language** | Python 3.11 |
| **Framework** | FastAPI (79 REST endpoints) |
| **Orchestration** | LangGraph (8-agent workflow) |
| **LLM Providers** | Groq, Google Gemini, Ollama |
| **Vector DB** | ChromaDB |
| **Database** | SQLite (System), Multi-DB support (PostgreSQL, MySQL) |
| **Auth** | JWT + bcrypt |
| **Task Queue** | Celery + Redis |

### AI / ML
| Category | Technology |
|----------|-----------|
| **Embeddings** | sentence-transformers |
| **Reranking** | CrossEncoder |
| **Retrieval** | Hybrid (BM25 + Vector + RRF) |
| **Forecasting** | ARIMA, Prophet, LSTM, XGBoost, Ensemble |
| **Analytics** | Anomaly detection, Churn prediction, RFM analysis, Causal inference |

### Frontend
| Category | Technology |
|----------|-----------|
| **UI** | Vanilla JS, HTML5, CSS3 |
| **Design** | Glassmorphism, Dark Mode |
| **Charts** | Chart.js, Custom visualizations |

### DevOps & Observability
| Category | Technology |
|----------|-----------|
| **Container** | Docker + Docker Compose |
| **Reverse Proxy** | Nginx |
| **Metrics** | Prometheus |
| **Tracing** | LangSmith |
| **CI/CD** | GitHub Actions |

---

## 🚀 Quick Start

### Prerequisites
- Docker Desktop installed
- 8 GB RAM minimum (16 GB recommended)
- 10 GB free disk space

### One-Command Setup

```bash
# 1. Clone the repository
git clone https://github.com/Rathod-31/lumina-ai-business-analyst.git
cd lumina-ai-business-analyst

# 2. Configure environment
cp .env.example .env
# Edit .env with your API keys (Groq, Gemini, etc.)

# 3. Start everything with Docker
docker-compose up -d

# 4. Wait 40 seconds, then open browser
# → http://localhost
```

**That's it!** All 8 agents, RAG pipeline, and databases are running. ✅

### Daily Usage

```bash
# Start
docker-compose up -d

# Check status
docker-compose ps

# View logs
docker-compose logs --tail 50 backend

# Stop
docker-compose down
```

---

## 📁 Project Structure

```
lumina-ai-business-analyst/
├── 🤖 agents/            # 8 specialized AI agents
├── 🕸️  graph/             # LangGraph orchestrator & state
├── 🧠 llm/               # LLM clients (Groq, Gemini, Ollama)
├── 📚 rag/               # 12-stage RAG pipeline
│   ├── chunking/         # Smart chunking strategies
│   ├── embeddings/       # Sentence transformers
│   ├── retrieval/        # Hybrid retrieval + reranking
│   └── pipeline/         # Enterprise pipeline
├── 🗄️  database/          # Multi-DB connectors + SQL safety
├── 📊 analytics/         # Forecasting, anomaly, churn, causal
├── 🔒 governance/        # PII, RLS, lineage
├── 🌐 api/               # FastAPI routes (79 endpoints)
├── 🎨 frontend/          # Glassmorphism UI
├── 📈 monitoring/        # Metrics & cost tracking
├── 📑 reports/           # PDF/PPTX generators
├── 🐳 docker-compose.yml # Container orchestration
└── 📦 Dockerfile         # Multi-stage Python 3.11 build
```

---

## 📸 Screenshots

> Add your screenshots here after taking them:

<!--
### Landing Page
![Landing](docs/screenshots/landing.png)

### AI Chat Interface
![Chat](docs/screenshots/chat.png)

### Executive Console
![Console](docs/screenshots/console.png)

### Analytics Dashboard
![Dashboard](docs/screenshots/dashboard.png)
-->

---

## 🎯 Use Cases

### 💼 For Business Analysts
- Ask: *"What was Q3 revenue by region?"* → Get SQL + visualization + insights
- Ask: *"Which customers are at churn risk?"* → Get predictive analysis + recommendations

### 📊 For Data Teams
- Natural language → Safe SQL queries with citations
- Multi-source retrieval (SQL + documents + APIs)
- Automated report generation (PDF, PPTX, HTML)

### 🏢 For Executives
- 3-tier Decision Intelligence (Urgent / This Week / This Month)
- Executive-ready visualizations
- Voice-enabled queries

---

## 🔧 Configuration

Copy `.env.example` to `.env` and configure:

```env
# LLM Providers (at least one required)
GROQ_API_KEY=gsk_...
GEMINI_API_KEY=AIza...
OLLAMA_HOST=http://localhost:11434  # Optional for local

# Observability (optional)
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT=lumina-ai

# Security
JWT_SECRET=your-secret-key-here
```

---

## 📊 System Highlights

| Metric | Value |
|--------|-------|
| 🎯 API Routes | **79** REST endpoints |
| 🤖 AI Agents | **8** specialized agents |
| 📚 RAG Stages | **12-stage** pipeline |
| 🔄 LLM Fallback | **5-tier** chain |
| 🐳 Docker Services | **2** (backend + nginx) |
| ⚡ Response Time | **~1-4s** for simple queries |
| 🛡️ Security Layers | **7** (JWT, RLS, PII, AST, etc.) |

---

## 🧪 Testing

```bash
# Run all tests
pytest tests/

# Run specific test suites
pytest tests/unit/           # Unit tests
pytest tests/integration/    # Integration tests
pytest tests/agent_tests/    # Agent behavior tests

# Load testing
locust -f tests/load_tests/locustfile.py
```

---

## 🗺️ Roadmap

- [x] Multi-agent orchestration with LangGraph
- [x] 12-stage RAG pipeline with reranking
- [x] Docker containerization
- [x] Multi-DB support (SQLite, PostgreSQL, MySQL)
- [x] 5-tier LLM fallback chain
- [x] Advanced analytics (forecasting, churn, anomaly)
- [ ] Kubernetes deployment
- [ ] Real-time collaboration
- [ ] Voice interface enhancement
- [ ] Custom agent marketplace

---

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📜 License

MIT License — feel free to use for learning, portfolio, or projects!

---

## 👨‍💻 About the Developer

**Bharath Rathod** — AI/ML Engineer passionate about building production-grade AI systems

- 🐙 GitHub: [@Rathod-31](https://github.com/Rathod-31)
- 📧 Email: bharathrathod0701@gmail.com

---

## ⭐ Show Your Support

If this project helped you or inspired you, please give it a ⭐ on GitHub!

**Built with ❤️ and lots of ☕**

---

<div align="center">

### 🌟 Star this repo to support the project! 🌟

**[⬆ Back to Top](#-lumina-ai--enterprise-business-analyst)**

</div>

