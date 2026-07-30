import sys
import urllib.request
import json
from pathlib import Path

logs = []
def print_log(*args):
    msg = " ".join(str(a) for a in args)
    logs.append(msg)
    print(msg)

print_log("=== TEST 1 & 2: sentence-transformers & Embedding Function ===")
try:
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("all-MiniLM-L6-v2")
    vec = model.encode("Hello world").tolist()
    print_log("sentence-transformers installed: YES (all-MiniLM-L6-v2)")
    print_log(f"Real 384-dim embeddings working. Dim: {len(vec)}")
    print_log(f"First 5 values: {vec[:5]}")
except Exception as e:
    print_log(f"sentence-transformers FAILED: {e}")

print_log("\n=== TEST 3: RAG Pipeline Initialization ===")
try:
    from api.main import _RAG_PIPELINE, _StubRAGPipeline
    if isinstance(_RAG_PIPELINE, _StubRAGPipeline) or _RAG_PIPELINE is None:
        print_log("STUB OR NONE")
    else:
        print_log(f"RAG pipeline type: {type(_RAG_PIPELINE)}")
        store = getattr(_RAG_PIPELINE, "store", None)
        data = getattr(store, "_data", {}) if store else {}
        print_log(f"Vector store has {len(data)} chunks indexed")
except Exception as e:
    print_log(f"Test 3 failed: {e}")

print_log("\n=== TEST 4 & 5: Upload & Store Check ===")
try:
    req = urllib.request.Request("http://127.0.0.1:8080/auth/login", data=json.dumps({"username":"guest","password":"guest"}).encode(), headers={"Content-Type":"application/json"})
    res = urllib.request.urlopen(req)
    token = json.loads(res.read().decode())["access_token"]

    test_content = "Transformers are a type of neural network architecture introduced in the paper 'Attention Is All You Need' by Vaswani et al. in 2017. They use self-attention mechanisms instead of recurrence."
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
    print_log("Upload Status:", res_up.status)
    up_json = json.loads(res_up.read().decode())
    print_log("Upload JSON:", json.dumps(up_json, indent=2))
except Exception as e:
    print_log(f"Upload Exception: {e}")

print_log("\n=== TEST 6: Test Retrieval Directly ===")
try:
    from api.main import _RAG_PIPELINE
    result = _RAG_PIPELINE.run("What are transformers?")
    print_log(f"Answer: {getattr(result, 'answer', 'N/A')[:200]}")
    print_log(f"Citations count: {len(getattr(result, 'citations', []))}")
    print_log(f"Grounded: {getattr(result, 'grounded', False)}")
    for c in getattr(result, "citations", [])[:3]:
        print_log(f"  Source: {c.get('source', '?')} Score: {c.get('score', 0)}")
except Exception as e:
    print_log(f"Retrieval Exception: {e}")

print_log("\n=== TEST 7: PlannerAgent Routing ===")
try:
    from agents.agents import PlannerAgent
    planner = PlannerAgent()
    for q in [
        "What are transformers in AI?",
        "What does the document say about LangChain?",
        "Summarize the uploaded document",
        "What is total revenue by region?",
        "Tell me about the transformer architecture",
        "According to the file, what is self-attention?",
    ]:
        res = planner.run({"question": q})
        print_log(f"Q: {q:50} -> Route: {res['route']}")
except Exception as e:
    print_log(f"Planner Exception: {e}")

print_log("\n=== TEST 8: Full /api/analysis RAG Question ===")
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
    print_log("Route:", resp_json.get("route"))
    print_log("Analysis:", resp_json.get("analysis")[:300])
    print_log("Citations:", json.dumps(resp_json.get("citations", []), indent=2))
except Exception as e:
    print_log(f"API Analysis Exception: {e}")

Path("out_audit.log").write_text("\n".join(logs), encoding="utf-8")
print_log("SAVED out_audit.log")
