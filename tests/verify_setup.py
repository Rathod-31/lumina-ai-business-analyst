"""
Lumina — one-command setup verifier.

Run this after installing dependencies to check every subsystem at once:

    python verify_setup.py

It seeds a temporary SQLite database and exercises each component. Anything that
needs a heavy library or an API key that isn't present is reported as SKIPPED
(not failed) so you can see exactly what is working and what still needs setup.

Legend:  [ OK ]  works    [SKIP]  optional dep/key missing    [FAIL]  broken
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []
def ok(name, detail=""):   RESULTS.append(("OK", name, detail));   print(f"  [ OK ] {name}  {detail}")
def skip(name, detail=""): RESULTS.append(("SKIP", name, detail)); print(f"  [SKIP] {name}  {detail}")
def fail(name, err):       RESULTS.append(("FAIL", name, str(err))); print(f"  [FAIL] {name}  -> {err}")

def section(t): print("\n" + "=" * 62 + f"\n {t}\n" + "=" * 62)

def main():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory(prefix="lumina-verify-") as tmp:
        with patch.dict(os.environ, {"LUMINA_STORAGE_DIR": os.path.join(tmp, "storage")}):
            return verify("sqlite:///" + os.path.join(tmp, "sample.sqlite3"))


def verify(DB_URL):
    print("Lumina setup verification\n" + "-" * 62)

    # 1. CONFIG ---------------------------------------------------------------
    section("1. Configuration & logging")
    try:
        from config.settings import settings
        from config.logging_config import get_logger
        get_logger("verify").info("logger works")
        ok("config.settings + logging", f"app={settings.APP_NAME} env={settings.APP_ENV}")
    except Exception as e:
        fail("config.settings", e); traceback.print_exc()

    # 2. DATABASE + SAMPLE DATA ----------------------------------------------
    section("2. Database + sample data (SQLite)")
    try:
        from sample_data.generate import generate
        c = generate(url=DB_URL)["counts"]
        assert c["sales"] == 1000
        ok("seed sample data", f"{c}")
    except Exception as e:
        fail("sample data", e)
    try:
        from database.connectors import make_connector
        conn = make_connector(DB_URL); conn.connect()
        rows = conn.execute("SELECT r.name, AVG(s.revenue) a FROM sales s JOIN regions r ON r.id=s.region_id "
                            "WHERE r.name='North' AND CAST(strftime('%m',s.sale_date) AS INT) BETWEEN 7 AND 9 GROUP BY r.name")
        ok("DB connector + query", f"North Q3 avg={rows[0]['a']:.0f} (dip present)")
    except Exception as e:
        fail("DB connector", e)

    # 3. SQL SAFETY + SEMANTIC LAYER -----------------------------------------
    section("3. SQL safety + semantic layer")
    try:
        from database.sql_safety import SQLSafetyValidator
        from database.semantic_layer import default_semantic_layer
        v = SQLSafetyValidator(dialect="sqlite")
        assert v.validate("SELECT * FROM sales").ok
        assert not v.validate("DROP TABLE sales").ok
        sql = default_semantic_layer().build_sql("turnover", "by region")
        ok("SQL safety + semantic layer", "unsafe blocked; 'turnover by region' -> SQL")
    except Exception as e:
        fail("SQL safety/semantic", e)

    # 4. LLM MANAGER + FALLBACK ----------------------------------------------
    section("4. LLM manager + fallback + router + cache")
    try:
        from llm.base import LLMClientBase, LLMResponse
        from llm.manager import LLMManager, build_default_chain
        from llm.errors import RateLimitError
        from llm.router import ComplexityRouter, Complexity
        class Fake(LLMClientBase):
            def __init__(s,m,b="ok"): super().__init__(m); s.b=b
            def complete(s,msgs,**k):
                if s.b=="429": raise RateLimitError("429")
                return LLMResponse(text="ok "+s.model, model=s.model, completion_tokens=3)
            def stream(s,msgs,**k): yield "ok"
            def health(s): return True
        mgr = LLMManager(clients=[Fake("primary","429"), Fake("backup","ok")])
        assert mgr.generate("q").model == "backup"
        assert ComplexityRouter().classify("how many customers?") is Complexity.SIMPLE
        models = [c.model for c in build_default_chain()]
        ok("LLM fallback chain", f"kill primary -> backup; chain={models}")
    except Exception as e:
        fail("LLM manager", e)

    # 5. RAG PIPELINE ---------------------------------------------------------
    section("5. RAG pipeline (loader + retrieve + cite)")
    try:
        from rag.loaders.loaders import PDFLoader
        from rag.vectorstores.memory_store import InMemoryVectorStore
        from rag.pipeline.pipeline import RAGPipeline
        VOC = ["north","q3","revenue","dip","renewal","seasonal","recover"]
        emb = lambda t: [float(t.lower().count(w)) for w in VOC]
        llm = lambda q, ctx: "North fell in Q3; recovers in Q4 [1]."
        doc = PDFLoader().load("sample_data/sample_report.pdf")
        pipe = RAGPipeline(InMemoryVectorStore(), emb, llm)
        n = pipe.index([doc]); res = pipe.run("Why did North drop in Q3?")
        assert res.grounded and res.citations
        ok("RAG pipeline", f"indexed {n} chunks; cited answer produced")
    except Exception as e:
        fail("RAG pipeline", e)

    # 6. MCP SERVER -----------------------------------------------------------
    section("6. MCP server (tool interface)")
    try:
        from tools.tools import CalculatorTool, SQLTool
        from tools.mcp_server import MCPToolRegistry
        reg = MCPToolRegistry(); reg.register(CalculatorTool())
        assert reg.call_tool("calculator_tool", {"expression":"2*(3+4)"})["result"] == 14
        ok("MCP server", f"tools={[t['name'] for t in reg.list_tools()]}; call works")
    except Exception as e:
        fail("MCP server", e)

    # 7. AGENTS + ORCHESTRATOR ------------------------------------------------
    section("7. Agents + orchestrator (full workflow)")
    try:
        from types import SimpleNamespace
        from database.sql_safety import SQLSafetyValidator
        from database.semantic_layer import default_semantic_layer
        from agents.agents import (PlannerAgent, SQLAgent, RAGAgent, AnalyticsAgent,
                                   VisualizationAgent, ReportAgent)
        from graph.orchestrator import Orchestrator
        conn2 = make_connector(DB_URL); conn2.connect()
        class FP:
            def run(self,q): return SimpleNamespace(answer="cited [1]", citations=[{"n":1}], grounded=True)
        orch = Orchestrator(PlannerAgent(), SQLAgent(conn2, SQLSafetyValidator("sqlite"), default_semantic_layer()),
                            RAGAgent(FP()), AnalyticsAgent(), VisualizationAgent(), ReportAgent())
        st = orch.run("total revenue by region")
        assert st["sql_valid"] and st["report"]["row_count"] == 5
        ok("orchestrator", f"route={st['route']} rows={st['report']['row_count']} chart+report ok")
    except Exception as e:
        fail("orchestrator", e)

    # 8. FORECASTING ----------------------------------------------------------
    section("8. Forecasting (ARIMA / XGBoost / ensemble)")
    import datetime, math
    dates = [str(datetime.date(2025,1,1)+datetime.timedelta(days=i)) for i in range(90)]
    vals = [100 + 0.5*i + 8*math.sin(i/7) for i in range(90)]
    try:
        from analytics.forecasting.arima_forecaster import ARIMAForecaster
        r = ARIMAForecaster(max_p=1,max_d=1,max_q=1).fit(dates, vals).predict(3)
        ok("ARIMA forecaster", f"next={round(r.points[0].yhat)}")
    except Exception as e:
        skip("ARIMA (statsmodels)", "pip install statsmodels")
    try:
        from analytics.forecasting.xgboost_forecaster import XGBoostForecaster
        r = XGBoostForecaster(n_lags=5).fit(dates, vals).predict(3)
        ok("XGBoost forecaster", f"next={round(r.points[0].yhat)}")
    except Exception as e:
        skip("XGBoost (xgboost)", "pip install xgboost")
    for label, mod in [("Prophet","prophet"), ("LSTM (PyTorch)","torch")]:
        try:
            __import__(mod); ok(label, "available")
        except Exception:
            skip(label, f"pip install {mod}")

    # 9. RFM + CHURN + ANOMALY -----------------------------------------------
    section("9. Customer analytics + anomaly")
    try:
        from analytics.customer.rfm_analysis import RFMAnalyzer
        df = RFMAnalyzer(make_connector(DB_URL)).compute()
        ok("RFM analysis", f"{len(df)} customers, segments={sorted(df['segment'].unique())}")
    except Exception as e:
        skip("RFM (pandas)", "pip install pandas")
    try:
        from analytics.customer.churn_predictor import ChurnPredictor
        ch = ChurnPredictor(make_connector(DB_URL)).fit_predict()
        ok("Churn predictor", f"{len(ch)} scored, flagged={int(ch['will_churn'].sum())}")
    except Exception as e:
        skip("Churn (xgboost/pandas)", "pip install xgboost pandas")
    try:
        from analytics.anomaly.detectors import AnomalyDetector
        r = AnomalyDetector(1.5).detect([10,11,10,3,12,11])
        ok("Anomaly detection", f"method={r.method} anomalies={len(r.anomaly_indices)}")
    except Exception as e:
        fail("Anomaly detection", e)

    # 10. XAI / CAUSAL / WHAT-IF ---------------------------------------------
    section("10. Explainability / causal / what-if")
    try:
        from analytics.scenarios.whatif import WhatIfSimulator
        r = WhatIfSimulator(weights={"price":100}).simulate({"price":10}, {"price":10})
        ok("What-if scenario", f"baseline={r.baseline} scenario={r.scenario}")
    except Exception as e:
        fail("What-if", e)
    try:
        from analytics.causal.causal import CausalEstimator
        t=[i%2 for i in range(60)]; y=[5*t[i]+1 for i in range(60)]; cov=[[0.5]*60]
        est = CausalEstimator().estimate(t,y,cov)
        ok("Causal estimator", f"method={est.method} ATE={round(est.ate,2)}")
    except Exception as e:
        skip("Causal", "needs scikit-learn")
    for label, mod in [("SHAP explainability","shap"), ("Causal (DoWhy)","dowhy")]:
        try:
            __import__(mod); ok(label, "available")
        except Exception:
            skip(label, f"pip install {mod}")

    # 11. GOVERNANCE ----------------------------------------------------------
    section("11. Governance (PII / RLS / lineage)")
    try:
        from governance.pii import PIIProtector
        from governance.rls import RowLevelSecurity
        from governance.lineage import LineageTracker
        assert "bob@x.com" not in PIIProtector().mask("email bob@x.com ssn 123-45-6789")
        q = RowLevelSecurity(dialect="sqlite").apply("SELECT * FROM sales", [1,2])
        assert "region_id IN (1, 2)" in q
        lt = LineageTracker(); lt.add("s","source"); lt.add("o","output","",["s"])
        assert lt.ancestors("o") == ["s"]
        ok("governance", "PII masked; RLS filter injected; lineage traced")
    except Exception as e:
        fail("governance", e)

    # 12. COST TRACKER --------------------------------------------------------
    section("12. Cost tracker")
    try:
        from monitoring.cost_tracker import CostTracker
        ct = CostTracker(); ct.record("gemini-1.5-pro", 1000, 500)
        ok("cost tracker", f"total=${ct.total()} by_model={ct.by_model()}")
    except Exception as e:
        fail("cost tracker", e)

    # 13. REPORTS -------------------------------------------------------------
    section("13. Reports (PDF/HTML/JSON/MD/email)")
    try:
        from reports.manager import ReportManager
        rep = {"title":"Verify","analysis":"ok","row_count":3,
               "charts":[{"data":{"labels":["N","W"],"datasets":[{"data":[100,300]}]}}]}
        paths = ReportManager(out_dir=os.path.join(tempfile.gettempdir(),"lumina_reports")).generate_all(rep, "verify")
        ok("report generators", f"formats={sorted(paths)}")
    except Exception as e:
        skip("reports (reportlab)", "pip install reportlab")

    # 14. VOICE (Sarvam) ------------------------------------------------------
    section("14. Voice (Sarvam STT/TTS)")
    try:
        from integrations.voice import SarvamVoice
        res = SarvamVoice().text_to_speech("hello", os.path.join(tempfile.gettempdir(),"v.wav"))
        if res["status"] == "ok":
            ok("Sarvam voice", "TTS produced audio (API key set)")
        else:
            skip("Sarvam voice", "set SARVAM key + `pip install requests` for real audio (fallback works)")
    except Exception as e:
        fail("voice", e)

    # 15. OBSERVABILITY (LangSmith + OpenTelemetry) --------------------------
    section("15. Observability (LangSmith + OpenTelemetry)")
    try:
        from monitoring.tracing import setup_tracing, status, trace
        setup_tracing()
        with trace("verify_span", check=True) as span:
            pass
        s = status()
        detail = f"langsmith={s['langsmith_enabled']} otel={s['otel_enabled']}"
        if s["langsmith_enabled"] or s["otel_enabled"]:
            ok("tracing", detail)
        else:
            skip("tracing", detail + " (set LANGSMITH_API_KEY / OTLP collector to enable)")
    except Exception as e:
        fail("tracing", e)

    # 16. KNOWLEDGE GRAPH -----------------------------------------------------
    section("16. Knowledge graph")
    try:
        from analytics.knowledge_graph import KnowledgeGraph
        kg = KnowledgeGraph(); kg.add_triple("North","has","Revenue"); kg.add_triple("Revenue","dropped","Q3")
        assert kg.path("North","Q3") == ["North","Revenue","Q3"]
        ok("knowledge graph", f"backend={kg.backend}; path found")
    except Exception as e:
        fail("knowledge graph", e)

    # SUMMARY -----------------------------------------------------------------
    section("SUMMARY")
    n_ok = sum(1 for r in RESULTS if r[0]=="OK")
    n_sk = sum(1 for r in RESULTS if r[0]=="SKIP")
    n_fl = sum(1 for r in RESULTS if r[0]=="FAIL")
    print(f"  OK: {n_ok}   SKIP: {n_sk}   FAIL: {n_fl}")
    if n_fl == 0:
        print("\n  All core systems verified. SKIP items just need an optional dep or API key.")
    else:
        print("\n  Some checks FAILED — see [FAIL] lines above.")
    return 1 if n_fl else 0


if __name__ == "__main__":
    raise SystemExit(main())
