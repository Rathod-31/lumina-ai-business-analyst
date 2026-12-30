"""Agents (Phase 5.4-5.10).

BaseAgent gives each agent its own LLM (the LLMManager already has a fallback
chain). Six agents cooperate over the shared BusinessAnalystState:
Planner, SQL, RAG, Analytics (+forecast/narrative), Visualization, Report.

LLM/DB/RAG deps are injected so the whole pipeline runs offline in tests.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional
from langsmith import traceable
from langsmith.wrappers import wrap_openai
from graph.state import BusinessAnalystState

# Ensure LangChain env vars are set (redundant safety):
if os.getenv("LANGSMITH_API_KEY"):
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = os.getenv("LANGSMITH_API_KEY")
    os.environ["LANGCHAIN_PROJECT"] = os.getenv("LANGSMITH_PROJECT", "lumina-analyst")


class BaseAgent:
    name = "agent"

    def __init__(self, llm: Any = None) -> None:
        self.llm = llm  # LLMManager or callable(question)->text

    def _ask(self, prompt: str) -> str:
        if self.llm is None:
            return ""
        from graph.usage import record
        from api.access import mask
        prompt = mask(prompt)
        try:
            if hasattr(self.llm, "generate"):
                response = self.llm.generate(prompt)
                record(response)
                return response.text
            result = self.llm(prompt)
            record(None)
            return result
        except Exception:
            record(None)
            return ""

    def run(self, state: BusinessAnalystState) -> BusinessAnalystState:
        raise NotImplementedError


class PlannerAgent(BaseAgent):
    """
    Intelligent question router with context awareness.
    Uses LLM for ambiguous cases, keyword rules for clear ones.
    """
    name = "planner"

    # HIGH CONFIDENCE SQL - clear database queries
    SQL_STRONG = [
        # Aggregate metrics
        "total revenue", "total sales", "revenue by", "sales by",
        "how much revenue", "how much sales", "sum of",
        # Counts
        "how many customer", "how many order", "how many sale", 
        "how many product", "how many transaction",
        "count of", "number of customers", "number of orders",
        # Rankings
        "top ", "bottom ", "highest ", "lowest ", "best selling",
        "most expensive", "least expensive", "who spent",
        "who bought", "who purchased",
        # Comparisons  
        "compare regions", "compare products", "region vs",
        "product vs", "customer vs",
        # Time-based data
        "this month sales", "last month sales", "this year revenue",
        "this quarter", "last quarter", "yesterday sales",
        "sales trend", "revenue trend", "monthly revenue",
        "quarterly revenue", "daily sales",
        # Filters/queries
        "customers who", "customers that", "products that",
        "orders where", "sales where", "transactions where",
        "spent more than", "spent less than", "bought more",
        "purchased more", "revenue above", "revenue below",
        # Entity queries
        "which customer", "which product", "which region",
        "which company", "list customers", "list products",
        "list orders", "show customers", "show products",
        "show orders", "show sales",
        # Aggregations
        "by region", "by product", "by customer", "by category",
        "by segment", "by company", "by month", "by year",
        "by quarter", "per region", "per product", "per customer",
        # Direct data words
        "revenue in", "sales in", "orders in", "customers in",
        "products in",
    ]

    # HIGH CONFIDENCE RAG - clear document queries
    RAG_STRONG = [
        # Direct document references
        "in the document", "from the document", "in the file",
        "from the file", "in the pdf", "the report says",
        "the document says", "according to the document",
        "according to the file", "based on the document",
        # Content queries
        "summarize", "summary of", "overview of the",
        "what does the document", "what does the file",
        "tell me about the document", "explain the document",
        # About Lumina specifically (from uploaded docs)
        "lumina architecture", "lumina uses", "lumina supports",
        "lumina agents", "how many agents does lumina",
        "what agents does lumina", "lumina's agents",
        "lumina pipeline", "lumina strategy", "lumina roadmap",
        "lumina pricing", "lumina features", "lumina rag",
        # Strategy / policy / roadmap topics
        "strategy document", "roadmap document", "policy document",
        "compliance policy", "security policy", "our strategy",
        "our roadmap", "our policy", "our compliance",
        "our approach", "our plan", "planned features",
        # Market analysis topics
        "market share", "competitor analysis", "tableau", "power bi",
        "thoughtspot", "market analysis", "competitive landscape",
        # Technical architecture (from docs)
        "architecture spec", "technical architecture",
        "system architecture", "our architecture",
        "sla ", " sla", "incident response", "encryption standard",
        "compliance certification", "soc 2", "gdpr",
        # Product roadmap  
        "product roadmap", "planned features", "q1 roadmap",
        "q2 roadmap", "q3 roadmap", "q4 roadmap",
        "coming soon", "future features",
    ]

    # HIGH CONFIDENCE ANALYTICS - predictive/pattern
    ANALYTICS_STRONG = [
        # Forecasting
        "forecast", "predict", "prediction", "projected",
        "future revenue", "future sales", "next quarter revenue",
        "next month revenue", "projection",
        # Anomaly
        "anomaly", "anomalies", "outlier", "outliers",
        "unusual pattern", "detect anomal", "sudden spike",
        "sudden drop",
        # Causal
        "why did", "why is", "what caused", "root cause",
        "correlation between", "impact of", "effect of",
        # Churn
        "churn", "will churn", "at risk", "customer retention",
        "predict churn", "churn prediction",
        # Segmentation
        "customer segment", "customer cluster", "segment customers",
        "cluster customers", "rfm analysis",
        # What-if
        "what if we", "what would happen", "simulation",
        "scenario planning",
    ]

    def _score_routes(self, question: str) -> dict:
        """
        Score each route using PHRASE-BASED matching (not just words).
        Phrases are much more accurate than individual keywords.
        """
        q = question.lower().strip()
        
        scores = {
            'sql_only': 0,
            'rag_only': 0,
            'both': 0,
            'analytics_focus': 0,
        }
        
        # An explicit source takes precedence over a metric mentioned inside it.
        from agents.intent import FILE, METRIC
        document = re.search(FILE, q)
        metric = re.search(METRIC, q)
        cause = re.search(r"\b(why|kyu|kyun|reasons?|causes?|caused|drivers?|factors?|explain the (?:drop|rise|decline|increase))\b", q)
        database = re.search(r"\b(database|sql|actuals?|db|recorded (?:sales|orders|revenue))\b", q)
        if document and not q.startswith(("select ", "with ")):
            scores["both" if database else "rag_only"] = 30
            return scores
        if re.search(r"\b(forecast(?:ing)?|predict(?:ion|ing)?|anomal(?:y|ies|ous)|unusual (?:spikes?|changes?|drops?|activity)|at risk|project(?:ed)? (?:revenue|sales)|estimate next)\b", q):
            scores["analytics_focus"] = 30
            return scores
        if metric and cause:
            scores["both"] = 30
            return scores
        if metric or re.search(r"\b(quantity|units|order count|average deal|transaction count)\b", q):
            scores["sql_only"] = 10

        # Match phrases (more accurate than words)
        for phrase in self.SQL_STRONG:
            if phrase in {"highest ", "lowest ", "top ", "bottom ", "count of", "sum of"} and not (
                    metric or re.search(r"\b(products?|regions?|categories|companies)\b", q)):
                continue
            if phrase in q:
                scores['sql_only'] += 10
        
        for phrase in self.RAG_STRONG:
            if phrase in q:
                scores['rag_only'] += 10
        
        for phrase in self.ANALYTICS_STRONG:
            if phrase in q:
                scores['analytics_focus'] += 15
        
        # HYBRID: Both SQL and RAG signals strong
        if scores['sql_only'] >= 10 and scores['rag_only'] >= 10:
            scores['both'] = scores['sql_only'] + scores['rag_only']
        
        # Raw SQL detection (100% confidence)
        q_upper = question.strip().upper()
        if q_upper.startswith(("SELECT ", "WITH ", "INSERT ")):
            scores['sql_only'] = 1000
        
        return scores
    
    def _llm_route_decision(self, question: str) -> Optional[str]:
        """
        For ambiguous questions, use LLM to decide route.
        Only called when keyword scoring is unclear.
        """
        if not self.llm:
            return None
        
        prompt = f"""You are a routing classifier for Lumina, a business analytics AI.

