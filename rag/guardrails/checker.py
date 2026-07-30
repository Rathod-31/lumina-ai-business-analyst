"""RAG Guardrails and quality validation for Enterprise RAG.

Validates grounding, word overlap, hallucinated numbers, and answer completeness.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


class RAGGuardrails:
    """Post-generation quality checks for RAG pipeline outputs."""

    def check(self, question: str, answer: str, context: str, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Returns:
        {
            'grounded': True/False,
            'confidence': 0.0-1.0,
            'issues': ['list of issues if any'],
            'passed': True/False
        }
        """
        issues: List[str] = []

        # Check 1: Non-empty answer
        if not answer or len(answer.strip()) < 15:
            issues.append("Answer too short or empty")

        # Check 2: Grounding word overlap with context
        if context and answer:
            context_words = set(re.findall(r"\b\w+\b", context.lower()))
            answer_words = set(re.findall(r"\b\w+\b", answer.lower()))
            if answer_words:
                overlap = len(context_words & answer_words)
                ratio = overlap / float(len(answer_words))
                if ratio < 0.1:
                    issues.append(f"Low grounding ratio: only {ratio:.0%} word overlap with context")

        # Check 3: Check for "no information" phrases when context was provided
        no_info_phrases = [
            "i don't have", "no information", "not found", "cannot find", "don't know",
            "context does not contain",
        ]
        has_context = bool(context and len(context.strip()) > 100)
        says_no_info = any(phrase in answer.lower() for phrase in no_info_phrases)
        if has_context and says_no_info and len(chunks) >= 2:
            issues.append("Answer states information missing despite sufficient context chunks")

        # Check 4: Hallucinated currency figures
        answer_currency = set(re.findall(r"\$[\d,]+(?:\.\d+)?", answer))
        context_currency = set(re.findall(r"\$[\d,]+(?:\.\d+)?", context))
        hallucinated = answer_currency - context_currency
        if hallucinated:
            issues.append(f"Possible hallucinated currency amounts: {hallucinated}")

        confidence = max(0.0, min(1.0, 1.0 - len(issues) * 0.25))

        return {
            "grounded": len(issues) == 0,
            "confidence": round(confidence, 2),
            "issues": issues,
            "passed": len(issues) <= 1,
        }
