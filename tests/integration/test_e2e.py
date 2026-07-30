"""End-to-end integration test (Phase 9.7): 10 questions through the full flow."""
from reports.manager import ReportManager
from rag.evaluation.ragas_eval import RagEvaluator, FAITHFULNESS_MIN, ANSWER_RELEVANCY_MIN

QUESTIONS = [
    "What is total revenue by region?",
    "How many customers are there?",
    "Show revenue by product",
    "What is the average deal size?",
    "Total units sold by region",
    "Why did North revenue drop in Q3?",
    "Explain the outlook from the report",
    "Compare revenue by region and explain why",
    "Which region has the highest revenue?",
    "Show order count by customer",
]


def test_ten_questions_all_produce_reports(orchestrator):
    ok = 0
    for i, q in enumerate(QUESTIONS):
        st = orchestrator.run(q, thread_id=f"e2e-{i}")
        assert "report" in st and st["route"] in ("sql_only", "rag_only", "both")
        if st.get("results") or st.get("citations"):
            ok += 1
    assert ok >= 8  # most questions yield data or citations


def test_all_five_report_formats(orchestrator, tmp_path):
    st = orchestrator.run("total revenue by region", thread_id="rep")
    mgr = ReportManager(out_dir=str(tmp_path))
    paths = mgr.generate_all(st["report"], basename="e2e")
    assert {"pdf", "html", "json", "markdown"}.issubset(set(paths))

    import os
    for p in paths.values():
        assert os.path.getsize(p) > 0


def test_ragas_threshold_stub():
    ev = RagEvaluator(scorer=lambda q, a, c: {"faithfulness": 0.82,
                                              "answer_relevancy": 0.80, "context_precision": 0.9})
    r = ev.evaluate("q", "North fell in Q3", ["North Q3 dip context"])
    assert r.faithfulness > FAITHFULNESS_MIN and r.answer_relevancy > ANSWER_RELEVANCY_MIN and r.passed