Classify this question into ONE category:

Question: "{question}"

Categories:
- sql_only: Questions about business DATA (revenue, customers, sales, orders, products in the database)
- rag_only: Questions about uploaded DOCUMENTS (strategy, policy, architecture, roadmap, market analysis, compliance)
- both: Needs BOTH data AND documents combined
- analytics_focus: Forecasting, anomaly detection, predictions, churn analysis
- off_topic: NOT related to business data or documents

Examples:
- "How many customers do we have?" → sql_only
- "How many agents does Lumina use?" → rag_only (Lumina architecture is in docs)
- "Total revenue by region" → sql_only
- "What is our Q3 strategy?" → rag_only
- "Compare actual vs strategy target" → both
- "Forecast next quarter" → analytics_focus
- "What is machine learning?" → off_topic

Reply with ONLY the category name, nothing else.
"""
        
        try:
            response = self._ask(prompt).strip().lower()
            valid = ['sql_only', 'rag_only', 'both', 'analytics_focus', 'off_topic']
            if response in valid:
                return response
        except Exception as e:
            print(f"[planner] LLM route decision failed: {type(e).__name__}")
        
        return None

    def _detect_analytics_type(self, question: str) -> str:
        q = question.lower()
        if 'forecast' in q or 'predict' in q or 'future' in q:
            return 'forecast'
        elif 'anomaly' in q or 'outlier' in q:
            return 'anomaly'
        elif 'why' in q or 'cause' in q or 'correlation' in q:
            return 'causal'
        elif 'churn' in q or 'at risk' in q:
            return 'churn_prediction'
        elif 'segment' in q or 'cluster' in q:
            return 'segmentation'
        elif 'what if' in q or 'scenario' in q:
            return 'whatif'
        return 'general_analytics'
    
    def _explain_route(self, question: str, route: str, scores: dict) -> str:
        explanations = {
            'sql_only': f"Question asks for specific business data metrics (score: {scores['sql_only']})",
            'rag_only': f"Question needs information from uploaded documents (score: {scores['rag_only']})",
            'both': f"Question needs both database AND documents",
            'analytics_focus': f"Question requires advanced analytics (forecast/anomaly/causal)",
            'off_topic': "Question is not related to business data or uploaded documents",
        }
        return explanations.get(route, "Default routing applied.")

    def _build_plan(self, route: str, state: dict) -> list:
        plans = {
            'sql_only': ['planner', 'sql_agent', 'analytics_agent', 'viz_agent', 'report_agent'],
            'rag_only': ['planner', 'rag_agent', 'analytics_agent', 'report_agent'],
            'both': ['planner', 'sql_agent', 'rag_agent', 'analytics_agent', 'viz_agent', 'report_agent'],
            'analytics_focus': ['planner', 'sql_agent', 'analytics_agent', 'viz_agent', 'report_agent'],
        }
        return plans.get(route, plans['sql_only'])

    @traceable(name="PlannerAgent.run", run_type="chain")
    def run(self, state: BusinessAnalystState) -> BusinessAnalystState:
        question = state.get("question", "")
        
        from agents.intent import direct, early_decision, semantic_match, weak_intent
        if early_decision(state, self._ask):
            return state

        # Step 1: Score routes using phrase matching
        scores = self._score_routes(question)
        
        if state.get("named_document"):
            scores = dict.fromkeys(scores, 0)
            scores["rag_only" if not re.search(r"\b(database|sql|actuals?|db|recorded (?:sales|orders|revenue))\b", question.lower()) else "both"] = 30

        if state.get("sql_question"):
            scores = dict.fromkeys(scores, 0)
            scores["both"] = 40

        # Step 2: Determine best route
        best_route = None
        best_score = 0
        
        # Priority order: analytics > both > rag > sql
        priority_order = ['analytics_focus', 'both', 'rag_only', 'sql_only']
        for route in priority_order:
            if scores[route] > best_score:
                best_route = route
                best_score = scores[route]
        
        # Step 3: If no strong signal, use LLM for ambiguous cases
        if best_score < 10:  # No phrase matched strongly
            if re.search(r"\b(income|spend|spent|spending)\b", question, re.I):
                return direct(state, "clarify", "Do you mean sales revenue, customer spending or expenses?")
            if (re.search(r"\b(?:or|ya)\b", question, re.I)
                    and re.search(r"\b(?:numbers|figures|data|totals)\b", question, re.I)
                    and re.search(r"\b(?:written|terms|clauses?|text)\b", question, re.I)):
                return direct(state, "clarify", "Should I query sales or search your documents?")
            semantic = semantic_match(question, getattr(self, "embedder", None))
            if semantic:
                best_route, similarity, gap = semantic
                if best_route == "clarify":
                    return direct(state, "clarify", "Should I query sales, search a document or analyze a trend?")
                state["semantic_similarity"] = similarity
                state["route_reason"] = f"Local semantic match (cosine {similarity:.2f}, gap {gap:.2f})"
            elif fallback := weak_intent(question):
                if fallback == "clarify":
                    return direct(state, "clarify", "Which sales metric or document should I use? Please name it.")
                best_route = fallback
                scores[best_route] = 10
                state["route_reason"] = "Recognized document field or policy lookup"
            else:
                # Do not send previously local, unrecognized file-owner queries to a provider.
                best_route = "off_topic" if state.get("has_documents") else (
                    self._llm_route_decision(question) or "off_topic")
                if best_route == "off_topic":
                    state.update(off_topic=True, route="off_topic", route_scores=scores,
                                 route_reason="No supported business or document intent")
                    return state
                state["route_reason"] = f"LLM decided: {best_route}"
        else:
            state['route_reason'] = self._explain_route(question, best_route, scores)
        
        state['off_topic'] = False
        state['route'] = best_route
        state['route_scores'] = scores
        
        if best_route == 'analytics_focus':
            state['analytics_type'] = self._detect_analytics_type(question)
        
        state['plan'] = self._build_plan(best_route, state)
        
        print(f"[planner] Scores: {scores}")
        print(f"[planner] Route: {best_route} | Reason: {state['route_reason']}")
        
        return state



class SQLAgent(BaseAgent):
    """
    Compile sales metrics for SQLite and validate every query before execution.
    """
    name = "sql"

    def __init__(self, connector, safety, semantic_layer=None, 
                 registry=None, llm=None, max_retries: int = 3):
        super().__init__(llm)
        self.connector = connector
        self.safety = safety
        self.semantic = semantic_layer
        self.registry = registry
        self.max_retries = max_retries

    def _get_full_schema_context(self) -> str:
        """
        Generate RICH schema context for LLM.
        Include: table names, columns, types, relationships, sample data.
        """
        schema_parts = ["=== DATABASE SCHEMA ===\n"]
        
        # Get all tables
        try:
            tables = self.connector.list_tables()
        except Exception:
            tables = ['sales', 'regions', 'products', 
                      'customers', 'companies']
        
        # For each table, get columns and 2 sample rows
        for table in tables:
            schema_parts.append(f"\nTABLE: {table}")
            
            try:
                # Get columns
                cols_query = f"PRAGMA table_info({table})"
                cols_rows = self.connector.execute(cols_query)
                
                if cols_rows:
                    schema_parts.append("  Columns:")
                    for col in cols_rows:
                        name = col.get('name', '')
                        dtype = col.get('type', '')
                        pk = ' (PRIMARY KEY)' if col.get('pk') else ''
                        schema_parts.append(f"    - {name} ({dtype}){pk}")
                
                # Get 2 sample rows for context
                sample_query = f'SELECT * FROM "{table}" LIMIT 2'
                sample_rows = self.connector.execute(sample_query)
                if sample_rows:
                    schema_parts.append("  Sample data:")
                    for row in sample_rows[:2]:
                        row_str = ", ".join(
                            f"{k}={v}" for k, v in list(row.items())[:5]
                        )
                        schema_parts.append(f"    {row_str}")
                
                # Get row count
                count_query = f'SELECT COUNT(*) as c FROM "{table}"'
                count_rows = self.connector.execute(count_query)
                if count_rows:
                    schema_parts.append(f"  Total rows: {count_rows[0].get('c', 0)}")
                    
            except Exception as e:
                schema_parts.append(f"  (Error reading table: {e})")
        
        # Add relationships
        schema_parts.append("\n=== RELATIONSHIPS ===")
        schema_parts.append("sales.region_id → regions.id")
        schema_parts.append("sales.product_id → products.id")
        schema_parts.append("sales.customer_id → customers.id")
        schema_parts.append("sales.company_id → companies.id")
        
        return "\n".join(schema_parts)

    @traceable(name="SQLAgent.generate_sql", run_type="llm")
    def _generate_sql(self, question: str) -> str:
        """Generate SQL using LLM with rich context."""
        
        schema = self._get_full_schema_context()
        
        prompt = f"""You are a SQL expert for SQLite. Generate a valid SQL query.

