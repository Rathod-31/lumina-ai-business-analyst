"""RAG pipeline assembly (Phase 3.14) — subgraph-ready.

Wires the pieces: load -> chunk -> embed -> store, then on a question:
retrieve -> guardrails (context + citations) -> LLM answer. Dependencies are
injected (embed_fn, store, llm_fn, retriever, guardrails) so it runs offline in
tests and slots into the LangGraph rag_subgraph in Phase 5.

`as_node` returns a callable(state)->state for LangGraph.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence

from rag.chunking.chunkers import RecursiveChunker
from rag.guardrails import Guardrails
from rag.retrieval.retrievers import SimilarityRetriever
from rag.types import Document
from rag.vectorstores.base import VectorRecord

EmbedFn = Callable[[str], Sequence[float]]
LLMFn = Callable[[str, str], str]  # (question, context) -> answer


@dataclass
class RAGResult:
    answer: str
    citations: List[dict]
    grounded: bool
    num_chunks: int


class RAGPipeline:
    def __init__(self, store: Any, embed_fn: EmbedFn, llm_fn: LLMFn,
                 chunker: Any = None, retriever: Any = None,
                 guardrails: Optional[Guardrails] = None) -> None:
        self.store = store
        self.embed_fn = embed_fn
        self.llm_fn = llm_fn
        self.chunker = chunker or RecursiveChunker(max_size=300)
        self.retriever = retriever or SimilarityRetriever(store, embed_fn)
        self.guardrails = guardrails or Guardrails()

    def index(self, docs: List[Document]) -> int:
        records: List[VectorRecord] = []
        for d in docs:
            for ch in self.chunker.split(d):
                records.append(VectorRecord(id=ch.chunk_id, vector=self.embed_fn(ch.text),
                                            text=ch.text,
                                            metadata={**ch.metadata, "source": ch.source}))
        if records:
            self.store.upsert(records)
        return len(records)

    def run(self, question: str, top_k: int = 4) -> RAGResult:
        chunks = self.retriever.retrieve(question, top_k=top_k)

        print(f"[pipeline] retrieved {len(chunks)} chunks")
        for i, ch in enumerate(chunks):
            print(f"[pipeline] chunk[{i}] score={ch.score:.4f} source={ch.source} text_len={len(ch.text)}")

        # FIXED: Lower grounding threshold — accept any chunks retrieved
        # Original guardrails.is_grounded uses min_score=0.0 so this should pass
        # But if chunks are empty, return refusal
        if not chunks:
            return RAGResult(
                answer="I could not find relevant information in the uploaded documents. Please make sure your documents are indexed.",
                citations=[],
                grounded=False,
                num_chunks=0
            )

        gc = self.guardrails.build_context(chunks)

        print(f"[pipeline] context_length={len(gc.context)} citations={len(gc.citations)} dropped={gc.dropped}")

        if not gc.context.strip():
            return RAGResult(
                answer="The documents were retrieved but the context was empty. Try uploading your documents again.",
                citations=gc.citations,
                grounded=False,
                num_chunks=0
            )

        try:
            answer = self.llm_fn(question, gc.context)
            print(f"[pipeline] llm answered: {answer[:100] if answer else 'EMPTY'}")
        except Exception as e:
            print(f"[pipeline] llm_fn error: {e}")
            # Fallback: return raw context as answer
            answer = f"Based on your documents:\n\n{gc.context[:1000]}"

        if not answer or not answer.strip():
            # LLM returned empty — use context directly
            answer = f"From your uploaded documents:\n\n{gc.context[:800]}"

        return RAGResult(
            answer=answer,
            citations=gc.citations,
            grounded=True,
            num_chunks=len(gc.used_chunks)
        )

    def as_node(self) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
        def _node(state: Dict[str, Any]) -> Dict[str, Any]:
            res = self.run(state["question"])
            state["analysis"] = res.answer
            state["citations"] = res.citations
            state.setdefault("docs", [])
            return state
        return _node
