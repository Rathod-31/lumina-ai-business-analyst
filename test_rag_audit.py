import sys
import requests
import json
from pathlib import Path

out = []
def log(msg=""):
    print(msg)
    out.append(str(msg))

log("=== TEST 1 & 2: sentence-transformers & Embedding Function ===")
try:
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer('all-MiniLM-L6-v2')
    vec = model.encode('Hello world').tolist()
    log("sentence-transformers installed: YES (all-MiniLM-L6-v2)")
    log(f"Real 384-dim embeddings working. Dim: {len(vec)}")
    log(f"First 5 values: {vec[:5]}")
except Exception as e:
    log(f"sentence-transformers FAILED: {e}")

log("\n=== TEST 3: RAG Pipeline Initialization ===")
try:
    from api.main import _RAG_PIPELINE, _StubRAGPipeline
    if _RAG_PIPELINE is None:
        log("RAG PIPELINE IS NONE — not initialized!")
    elif isinstance(_RAG_PIPELINE, _StubRAGPipeline):
        log("RAG PIPELINE IS STUB — not real!")
    else:
        log(f"RAG pipeline type: {type(_RAG_PIPELINE)}")
        store = getattr(_RAG_PIPELINE, 'store', None)
        if store:
            data = getattr(store, '_data', {})
            log(f"Vector store has {len(data)} chunks indexed")
        else:
            log("No store found on pipeline")
except Exception as e:
    log(f"Test 3 failed: {e}")

log("\n=== TEST 4 & 5: Uploading Test Document & Checking Store ===")
try:
    token_res = requests.post("http://127.0.0.1:8080/auth/login", json={"username": "guest", "password": "guest"})
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    test_content = """Transformers are a type of neural network architecture introduced in the paper 'Attention Is All You Need' by Vaswani et al. in 2017. They use self-attention mechanisms instead of recurrence. The key innovation is the multi-head attention mechanism that allows the model to attend to different parts of the input simultaneously. BERT, GPT, and T5 are all based on the transformer architecture. LangChain is a framework for building applications with large language models. It provides tools for prompt management, chains, agents, and memory. LangChain supports multiple LLM providers including OpenAI, Groq, Google, and Ollama."""

    files = {"file": ("test_rag.txt", test_content.encode("utf-8"), "text/plain")}
    upload_res = requests.post("http://127.0.0.1:8080/api/documents", headers=headers, files=files)
    log(f"Upload Response: {upload_res.status_code}\n{json.dumps(upload_res.json(), indent=2)}")

    from api.main import _RAG_PIPELINE
    store = getattr(_RAG_PIPELINE, 'store', None)
    if store:
        data = getattr(store, '_data', {})
        log(f"\nTotal chunks in store after upload: {len(data)}")
        for i, (k, v) in enumerate(list(data.items())[:3]):
            txt = v.get('text', v.get('content', 'N/A'))[:100]
            log(f"  Chunk {i+1}: {txt}...")
except Exception as e:
    log(f"Test 4/5 Error: {e}")

log("\n=== TEST 6: Test Retrieval Directly ===")
try:
    if _RAG_PIPELINE:
        result = _RAG_PIPELINE.run("What are transformers?")
        log(f"Answer: {getattr(result, 'answer', 'N/A')[:200]}")
        log(f"Citations count: {len(getattr(result, 'citations', []))}")
        log(f"Grounded: {getattr(result, 'grounded', False)}")
        log(f"Num chunks: {getattr(result, 'num_chunks', 0)}")
        for c in getattr(result, 'citations', [])[:3]:
            log(f"  Source: {c.get('source', '?')} Score: {c.get('score', 0)}")
    else:
        log("PIPELINE IS NONE")
except Exception as e:
    log(f"Test 6 Error: {e}")

log("\n=== TEST 7: PlannerAgent Routing ===")
try:
    from agents.agents import PlannerAgent
    planner = PlannerAgent()
    test_questions = [
        "What are transformers in AI?",
        "What does the document say about LangChain?",
        "Summarize the uploaded document",
        "What is total revenue by region?",
        "Tell me about the transformer architecture",
        "According to the file, what is self-attention?",
    ]
    for q in test_questions:
        state = {"question": q}
        res = planner.run(state)
        log(f"Q: {q:50} -> Route: {res['route']}")
except Exception as e:
    log(f"Test 7 Error: {e}")

log("\n=== TEST 8: Full /api/analysis RAG Question ===")
try:
    ask_res = requests.post("http://127.0.0.1:8080/api/analysis", headers=headers, json={
        "question": "What does the uploaded document say about transformers?",
        "session_id": "rag_test_audit_1"
    })
    log(f"Analysis API Response Code: {ask_res.status_code}")
    resp_json = ask_res.json()
    log(f"Route: {resp_json.get('route')}")
    log(f"Analysis: {resp_json.get('analysis')[:300]}")
    log(f"Citations: {json.dumps(resp_json.get('citations', []), indent=2)}")
except Exception as e:
    log(f"Test 8 Error: {e}")

with open("rag_audit_out.log", "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("DONE WRITING LOG TO rag_audit_out.log")