{schema}

USER QUESTION: {question}

IMPORTANT RULES:
1. Return ONLY the SQL query, no explanation, no markdown
2. Use PROPER JOINs when accessing related tables
3. For date filters, use SQLite date functions:
   - Last 7 days: date('now', '-7 days')
   - This month: strftime('%Y-%m', sale_date) = strftime('%Y-%m', 'now')
   - This year: strftime('%Y', sale_date) = strftime('%Y', 'now')
   - Q1 2025: strftime('%Y-%m', sale_date) BETWEEN '2025-01' AND '2025-03'
4. For "revenue" queries, use SUM(revenue), not COUNT(*)
5. For "top N" queries, use ORDER BY ... DESC LIMIT N
6. For region/product/customer filters, ALWAYS JOIN and filter by name
7. Region names are: North, South, East, West, Central
8. Use table aliases: sales s, regions r, products p, customers c
9. LIMIT results to 100 rows maximum
10. Return meaningful column aliases (e.g., "total_revenue" not "SUM(revenue)")

EXAMPLES:

Q: "Total revenue in east region last 7 days"
A: SELECT SUM(s.revenue) as total_revenue
   FROM sales s
   JOIN regions r ON s.region_id = r.id
   WHERE r.name = 'East'
   AND s.sale_date >= date('now', '-7 days')

