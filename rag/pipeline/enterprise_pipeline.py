"""Enterprise RAG Pipeline Orchestrator (12-Stage Pipeline).

Orchestrates:
1. Multi-format Ingestion (DocumentParser)
2. Text Preprocessing (TextPreprocessor)
3. Intelligent Chunking (SmartChunker)
4. Embedding Generation (EmbeddingManager)
5. Vector Storage (ChromaVectorStore)
6. Query Understanding (QueryProcessor)
7. Hybrid Retrieval (HybridRetriever with RRF)
8. Re-Ranking (ReRanker with CrossEncoder)
9. Context Assembly (ContextBuilder)
10. Grounded Answer Generation (RAGAnswerGenerator)
11. Guardrails & Validation (RAGGuardrails)
12. Evaluation (RagEvaluator)
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional

from rag.chunking.smart_chunker import SmartChunker
from rag.embeddings.embedder import EmbeddingManager
from rag.evaluation.ragas_eval import RagEvaluator
from rag.generation.answer_generator import RAGAnswerGenerator
from rag.generation.context_builder import ContextBuilder
from rag.guardrails.checker import RAGGuardrails
from rag.ingestion.parsers import DocumentParser
from rag.ingestion.preprocessor import TextPreprocessor
from rag.retrieval.hybrid_retriever import HybridRetriever
from rag.retrieval.query_processor import QueryProcessor
from rag.retrieval.reranker import ReRanker
from rag.vectorstores.chroma_store import ChromaVectorStore


class EnterpriseRAGPipeline:
    """Complete 12-stage Enterprise RAG Pipeline."""

    def __init__(
        self,
        embedder: Optional[Any] = None,
        vector_store: Optional[Any] = None,
        llm_fn: Optional[Callable[[str], str]] = None,
        reranker: Optional[Any] = None,
    ):
        self.parser = DocumentParser()
        self.preprocessor = TextPreprocessor()
        self.chunker = SmartChunker(max_chunk_size=800, overlap=150)
        self.embedder = embedder or EmbeddingManager()
        self.store = vector_store or ChromaVectorStore()
        self.query_processor = QueryProcessor()
        self.retriever = HybridRetriever(self.store, self.embedder)
        self.reranker = reranker or ReRanker(llm_fn=llm_fn)
        self.context_builder = ContextBuilder()

        def _fallback_llm(prompt: str) -> str:
            return "LLM generator not initialized."

        self.llm_fn = llm_fn or _fallback_llm
        self.answer_generator = RAGAnswerGenerator(llm_fn=self.llm_fn)
        self.guardrails = RAGGuardrails()
        self.evaluator = RagEvaluator()

    def index_bytes(self, content: bytes, filename: str) -> int:
        """Parse raw file bytes, clean, chunk, embed, and store in vector store."""
        print(f"[enterprise_rag] Stage 1 & 2: Parsing and preprocessing '{filename}'...")
        parsed = self.parser.parse(content, filename)
        raw_text = parsed.get("text", "")
        clean_text = self.preprocessor.process(raw_text)

        if not clean_text or len(clean_text.strip()) < 10:
            print(f"[enterprise_rag] Warning: '{filename}' produced empty preprocessed text.")
            return 0

        print(f"[enterprise_rag] Stage 3: Intelligent chunking '{filename}'...")
        base_metadata = parsed.get("metadata", {})
        chunks = self.chunker.chunk(clean_text, metadata=base_metadata)

        if not chunks:
            return 0

        print(f"[enterprise_rag] Stage 4: Embedding generation for {len(chunks)} chunks...")
        texts = [c["text"] for c in chunks]
        embeddings = self.embedder.embed_batch(texts)

        print(f"[enterprise_rag] Stage 5: Adding {len(chunks)} chunks to vector store...")
        indexed_count = self.store.add(chunks, embeddings)
        return indexed_count

    def index(self, docs: Any) -> int:
        """Legacy interface compatible with Document objects or list of dicts."""
        total_chunks = 0
        if not isinstance(docs, list):
            docs = [docs]

        for doc in docs:
            content = getattr(doc, "content", None) or getattr(doc, "page_content", None)
            source = getattr(doc, "source", None) or "document.txt"
            if isinstance(doc, dict):
                content = doc.get("content", doc.get("text", ""))
                source = doc.get("source", doc.get("metadata", {}).get("source", "document.txt"))

            if isinstance(content, str):
                raw_bytes = content.encode("utf-8", errors="ignore")
            elif isinstance(content, bytes):
                raw_bytes = content
            else:
                continue

            total_chunks += self.index_bytes(raw_bytes, source)

        return total_chunks

    def run(self, question: str, top_k: int = 5) -> SimpleNamespace:
        """Run the full 12-stage RAG retrieval, re-ranking, generation, and validation pipeline."""
        print(f"[enterprise_rag] Querying: '{question}'")

        # Stage 6: Query Understanding
        query_info = self.query_processor.process(question)

        # Stage 7: Hybrid Retrieval (Semantic + Keyword + RRF)
        candidate_chunks = self.retriever.retrieve(query_info, top_k=20)

        # Stage 8: Re-Ranking (CrossEncoder / Score)
        ranked_chunks = self.reranker.rerank(question, candidate_chunks, top_k=top_k)

        # Stage 9: Context Assembly & Citations
        context = self.context_builder.build(ranked_chunks, max_tokens=3000)
        citations = self.context_builder.build_citations(ranked_chunks)

        # Stage 10: Grounded Answer Generation
        answer = self.answer_generator.generate(
            question=question,
            context=context,
            intent=query_info.get("intent", "factual"),
        )

        # Stage 11: Guardrails & Quality Validation
        guard_result = self.guardrails.check(
            question=question,
            answer=answer,
            context=context,
            chunks=ranked_chunks,
        )

        # Stage 12: Ragas Evaluation
        contexts_str_list = [c["text"] for c in ranked_chunks]
        eval_result = self.evaluator.evaluate(question, answer, contexts_str_list)

        sources = list({c.get("metadata", {}).get("source", "Unknown") for c in ranked_chunks})

        print(
            f"[enterprise_rag] Success: answer_len={len(answer)} "
            f"chunks={len(ranked_chunks)} grounded={guard_result['grounded']} "
            f"confidence={guard_result['confidence']}"
        )

        return SimpleNamespace(
            answer=answer,
            citations=citations,
            grounded=guard_result["grounded"],
            confidence=guard_result["confidence"],
            num_chunks=len(ranked_chunks),
            sources=sources,
            route="rag_only",
            eval_scores={
                "faithfulness": eval_result.faithfulness,
                "answer_relevancy": eval_result.answer_relevancy,
                "passed": eval_result.passed,
            },
            guardrail_issues=guard_result.get("issues", []),
        )
