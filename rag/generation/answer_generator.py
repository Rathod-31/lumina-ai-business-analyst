"""RAG Answer Generator for Enterprise RAG.

Generates strictly grounded answers with system prompt enforcement and citations.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional


class RAGAnswerGenerator:
    """Generate answers using retrieved context with strict grounding."""

    SYSTEM_PROMPT = """You are Lumina AI, an intelligent business analyst assistant.

STRICT RULES:
1. ONLY answer based on the provided CONTEXT below.
2. Do NOT use any external knowledge or make up information.
3. If the context doesn't contain enough information to answer the question, say: "I don't have enough information in the uploaded documents to answer this question. Try uploading relevant documents or rephrasing your question."
4. ALWAYS cite which source document your answer comes from.
5. Use specific quotes, numbers, and data from the context when possible.
6. Format your answer with markdown for readability.
7. Be concise, precise, and complete. Don't repeat the question."""

    def __init__(self, llm_fn: Callable[[str], str]):
        """llm_fn: callable(prompt) -> str"""
        self.llm_fn = llm_fn

    def generate(self, question: str, context: str, intent: str = "factual") -> str:
        """Generate grounded answer from context."""
        if not context or len(context.strip()) < 30:
            return (
                "I don't have any relevant information in the uploaded documents to answer this question. "
                "Please upload relevant documents first."
            )

        intent_instruction = {
            "factual": "Give a direct, factual answer with source citations.",
            "summary": "Provide a comprehensive summary based on the context.",
            "comparison": "Compare and contrast the items mentioned in the context.",
            "list": "List all relevant items clearly based on the context.",
        }

        prompt = (
            f"{self.SYSTEM_PROMPT}\n\n"
            f"Intent: {intent_instruction.get(intent, intent_instruction['factual'])}\n\n"
            f"=== CONTEXT FROM UPLOADED DOCUMENTS ===\n"
            f"{context}\n"
            f"=== END CONTEXT ===\n\n"
            f"User Question: {question}\n\n"
            f"Answer (based ONLY on the documents above):"
        )

        try:
            answer = self.llm_fn(prompt)
            return answer.strip() if answer else "I couldn't generate an answer from the context."
        except Exception as e:
            return f"Error generating answer: {e}"