Q: "Top 5 customers by revenue"
A: SELECT c.name, SUM(s.revenue) as total_revenue
   FROM sales s
   JOIN customers c ON s.customer_id = c.id
   GROUP BY c.id, c.name
   ORDER BY total_revenue DESC
   LIMIT 5

Q: "Revenue by region this month"
A: SELECT r.name as region, SUM(s.revenue) as revenue
   FROM sales s
   JOIN regions r ON s.region_id = r.id
   WHERE strftime('%Y-%m', s.sale_date) = strftime('%Y-%m', 'now')
   GROUP BY r.name
   ORDER BY revenue DESC

Q: "How many orders in Q1 2025"
A: SELECT COUNT(*) as order_count
   FROM sales
   WHERE strftime('%Y-%m', sale_date) BETWEEN '2025-01' AND '2025-03'

NOW GENERATE SQL FOR:
Q: {question}
A:"""
        
        raw = self._ask(prompt).strip()
        
        # Clean the response
        raw = re.sub(r'```(?:sql)?', '', raw, flags=re.IGNORECASE)
        raw = raw.replace('```', '').strip()
        
        # Remove any prefix like "SQL:" or "Query:"
        raw = re.sub(r'^(SQL|Query|Answer)\s*:\s*', '', raw, 
                     flags=re.IGNORECASE).strip()
        
        # Take first SQL statement (before any explanation)
        sql = raw.split(';')[0].strip()
        
        if not sql.upper().startswith('SELECT') and not sql.upper().startswith('WITH'):
            return ""
        
        return sql

    def _smart_keyword_sql(self, question: str) -> str:
        from database.sales_query import compile_sales, Unsupported
        try:
            return compile_sales(question).sql
        except Unsupported:
            return ""

    @staticmethod
    def _is_raw_sql(text: str) -> bool:
        if not text:
            return False
        stripped = text.strip().lstrip("(").lstrip()
        upper = stripped.upper()
        return upper.startswith("SELECT ") or upper.startswith("WITH ")

    @traceable(name="SQLAgent.run", run_type="chain")
    def run(self, state):
        question = state.get("question", "")
        
        from database.sales_query import compile_sales, Unsupported
        state.pop("sql_error", None)
        state.pop("retryable", None)
        state.pop("sales_metric", None)
        state.pop("_sales_receipt", None)
        state.update(sql="", results=[], sql_valid=False)
        plan = None
        if self._is_raw_sql(question):
            sql = question.strip().rstrip(";")
        elif self.safety.dialect == "sqlite":
            try:
                plan = compile_sales(question)
            except Unsupported:
                state["sql_error"] = "No supported query"
                return state
            sql = plan.sql
            if plan.limit and plan.limit > self.safety.max_rows:
                state["sql_error"] = "No supported query"
                return state
        else:
            sql = self._generate_sql(question) if self.llm else ""
        try:
            result = self.safety.validate(sql)
            if not result.ok:
                state["sql_error"] = "Validation failed"
                return state
            state["sql"] = result.sanitized_sql
            try:
                rows = self.connector.execute(result.sanitized_sql)
            except Exception as exc:
                import sqlite3
                cause = getattr(exc, "orig", exc)
                if plan and (isinstance(cause, TimeoutError) or
                             isinstance(cause, sqlite3.OperationalError) and
                             getattr(cause, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)):
                    state["retryable"] = True
                raise
            if plan:
                plan.check(rows)
                if len(rows) == 1 and rows[0][plan.metric] is None:
                    rows = []
                state["sales_metric"] = dict(metric=plan.metric, dimensions=list(plan.dimensions),
                                             scope=plan.scope, capped=not plan.limit and len(rows) >= self.safety.max_rows)
                if plan.include_units:
                    state["sales_metric"]["include_units"] = True
                from graph.sales_evidence import receipt
                cap = self.safety.max_rows
                state["_sales_receipt"] = [cap, receipt(question, state["sql"], state["sales_metric"], rows, cap)]
        except Exception:
            state["sql_error"] = "Unable to validate or execute query"
            return state
        state.update(results=rows, columns=list(rows[0]) if rows else [], sql_valid=True)
        return state


class RAGAgent(BaseAgent):
    name = "rag"

    def __init__(self, pipeline=None, llm=None) -> None:
        super().__init__(llm)
        self.pipeline = pipeline

    @traceable(name="RAGAgent.run", run_type="retriever")
    def run(self, state):
        if state.get("document_owner") is not None:
            from rag.scoped import search
            result = search(state["document_owner"], state["question"],
                            embedder=getattr(self.pipeline, "embedder", None),
                            encoder=getattr(getattr(self.pipeline, "reranker", None), "cross_encoder", None))
            state.update(analysis=result["answer"], citations=result["citations"],
                         grounded=result["grounded"])
            return state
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

            state["grounded"] = bool(grounded and citations)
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

            if rag_answer:
                state["analysis"] = rag_answer

        except Exception as e:
            print(f"[rag] ERROR: {type(e).__name__}")
            import traceback
            state["citations"] = []
        return state




class AnalyticsAgent(BaseAgent):
    """Describe verified results without inventing estimates or units."""
    name = "analytics"

    @traceable(name="AnalyticsAgent.run", run_type="chain")
    def run(self, state: BusinessAnalystState) -> BusinessAnalystState:
        rows = state.get("results", [])
        question = state.get("question", "")
        route = state.get("route", "sql_only")
        
        # Skip if RAG already answered in rag_only route
        if route == "rag_only" and state.get("analysis"):
            print(f"[analytics] rag_only route with existing answer — skipping")
            state.setdefault("memory", {})["stats"] = {}
            return state
        
        from database.sales_query import describe
        info = state.get("sales_metric")
        if state.get("sql_error"):
            analysis = "I could not verify the database result. Please check the metric and filters."
        elif info:
            analysis = describe(rows, info)
        elif rows:
            analysis = f"Query returned {len(rows)} rows. See the result table."
        else:
            analysis = "No matching data."
        if route == "analytics_focus":
            analysis = ("No predictive model was run in chat. Use the dedicated analytics endpoint. "
                        "Any values below are historical.\n\n" + analysis)
        if route == "both":
            analysis += "\n\n**From your documents**\n\n" + (state.get("rag_answer") or "No matching evidence.")
            if re.search(r"\b(why|cause|caused|kyu|reasons?|drivers?)\b", question, re.I):
                analysis += "\n\nA total alone cannot establish a change or its cause."
        state["analysis"] = analysis
        state["insights"] = []
        state.setdefault("memory", {})["stats"] = dict(info or {}, returned_rows=len(rows))
        return state


class VisualizationAgent(BaseAgent):
    """Decide chart type and build Chart.js-compatible config."""
    name = "visualization"

    @traceable(name="VisualizationAgent.run", run_type="tool")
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
                dims = state.get("sales_metric", {}).get("dimensions", [])
                label = " / ".join(str(row[d]) for d in dims) or num_key
                state["charts"] = [{
                    "type": "bar",
                    "labels": [label or "value"],
                    "datasets": [{
                        "label": num_key or "value",
                        "data": [num_val],
                    }],
                }]
                return state
            state["charts"] = []
            return state

        # ── Multi-row: pick label + value columns ──
        dimensions = state.get("sales_metric", {}).get("dimensions", [])
        label_key = keys[0]
        value_key = next(
            (k for k in keys if isinstance(rows[0].get(k), (int, float))),
            keys[-1]
        )

        # Chart type by shape
        if len(rows) > 12 and (not dimensions or dimensions[0] in ("month", "quarter", "year", "day")):
            chart_type = "line"
        else:
            chart_type = "bar"

        state["charts"] = [{
            "type": chart_type,
            "data": {
                "labels": [" / ".join(str(r[k]) for k in dimensions) if dimensions else str(r.get(label_key, "")) for r in rows],
                "datasets": [{
                    "label": str(value_key),
                    "data": [r.get(value_key, 0) for r in rows],
                    "backgroundColor": "#E85A4F",
                    "borderRadius": 4
                }]
            },
            "options": {
                "responsive": True,
                "maintainAspectRatio": False
            }
        }]
        return state

 



class ReportAgent(BaseAgent):
    name = "report"

    @traceable(name="ReportAgent.run", run_type="tool")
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


class GeneralChatAgent(BaseAgent):
    """Handles general conversational questions without needing database or documents."""
    name = "general_chat"

    @traceable(name="GeneralChatAgent.run", run_type="llm")
    def run(self, state: BusinessAnalystState) -> BusinessAnalystState:
        q = state.get("question", "")
        prompt = (
            f"You are Lumina AI Assistant, a helpful enterprise AI assistant. "
            f"Provide a clear, articulate, and friendly answer to the user's question:\n\n"
            f"User Question: {q}\n\nAnswer:"
        )
        ans = self._ask(prompt).strip()
        if not ans:
            ans = f"I am Lumina AI, an enterprise AI Business Analyst. You can ask me to analyze database sales metrics, search uploaded strategy documents, run forecasts, or execute hybrid data queries!"
        state["analysis"] = ans
        state["helpful_actions"] = [
            "What are our total sales by region?",
            "Summarize the market strategy from uploaded documents",
            "Forecast revenue for next quarter"
        ]
        return state


class DecisionIntelligenceAgent(BaseAgent):
    """
    Generates prioritized business actions based on the answer.
    Runs AFTER main answer is generated.
    """
    name = "decision_intelligence"
    
    @traceable(name="DecisionIntelligenceAgent.run", run_type="llm")
    def run(self, state: BusinessAnalystState) -> BusinessAnalystState:
        question = state.get("question", "")
        answer = state.get("analysis", "")
        route = state.get("route", "")
        rows = state.get("results", [])
        stats = state.get("memory", {}).get("stats", {})
        
        # Do not attach speculative recommendations to measured results.
        if state.get("sales_metric") or state.get("sql_error") or route == "analytics_focus":
            state["recommended_actions"] = []
            return state
        # Skip for off-topic
        if route == 'off_topic' or state.get('off_topic'):
            state['recommended_actions'] = []
            return state
        
        # Generate actions using LLM
        if self.llm and answer:
            actions = self._generate_actions(question, answer, route, rows, stats)
            state['recommended_actions'] = actions
        else:
            state['recommended_actions'] = self._fallback_actions(question, route)
        
        return state
    
    def _generate_actions(self, question, answer, route, rows, stats):
        context = f"""User Question: {question}

