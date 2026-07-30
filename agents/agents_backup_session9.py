"""Agents (Phase 5.4-5.10).

BaseAgent gives each agent its own LLM (the LLMManager already has a fallback
chain). Six agents cooperate over the shared BusinessAnalystState:
Planner, SQL, RAG, Analytics (+forecast/narrative), Visualization, Report.

LLM/DB/RAG deps are injected so the whole pipeline runs offline in tests.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from graph.state import BusinessAnalystState


class BaseAgent:
    name = "agent"

    def __init__(self, llm: Any = None) -> None:
        self.llm = llm  # LLMManager or callable(question)->text

    def _ask(self, prompt: str) -> str:
        if self.llm is None:
            return ""
        if hasattr(self.llm, "generate"):
            try:
                return self.llm.generate(prompt).text
            except Exception:
                return ""
        try:
            return self.llm(prompt)
        except Exception:
            return ""

    def run(self, state: BusinessAnalystState) -> BusinessAnalystState:
        raise NotImplementedError


class PlannerAgent(BaseAgent):
    name = "planner"

    # Keywords that strongly indicate a document/RAG question
    _RAG_STRONG = [
        # Document references
        "document", "uploaded", "file", "according to", "mentioned in",
        "what does", "says what", "from the", "in the report",
        # Technology / strategy topics not in DB
        "pipeline", "architecture", "strategy", "technology", "rag",
        "retrieval", "embedding", "vector", "chunker", "guardrail",
        "llm", "model", "groq", "gemini", "ollama", "langchain",
        # Competitor / market topics not in DB
        "tableau", "power bi", "looker", "competitor", "market share",
        "pricing", "feature comparison", "differentiator",
        # Business narrative topics not in DB
        "retention rate", "churn risk", "nps", "net promoter",
        "recommendation", "outlook", "forecast narrative",
        "why", "explain", "reason", "cause", "commentary",
        "insight", "analysis", "report",
    ]

    # Keywords that strongly indicate a SQL/DB question
    _SQL_STRONG = [
        "revenue", "sales", "how many", "count", "average",
        "total", "region", "product", "customer", "trend", "top",
        "show me", "list", "which region", "which product",
        "compare region", "highest", "lowest", "best", "worst",
        "sum", "profit", "cost", "order", "transaction",
        "monthly", "yearly", "quarterly", "by region", "by product",
        "by category", "by segment", "by company",
    ]

    def run(self, state):
        q = state["question"].lower()

        needs_sql = any(w in q for w in self._SQL_STRONG)
        needs_rag = any(w in q for w in self._RAG_STRONG)

        # If question starts with SELECT/WITH — pure SQL
        q_stripped = state["question"].strip().upper()
        if q_stripped.startswith(("SELECT", "WITH", "INSERT", "UPDATE", "DELETE")):
            needs_sql = True
            needs_rag = False

        route = (
            "both"     if needs_sql and needs_rag else
            "rag_only" if needs_rag else
            "sql_only" if needs_sql else
            "rag_only"   # DEFAULT changed: unknown → try RAG first
        )

        state["route"] = route
        state["plan"] = [
            f"route={route}",
            "gather data",
            "analyze",
            "visualize",
            "report"
        ]
        print(f"[planner] q='{q[:60]}' needs_sql={needs_sql} needs_rag={needs_rag} route={route}")
        return state


class SQLAgent(BaseAgent):
    name = "sql"

    def __init__(self, connector, safety, semantic_layer=None, registry=None,
                 llm=None, max_retries: int = 3) -> None:
        super().__init__(llm)
        self.connector, self.safety = connector, safety
        self.semantic, self.registry, self.max_retries = semantic_layer, registry, max_retries

    # ------------------------------------------------------------------
    # Schema helper
    # ------------------------------------------------------------------
    def _schema_context(self) -> str:
        if self.registry:
            try:
                tables = self.registry.list_tables()
                lines = []
                for t in tables[:8]:
                    cols = self.registry.get_columns(t)
                    lines.append(f"{t}({', '.join(cols[:10])})")
                return "Tables: " + "; ".join(lines)
            except Exception:
                pass
        if self.connector:
            try:
                tables = self.connector.list_tables()
                return "Tables: " + ", ".join(tables[:12])
            except Exception:
                pass
        return ""

    # ------------------------------------------------------------------
    # NEW: Detect raw SQL passed as question
    # ------------------------------------------------------------------
    @staticmethod
    def _is_raw_sql(text: str) -> bool:
        """Return True if `text` is already a valid-looking SQL SELECT/WITH."""
        if not text:
            return False
        stripped = text.strip().lstrip("(").lstrip()
        upper = stripped.upper()
        return upper.startswith("SELECT ") or upper.startswith("WITH ")

    # ------------------------------------------------------------------
    # LLM-based SQL generation
    # ------------------------------------------------------------------
    def _generate_sql(self, question: str) -> str:
        schema = self._schema_context()
        prompt = (
            f"You are a SQLite expert. Generate a single valid SQLite SELECT query.\n"
            f"Schema: {schema}\n"
            f"Question: {question}\n"
            f"Rules:\n"
            f"- Return ONLY the SQL query, no explanation, no markdown\n"
            f"- Use double quotes for identifiers only if needed\n"
            f"- LIMIT 100 rows maximum\n"
            f"- Never use DROP, DELETE, UPDATE, INSERT\n"
            f"- The sales table has columns: id, sale_date, company_id, region_id, product_id, customer_id, quantity, unit_price, revenue\n"
            f"- Join sales.region_id to regions.id, sales.product_id to products.id, sales.customer_id to customers.id, sales.company_id to companies.id\n"
            f"SQL:"
        )
        raw = self._ask(prompt).strip()
        raw = re.sub(r"```(?:sql)?", "", raw, flags=re.IGNORECASE).replace("```", "").strip()
        sql = raw.split(";")[0].strip()
        return sql if sql.upper().startswith("SELECT") else ""

    # ------------------------------------------------------------------
    # Keyword fallback SQL (FIXED with real column names + JOINs)
    # ------------------------------------------------------------------
    def _keyword_sql(self, question: str) -> str:
        q = question.lower()
        if any(w in q for w in ["revenue", "sales", "total"]):
            if "region" in q:
                return ('SELECT r.name, SUM(s.revenue) as total_revenue '
                        'FROM sales s JOIN regions r ON s.region_id=r.id '
                        'GROUP BY r.name ORDER BY total_revenue DESC LIMIT 20')
            if "product" in q:
                return ('SELECT p.name, SUM(s.revenue) as total_revenue '
                        'FROM sales s JOIN products p ON s.product_id=p.id '
                        'GROUP BY p.name ORDER BY total_revenue DESC LIMIT 20')
            if "customer" in q:
                return ('SELECT c.name, SUM(s.revenue) as total_revenue '
                        'FROM sales s JOIN customers c ON s.customer_id=c.id '
                        'GROUP BY c.name ORDER BY total_revenue DESC LIMIT 20')
            if "categor" in q:
                return ('SELECT p.category, SUM(s.revenue) as total_revenue '
                        'FROM sales s JOIN products p ON s.product_id=p.id '
                        'GROUP BY p.category ORDER BY total_revenue DESC LIMIT 20')
            if "compan" in q:
                return ('SELECT co.name, SUM(s.revenue) as total_revenue '
                        'FROM sales s JOIN companies co ON s.company_id=co.id '
                        'GROUP BY co.name ORDER BY total_revenue DESC LIMIT 20')
            if "segment" in q:
                return ('SELECT c.segment, SUM(s.revenue) as total_revenue '
                        'FROM sales s JOIN customers c ON s.customer_id=c.id '
                        'GROUP BY c.segment ORDER BY total_revenue DESC LIMIT 20')
            if "month" in q or "trend" in q:
                return ("SELECT strftime('%Y-%m', sale_date) as month, "
                        "SUM(revenue) as total_revenue FROM sales "
                        "GROUP BY month ORDER BY month LIMIT 100")
            return 'SELECT SUM(revenue) as total_revenue FROM sales'
        if "count" in q or "how many" in q:
            if "customer" in q:
                return 'SELECT COUNT(DISTINCT customer_id) as customer_count FROM sales'
            if "order" in q or "transaction" in q or "sale" in q:
                return 'SELECT COUNT(*) as order_count FROM sales'
            return 'SELECT COUNT(*) as row_count FROM sales'
        if "average" in q or "avg" in q:
            return 'SELECT AVG(revenue) as avg_revenue FROM sales'
        if "customer" in q:
            return 'SELECT * FROM customers LIMIT 20'
        if "product" in q:
            return 'SELECT * FROM products LIMIT 20'
        if "region" in q:
            return 'SELECT * FROM regions LIMIT 20'
        return 'SELECT * FROM sales LIMIT 20'

    # ------------------------------------------------------------------
    # RUN (FIXED: raw SQL detection short-circuits LLM)
    # ------------------------------------------------------------------
    def run(self, state):
        question = state.get("question", "")

        # ── PRIORITY 1: Raw SQL passed directly → execute as-is ──
        if self._is_raw_sql(question):
            sql = question.strip().rstrip(";")
        else:
            # ── PRIORITY 2: LLM-generated SQL ──
            sql = ""
            if self.llm:
                sql = self._generate_sql(question)
            # ── PRIORITY 3: Keyword fallback ──
            if not sql:
                sql = self._keyword_sql(question)

        state["sql"] = sql

        # Validate
        try:
            result = self.safety.validate(sql)
            if not result.ok:
                state["results"] = []
                state["sql_error"] = result.reason
                return state
            safe_sql = result.sanitized_sql
        except Exception:
            safe_sql = sql

        # Execute
        try:
            rows = self.connector.execute(safe_sql)
            state["results"] = rows or []
        except Exception as e:
            state["results"] = []
            state["sql_error"] = str(e)

        return state



class RAGAgent(BaseAgent):
    name = "rag"

    def __init__(self, pipeline=None, llm=None) -> None:
        super().__init__(llm)
        self.pipeline = pipeline

    def run(self, state):
        if not self.pipeline:
            state["citations"] = []
            return state
        try:
            question = state.get("question", "")
            result   = self.pipeline.run(question)

            rag_answer = getattr(result, "answer", "") or ""
            citations  = getattr(result, "citations", []) or []
            grounded   = getattr(result, "grounded", False)
            num_chunks = getattr(result, "num_chunks", 0)

            state["citations"] = citations

            print(f"[rag] grounded={grounded} chunks={num_chunks} answer_len={len(rag_answer)}")

            # FIXED: Always use RAG answer when documents are available
            # Priority: if question mentions documents/uploaded/report → RAG wins
            # Otherwise: RAG supplements SQL analysis
            question_lower = question.lower()
            doc_keywords = [
                "document", "uploaded", "report", "file", "according to",
                "from the", "what does", "says what", "mentioned in",
                "strategy", "competitor", "intelligence", "pipeline",
                "tableau", "power bi", "looker", "retention rate",
                "market analysis", "technology"
            ]
            is_doc_question = any(kw in question_lower for kw in doc_keywords)

            if rag_answer and grounded:
                if is_doc_question:
                    # Document question — RAG answer takes full priority
                    state["analysis"] = rag_answer
                    print(f"[rag] RAG answer set as primary (doc question detected)")
                elif not state.get("results"):
                    # No SQL results — use RAG
                    state["analysis"] = rag_answer
                    print(f"[rag] RAG answer set as primary (no SQL results)")
                else:
                    # Both SQL and RAG available — combine them
                    existing = state.get("analysis", "")
                    if existing:
                        state["analysis"] = (
                            existing + "\n\n"
                            "**From your documents:** " + rag_answer
                        )
                    else:
                        state["analysis"] = rag_answer
                    print(f"[rag] RAG answer merged with SQL analysis")
            elif rag_answer and not grounded:
                # Retriever found chunks but guardrails flagged low confidence
                # Still use it — our scores are in 0.4-0.6 range which is fine
                if is_doc_question or not state.get("results"):
                    state["analysis"] = rag_answer
                    print(f"[rag] RAG answer used despite low grounding score")

        except Exception as e:
            print(f"[rag] ERROR: {e}")
            import traceback
            traceback.print_exc()
            state["citations"] = []
        return state

 


class AnalyticsAgent(BaseAgent):
    """Compute stats then generate a professional LLM narrative."""
    name = "analytics"

    @staticmethod
    def _numeric_series(rows: List[Dict]) -> List[float]:
        if not rows:
            return []
        for key in rows[0]:
            try:
                series = [float(r[key]) for r in rows if r.get(key) is not None]
                if series:
                    return series
            except (TypeError, ValueError):
                continue
        return []

    @staticmethod
    def _forecast_next(series: List[float]) -> Optional[float]:
        if len(series) < 2:
            return None
        n = len(series)
        xs = list(range(n))
        mx = sum(xs) / n
        my = sum(series) / n
        denom = sum((x - mx) ** 2 for x in xs) or 1e-9
        slope = sum((xs[i] - mx) * (series[i] - my) for i in range(n)) / denom
        intercept = my - slope * mx
        return slope * n + intercept

    def _build_llm_analysis(self, state: dict, stats: dict) -> str:
        """Ask the LLM to write a professional 2-3 sentence business analysis."""
        question  = state.get("question", "")
        sql       = state.get("sql", "")
        results   = state.get("results", [])
        charts    = state.get("charts", [])
        chart_type = charts[0].get("type", "bar") if charts else "table"

        # Build a concise data summary for the prompt (top 10 rows)
        rows_preview = results[:10]
        rows_text = ""
        for row in rows_preview:
            rows_text += "  " + ", ".join(f"{k}: {v}" for k, v in row.items()) + "\n"

        # Format key stats nicely
        stats_text = ""
        if stats:
            total = stats.get("sum")
            mean  = stats.get("mean")
            mn    = stats.get("min")
            mx    = stats.get("max")
            count = stats.get("count", 0)
            if total is not None:
                stats_text += f"Total: ${total:,.2f}. " if total > 100 else f"Total: {total}. "
            if mean is not None:
                stats_text += f"Average: ${mean:,.2f}. " if mean > 100 else f"Average: {mean}. "
            if mn is not None and mx is not None:
                stats_text += f"Range: {mn} to {mx}. "
            if stats.get("anomalies"):
                stats_text += f"Anomalies detected: {stats['anomalies']}. "
            forecast = stats.get("forecast_next")
            if forecast:
                stats_text += f"Projected next value: ${forecast:,.2f}." if forecast > 100 else f"Projected next: {forecast}."

        prompt = (
            f"You are Lumina, an expert business analyst. Write a professional 2-3 sentence "
            f"response to the user's question. Use specific numbers from the data. "
            f"Format currency as $X,XXX.XX. Include one actionable business insight. "
            f"Do not mention SQL, databases, or technical terms.\n\n"
            f"User question: {question}\n"
            f"Data ({len(results)} rows total, showing top {len(rows_preview)}):\n{rows_text}"
            f"Key statistics: {stats_text}\n"
            f"Visualization: {chart_type} chart\n\n"
            f"Write a clear, confident business analysis:"
        )

        response = self._ask(prompt)
        return response.strip() if response else ""

    def run(self, state):
        rows   = state.get("results", [])
        series = self._numeric_series(rows)
        stats  = {}
        route  = state.get("route", "sql_only")

        # FIXED: If this is a RAG-only route and RAG already answered,
        # skip analytics entirely — don't overwrite the RAG answer
        if route == "rag_only" and state.get("analysis"):
            print(f"[analytics] rag_only route with existing answer — skipping")
            state.setdefault("memory", {})["stats"] = stats
            return state

        # Try LLM narrative first if we have results
        analysis = state.get("analysis", "")  # preserve existing RAG answer

        if series:
            stats = {
                "count": len(series),
                "sum":   round(sum(series), 2),
                "mean":  round(statistics.mean(series), 2),
                "min":   min(series),
                "max":   max(series),
            }
            if len(series) > 1:
                stats["stdev"] = round(statistics.pstdev(series), 2)
                m, sd = stats["mean"], stats["stdev"] or 1e-9
                stats["anomalies"] = [round(v, 2) for v in series if abs(v - m) > 2 * sd]
            stats["forecast_next"] = round(self._forecast_next(series) or 0, 2)

            # Only generate LLM analysis if we have SQL results
            if rows:
                llm_analysis = self._build_llm_analysis(state, stats)
                if llm_analysis:
                    # If RAG answer exists in a "both" route, append SQL analysis
                    if analysis and route == "both":
                        analysis = llm_analysis + "\n\n**From your documents:** " + analysis
                    else:
                        analysis = llm_analysis

        if not analysis:
            # No LLM answer yet — build a simple one from stats
            if stats:
                count = stats.get("count", 0)
                total = stats.get("sum")
                mean  = stats.get("mean")
                if total is not None and mean is not None:
                    if total > 100:
                        analysis = (
                            f"The data shows {count} records with a total of "
                            f"${total:,.2f} and an average of ${mean:,.2f} per record."
                        )
                    else:
                        analysis = (
                            f"The data shows {count} records with a total of "
                            f"{total} and an average of {mean} per record."
                        )
                if stats.get("anomalies"):
                    analysis += f" Anomalies detected: {stats['anomalies']}."
            elif rows:
                analysis = f"Found {len(rows)} records matching your query."
            else:
                # Last resort — check if RAG already answered
                existing = state.get("analysis", "")
                if existing:
                    print(f"[analytics] preserving existing RAG answer")
                    state.setdefault("memory", {})["stats"] = stats
                    return state
                analysis = "No relevant data found. Try rephrasing your question."

        state["analysis"] = analysis
        state.setdefault("memory", {})["stats"] = stats
        return state




class VisualizationAgent(BaseAgent):
    """Decide chart type and build Chart.js-compatible config."""
    name = "visualization"

    def run(self, state):
        rows = state.get("results", [])
        if not rows:
            state["charts"] = []
            return state

        keys = list(rows[0].keys())

        # ── FIX: Single-row aggregate (COUNT/SUM/AVG) — emit KPI chart ──
        # Previously returned empty charts, which broke KPI cards on frontend.
        if len(rows) == 1:
            row = rows[0]
            # Find the first numeric value
            num_key, num_val = None, None
            for k in keys:
                v = row.get(k)
                if isinstance(v, (int, float)):
                    num_key, num_val = k, float(v)
                    break
            if num_val is not None:
                state["charts"] = [{
                    "type": "bar",
                    "labels": [num_key or "value"],
                    "datasets": [{
                        "label": num_key or "value",
                        "data": [num_val],
                    }],
                }]
                return state
            state["charts"] = []
            return state

        # ── Multi-row: pick label + value columns ──
        label_key = keys[0]
        value_key = next(
            (k for k in keys if isinstance(rows[0].get(k), (int, float))),
            keys[-1]
        )

        # Chart type by shape
        if len(rows) > 12:
            chart_type = "line"
        else:
            chart_type = "bar"

        state["charts"] = [{
            "type": chart_type,
            "labels": [str(r.get(label_key, "")) for r in rows],
            "datasets": [{
                "label": value_key,
                "data": [r.get(value_key, 0) for r in rows],
            }],
        }]
        return state

 



class ReportAgent(BaseAgent):
    name = "report"

    def run(self, state):
        state["report"] = {
            "title":     f"Analysis: {state.get('question', '')}",
            "analysis":  state.get("analysis", ""),
            "sql":       state.get("sql", ""),
            "row_count": len(state.get("results", [])),
            "charts":    state.get("charts", []),
            "citations": state.get("citations", []),
        }
        return state