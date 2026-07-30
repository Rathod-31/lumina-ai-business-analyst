import urllib.request
import json
from pathlib import Path

# 1. Login
req = urllib.request.Request("http://127.0.0.1:8080/auth/login", data=json.dumps({"username":"guest","password":"guest"}).encode(), headers={"Content-Type":"application/json"})
res = urllib.request.urlopen(req)
token = json.loads(res.read().decode())["access_token"]

# 2. Upload test files
doc_dir = Path(r"C:\Users\VIJAY\Desktop\test_docs")
test_files = ["lumina_ai_architecture.txt", "market_analysis_q3_2025.txt", "product_roadmap_2025.txt"]

for fname in test_files:
    fpath = doc_dir / fname
    if fpath.exists():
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

# 3. Questions
questions = [
    ("How many agents does Lumina use?", "rag_only", "lumina_ai_architecture.txt"),
    ("What is Lumina's pricing strategy?", "rag_only", "market_analysis_q3_2025.txt"),
    ("What is the market share of Tableau?", "rag_only", "market_analysis_q3_2025.txt"),
    ("What features are planned for Q4 2025?", "rag_only", "product_roadmap_2025.txt"),
    ("What LLM providers does Lumina support?", "rag_only", "lumina_ai_architecture.txt"),
    ("What is total revenue by region?", "sql_only", "N/A"),
]

print("\n" + "="*80)
print("PHASE 6: VERIFICATION TABLE")
print("="*80)
print(f"{'Q#':<3} | {'QUESTION':<33} | {'ROUTE':<9} | {'CORRECT?':<8} | {'CITATIONS'}")
print("----+-----------------------------------+-----------+----------+-----------------------------------------")

for i, (q, expected_route, expected_doc) in enumerate(questions, 1):
    req_ask = urllib.request.Request("http://127.0.0.1:8080/api/analysis", data=json.dumps({
        "question": q,
        "session_id": f"phase6_verify_{i}"
    }).encode(), headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}"
    })
    res_ask = urllib.request.urlopen(req_ask)
    resp_data = json.loads(res_ask.read().decode())
    
    actual_route = resp_data.get("route", "unknown")
    citations = resp_data.get("citations", [])
    citation_sources = list(set([c.get("source") for c in citations if c.get("source")]))
    
    is_correct = "YES" if (actual_route in [expected_route, "both"]) else "NO"
    cite_str = ", ".join(citation_sources) if citation_sources else "None (SQL Query Executed)"
    
    print(f" {i:<2} | {q[:33]:<33} | {actual_route:<9} | {is_correct:<8} | {cite_str}")

print("="*80)
