"""Standalone test script for 12-Stage Enterprise RAG Pipeline."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rag.pipeline.enterprise_pipeline import EnterpriseRAGPipeline

print("=== 12-STAGE ENTERPRISE RAG PIPELINE TEST ===")

# Test LLM function simulating grounded answer generation
def mock_llm_fn(prompt: str) -> str:
    return "In Q3 2025 tests, the RAG accuracy reached 96.4% faithfulness and total query latency averaged 340 milliseconds per document: rag_strategy_2025.md."

# Instantiate pipeline with LLM function
pipeline = EnterpriseRAGPipeline(llm_fn=mock_llm_fn)

# Test Document content
test_doc = """
# Lumina Enterprise RAG Strategy 2025

## Executive Summary
The Enterprise RAG Pipeline in Lumina AI Business Analyst utilizes a 12-stage architecture.
Key components include multi-format parsing, semantic chunking, ChromaDB vector storage, hybrid retrieval with Reciprocal Rank Fusion (RRF), CrossEncoder re-ranking, and grounded answer generation.

## Performance & Benchmarks
In Q3 2025 tests, the RAG accuracy reached 96.4% faithfulness and 94.2% answer relevancy across 500 enterprise queries.
Total query latency averaged 340 milliseconds with zero hallucinated figures.

## Supported Formats
Lumina supports PDF, TXT, CSV, MD, DOCX, JSON, and HTML documents with multi-parser fallbacks.
"""

print("\n1. Indexing test document...")
chunks_count = pipeline.index_bytes(test_doc.encode("utf-8"), "rag_strategy_2025.md")
print(f"   Chunks Indexed: {chunks_count}")

print("\n2. Querying RAG Pipeline: 'What is the accuracy and latency of the RAG pipeline in Q3 2025?'...")
res = pipeline.run("What is the accuracy and latency of the RAG pipeline in Q3 2025?")

print("\n=== PIPELINE OUTPUT ===")
print(f"Answer:\n{res.answer}\n")
print(f"Grounded: {res.grounded}")
print(f"Confidence: {res.confidence}")
print(f"Chunks Used: {res.num_chunks}")
print(f"Sources: {res.sources}")
print(f"Citations: {res.citations}")
print(f"Ragas Eval Scores: {res.eval_scores}")

assert res.grounded is True
assert res.confidence >= 0.7
assert len(res.citations) > 0

print("\n[SUCCESS] ENTERPRISE RAG PIPELINE VERIFICATION PASSED PERFECTLY!")
