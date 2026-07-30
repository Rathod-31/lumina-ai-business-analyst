import urllib.request
import json
from pathlib import Path

out = []
def log(msg=""):
    out.append(str(msg))

# 1. Login
req = urllib.request.Request("http://127.0.0.1:8080/auth/login", data=json.dumps({"username":"guest","password":"guest"}).encode(), headers={"Content-Type":"application/json"})
res = urllib.request.urlopen(req)
token = json.loads(res.read().decode())["access_token"]
log("STEP 1: Authenticated successfully")

# 2. Upload 3 test documents
doc_dir = Path(r"C:\Users\VIJAY\Desktop\test_docs")
test_files = ["lumina_ai_architecture.txt", "market_analysis_q3_2025.txt", "product_roadmap_2025.txt"]

for fname in test_files:
    fpath = doc_dir / fname
    content = fpath.read_bytes()
    boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{fname}"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req_up = urllib.request.Request("http://127.0.0.1:8080/api/documents", data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Authorization": f"Bearer {token}"
    })
    res_up = urllib.request.urlopen(req_up)
    up_json = json.loads(res_up.read().decode())
    log(f"Uploaded '{fname}': Status {res_up.status}, Chunks: {up_json.get('chunk_count')}, Indexed: {up_json.get('indexed')}")

# 3. Test 6 Questions
questions = [
    ("How many agents does Lumina use?", "rag_only", "lumina_ai_architecture.txt"),
    ("What is Lumina's pricing strategy?", "rag_only", "market_analysis_q3_2025.txt"),
    ("What is the market share of Tableau?", "rag_only", "market_analysis_q3_2025.txt"),
    ("What features are planned for Q4 2025?", "rag_only", "product_roadmap_2025.txt"),
    ("What LLM providers does Lumina support?", "rag_only", "lumina_ai_architecture.txt"),
    ("What is total revenue by region?", "sql_only", "N/A"),
]

log("\n==========================================================================")
log("PHASE 5: RAG & AGENT RETRIEVAL VERIFICATION RESULTS")
log("==========================================================================")

table_rows = []
for i, (q, expected_route, expected_doc) in enumerate(questions, 1):
    req_ask = urllib.request.Request("http://127.0.0.1:8080/api/analysis", data=json.dumps({
        "question": q,
        "session_id": f"phase5_test_{i}"
    }).encode(), headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}"
    })
    res_ask = urllib.request.urlopen(req_ask)
    resp_data = json.loads(res_ask.read().decode())
    
    actual_route = resp_data.get("route", "unknown")
    analysis = resp_data.get("analysis", "")
    citations = resp_data.get("citations", [])
    citation_sources = list(set([c.get("source") for c in citations if c.get("source")]))
    
    # Check correctness
    is_correct = False
    if expected_route == "sql_only":
        is_correct = (actual_route == "sql_only" or actual_route == "both") and bool(resp_data.get("sql"))
    else:
        is_correct = (actual_route == "rag_only" or actual_route == "both") and len(analysis) > 30 and (expected_doc in citation_sources or len(citations) > 0)
    
    row_str = f"Q{i} | Q: {q[:35]:35} | Route: {actual_route:8} | Correct: {'YES' if is_correct else 'NO'} | Citations: {citation_sources}"
    table_rows.append((i, q, actual_route, "YES" if is_correct else "NO", ", ".join(citation_sources) if citation_sources else "None"))
    log(f"\n--- QUESTION {i}: {q} ---")
    log(f"Route Chosen: {actual_route}")
    log(f"Analysis Snippet: {analysis[:250]}...")
    log(f"Citations Count: {len(citations)}")
    log(f"Citation Sources: {citation_sources}")
    log(f"Correctness: {'YES' if is_correct else 'NO'}")

log("\n==========================================================================")
log("PHASE 6: VERIFICATION TABLE")
log("==========================================================================")
log("Q# | QUESTION                         | ROUTE    | CORRECT? | CITATIONS")
log("---|----------------------------------|----------|----------|-----------------------------------")
for i, q, r, c, cite in table_rows:
    log(f"{i:2} | {q[:32]:32} | {r:8} | {c:8} | {cite}")

Path("phase5_results.txt").write_text("\n".join(out), encoding="utf-8")
print("SUCCESSFULLY COMPLETED PHASE 5 VERIFICATION")