AI Answer: {answer}

Data Summary:
- Route type: {route}
- Rows returned: {len(rows)}
- Key stats: {stats}
"""
        prompt = f"""You are a business consultant analyzing this AI response.

{context}

Generate EXACTLY 3 actionable business recommendations in JSON format:
- 1 URGENT (do now)
- 1 THIS WEEK  
- 1 THIS MONTH

Format your response as JSON only, no other text:

{{
  "actions": [
    {{
      "priority": "urgent",
      "priority_emoji": "🔴",
      "title": "Short action title (max 60 chars)",
      "description": "Specific detailed action (max 150 chars)",
      "impact": "Expected business impact (max 100 chars)",
      "cta_label": "Button text (max 25 chars)",
      "cta_question": "Follow-up question to explore this action"
    }},
    {{
      "priority": "this_week",
      "priority_emoji": "🟡",
      "title": "...",
      "description": "...",
      "impact": "...",
      "cta_label": "...",
      "cta_question": "..."
    }},
    {{
      "priority": "this_month",
      "priority_emoji": "🟢",
      "title": "...",
      "description": "...",
      "impact": "...",
      "cta_label": "...",
      "cta_question": "..."
    }}
  ]
}}

Make actions SPECIFIC to the data shown, not generic.
Reply with ONLY the JSON, no markdown, no explanation.
"""
        try:
            response = self._ask(prompt)
            import re, json
            response = re.sub(r'```(?:json)?', '', response).strip()
            response = response.rstrip('```').strip()
            data = json.loads(response)
            actions = data.get('actions', [])
            if len(actions) == 3:
                return actions
        except Exception as e:
            print(f"[decision_ai] LLM action generation failed: {type(e).__name__}")
        
        return self._fallback_actions(question, route)
    
    def _fallback_actions(self, question, route):
        return [
            {
                "priority": "urgent",
                "priority_emoji": "🔴",
                "title": "Review immediate data anomalies & opportunities",
                "description": "Analyze recent metrics and threshold breaks to identify immediate operational concerns.",
                "impact": "Prevent revenue leakage and capture short-term operational gains",
                "cta_label": "Analyze Anomalies",
                "cta_question": f"What are the top anomalies or risks hidden in this data for: '{question}'?"
            },
            {
                "priority": "this_week",
                "priority_emoji": "🟡",
                "title": "Compare historical benchmarks & targets",
                "description": "Cross-reference current results against previous period benchmarks and regional targets.",
                "impact": "Evaluate trend trajectories and align team resource allocation",
                "cta_label": "Compare Benchmarks",
                "cta_question": f"How do these results compare to previous period performance?"
            },
            {
                "priority": "this_month",
                "priority_emoji": "🟢",
                "title": "Implement strategic optimization plan",
                "description": "Formulate targeted business initiatives and monitor long-term metric shifts.",
                "impact": "Drive sustainable growth and optimize market positioning",
                "cta_label": "Plan Strategy",
                "cta_question": f"What strategic initiatives should we execute next based on these findings?"
            }
        ]
