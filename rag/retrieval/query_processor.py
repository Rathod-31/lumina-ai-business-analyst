"""Query Processor for Enterprise RAG.

Extracts intent, keywords, source filters, and expands query terms.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


class QueryProcessor:
    """Understand and expand user queries for higher retrieval recall and precision."""

    def process(self, question: str) -> Dict[str, Any]:
        """Returns:
        {
            'original': 'user question',
            'expanded': 'expanded query with synonyms',
            'keywords': ['key', 'terms'],
            'intent': 'factual|summary|comparison|list',
            'filters': {'source': 'filename'} or None
        }
        """
        q_lower = question.lower()

        # 1. Detect intent
        intent = "factual"
        if any(w in q_lower for w in ["summarize", "summary", "overview", "brief", "synopsis"]):
            intent = "summary"
        elif any(w in q_lower for w in ["compare", "difference", "versus", "vs", "contrast"]):
            intent = "comparison"
        elif any(w in q_lower for w in ["list", "what are", "how many", "all", "enumerate"]):
            intent = "list"

        # 2. Extract keywords (filtering stop words)
        stop_words = {
            "the", "a", "an", "is", "are", "was", "were", "what", "how", "why", "when",
            "where", "who", "do", "does", "did", "can", "could", "should", "would", "will",
            "about", "from", "in", "on", "at", "to", "for", "of", "with", "by", "this",
            "that", "these", "those", "my", "your", "our", "tell", "me", "please", "i",
            "we", "they", "document", "file", "report", "paper", "say", "says",
        }

        words = re.findall(r"\b\w+\b", q_lower)
        keywords = [w for w in words if w not in stop_words and len(w) > 2]

        # 3. Check for source-specific filters
        filters = None
        source_patterns = [
            r'from (?:the )?(?:file |document |doc )?["\']?([\w\-.]+\.[\w]{2,4})["\']?',
            r'in (?:the )?(?:file |document |doc )?["\']?([\w\-.]+\.[\w]{2,4})["\']?',
            r'(?:file|document|doc) ["\']?([\w\-.]+\.[\w]{2,4})["\']?',
        ]
        for pattern in source_patterns:
            match = re.search(pattern, q_lower)
            if match:
                filters = {"source": match.group(1)}
                break

        # 4. Query Expansion
        expanded = question
        expansions = {
            "llm": "large language model LLM",
            "rag": "retrieval augmented generation RAG",
            "ml": "machine learning ML",
            "ai": "artificial intelligence AI",
            "nlp": "natural language processing NLP",
            "db": "database DB",
            "q3": "third quarter Q3 Q-3",
            "q4": "fourth quarter Q4 Q-4",
            "revenue": "revenue sales earnings turnover",
        }
        for abbr, expansion in expansions.items():
            if abbr in q_lower.split():
                expanded += f" ({expansion})"

        return {
            "original": question,
            "expanded": expanded,
            "keywords": keywords,
            "intent": intent,
            "filters": filters,
        }
