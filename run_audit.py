import sys
import urllib.request
import json
from pathlib import Path

out_lines = []

def log(msg=""):
    out_lines.append(str(msg))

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
    req = urllib.request.Request("http://127.0.0.1:8080/auth/login", data=json.dumps({"username":"guest","password":"guest"}).encode(), headers={"Content-Type":"application/json"})
    res = urllib.request.urlopen(req)
    token = json.loads(res.read().decode())["access_token"]
    
    test_content = """Transformers are a type of neural network architecture introduced in the paper 'Attention Is All You Need' by Vaswani et al. in 2017. They use self-attention mechanisms instead of recurrence. The key innovation is the multi-head attention mechanism that allows the model to attend to different parts of the input simultaneously. BERT, GPT, and T5 are all based on the transformer architecture. LangChain is a framework for building applications with large language models. It provides tools for prompt management, chains, agents, and memory. LangChain supports multiple LLM providers including OpenAI, Groq, Google, and Ollama."""

    boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="test_rag.txt"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
        f"{test_content}\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")

    req_up = urllib.request.Request("http://127.0.0.1:8080/api/documents", data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Authorization": f"Bearer {token}"
    })
    res_up = urllib.request.urlopen(req_up)
    up_json = json.loads(res_up.read().decode())
    log(f"Upload Status: {res_up.status}")
    log(json.dumps(up_json, indent=2))

    from api.main import _RAG_PIPELINE
    store = getattr(_RAG_PIPELINE, 'store', None)
    if store:
        data = getattr(store, '_data', {})
        log(f"\nTotal chunks in store after upload: {len(data)}")
        for i, (k, v) in enumerate(list(data.items())[:3]):
            txt = (v.text if hasattr(v, 'text') else str(v))[:100]
            log(f"  Chunk {i+1}: {txt}...")
except Exception as e:
    log(f"Test 4/5 Exception: {e}")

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
except Exception as e:
    log(f"Test 6 Exception: {e}")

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
    log(f"Test 7 Exception: {e}")

log("\n=== TEST 8: Full /api/analysis RAG Question ===")
try:
    req_ask = urllib.request.Request("http://127.0.0.1:8080/api/analysis", data=json.dumps({
        "question": "What does the uploaded document say about transformers?",
        "session_id": "rag_test_audit_1"
    }).encode(), headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}"
    })
    res_ask = urllib.request.urlopen(req_ask)
    resp_json = json.loads(res_ask.read().decode())
    log(f"Route: {resp_json.get('route')}")
    log(f"Analysis: {resp_json.get('analysis')[:300]}")
    log(f"Citations: {json.dumps(resp_json.get('citations', []), indent=2)}")
except Exception as e:
    log(f"Test 8 Exception: {e}")

Path("audit_results.txt").write_text("\n".join(out_lines), encoding="utf-8")
print("SUCCESS: Written audit_results.txt")
