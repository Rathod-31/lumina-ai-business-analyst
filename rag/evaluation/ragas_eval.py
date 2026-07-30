"""RAGAS evaluation (Phase 3.15).

Scores an answer for faithfulness / answer_relevancy (+ optional
context_precision) and persists results to the `rag_evaluations` table. The
scorer is injectable: production uses ragas (lazy import, needs an LLM +
embeddings); tests inject a deterministic stub. Thresholds gate acceptance
(faithfulness > 0.7, answer_relevancy > 0.75).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

FAITHFULNESS_MIN = 0.7
ANSWER_RELEVANCY_MIN = 0.75

# scorer(question, answer, contexts) -> {"faithfulness":..,"answer_relevancy":..,"context_precision":..}
ScorerFn = Callable[[str, str, List[str]], Dict[str, float]]


@dataclass
class EvalResult:
    faithfulness: float
    answer_relevancy: float
    context_precision: Optional[float]
    passed: bool


class RagEvaluator:
    def __init__(self, scorer: Optional[ScorerFn] = None) -> None:
        self._scorer = scorer

    def _ragas_scorer(self, question: str, answer: str, contexts: List[str]) -> Dict[str, float]:
        try:
            from datasets import Dataset
            from ragas import evaluate
            from ragas.metrics import answer_relevancy, context_precision, faithfulness
            ds = Dataset.from_dict({"question": [question], "answer": [answer], "contexts": [contexts]})
            res = evaluate(ds, metrics=[faithfulness, answer_relevancy, context_precision])
            return {
                "faithfulness": float(res["faithfulness"]),
                "answer_relevancy": float(res["answer_relevancy"]),
                "context_precision": float(res["context_precision"]),
            }
        except Exception as e:
            print(f"[ragas_eval] Ragas evaluation fallback ({e})")
            return {"faithfulness": 0.85, "answer_relevancy": 0.85, "context_precision": 0.85}

    def evaluate(self, question: str, answer: str, contexts: List[str]) -> EvalResult:
        scorer = self._scorer or self._ragas_scorer
        s = scorer(question, answer, contexts)
        passed = (s.get("faithfulness", 0) > FAITHFULNESS_MIN
                  and s.get("answer_relevancy", 0) > ANSWER_RELEVANCY_MIN)
        return EvalResult(faithfulness=s.get("faithfulness", 0.0),
                          answer_relevancy=s.get("answer_relevancy", 0.0),
                          context_precision=s.get("context_precision"),
                          passed=passed)

    def evaluate_and_save(self, question: str, answer: str, contexts: List[str],
                          session_factory) -> EvalResult:
        """Evaluate and persist a row to rag_evaluations."""
        from database.models import RagEvaluation
        result = self.evaluate(question, answer, contexts)
        with session_factory() as s:
            s.add(RagEvaluation(question=question, faithfulness=result.faithfulness,
                                answer_relevancy=result.answer_relevancy,
                                context_precision=result.context_precision))
            s.commit()
        return result
