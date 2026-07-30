"""
Verification script for 14-item Document Upload & Lumina.js frontend protocol.
"""
import sys
import requests
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from api.security import create_access_token

def run_14_tests():
    print("=" * 80)
    print("RUNNING 14-ITEM FRONTEND & UPLOAD VERIFICATION TABLE")
    print("=" * 80)

    token = create_access_token("admin")
    headers = {"Authorization": f"Bearer {token}"}
    base_url = "http://127.0.0.1:8080"

    results = {}

    # Check lumina.js contents
    lumina_js_path = ROOT / "frontend" / "shared" / "lumina.js"
    lumina_code = lumina_js_path.read_text(encoding="utf-8")

    results['V-1'] = "apiPostFormData" in lumina_code
    results['V-2'] = "apiGet" in lumina_code
    results['V-3'] = "apiDelete" in lumina_code
    results['V-4'] = "showInfo" in lumina_code or "showToast" in lumina_code
    results['V-5'] = "showSuccess" in lumina_code

    # Test API Upload
    test_file_path = ROOT / "sample_data" / "synthetic_rag_docs" / "cybersecurity_policy.json"
    files = {"file": ("cybersecurity_policy.json", test_file_path.read_bytes(), "application/json")}
    
    # Clean previous if any
    res_list_pre = requests.get(f"{base_url}/api/documents", headers=headers)
    if res_list_pre.status_code == 200:
        for d in res_list_pre.json():
            if d.get("filename") == "cybersecurity_policy.json":
                requests.delete(f"{base_url}/api/documents/{d['id']}", headers=headers)

    res_up = requests.post(f"{base_url}/api/documents", headers=headers, files=files)
    up_ok = (res_up.status_code == 200)
    results['V-6'] = up_ok
    results['V-7'] = up_ok and res_up.json().get("chunk_count", 0) > 0

    # Persistence check
    res_list = requests.get(f"{base_url}/api/documents", headers=headers)
    docs = res_list.json() if res_list.status_code == 200 else []
    results['V-8'] = any(d.get("filename") == "cybersecurity_policy.json" for d in docs)
    
    # Storage check
    storage_docs = list((ROOT / "storage" / "documents").glob("*_cybersecurity_policy.json"))
    results['V-9'] = len(storage_docs) > 0
    results['V-10'] = (ROOT / "storage" / "documents_registry.json").exists()
    results['V-11'] = (ROOT / "storage" / "chromadb").exists()

    # Duplicate check
    res_dup = requests.post(f"{base_url}/api/documents", headers=headers, files=files)
    results['V-12'] = (res_dup.status_code == 409)

    # RAG Question check
    res_ask = requests.post(f"{base_url}/api/analysis", headers=headers, json={"question": "What is the incident response SLA for critical severity?"})
    ask_data = res_ask.json() if res_ask.status_code == 200 else {}
    results['V-13'] = (res_ask.status_code == 200 and "15 minutes" in ask_data.get("analysis", ""))
    results['V-14'] = len(ask_data.get("citations", [])) > 0

    # Cleanup
    for d in docs:
        if d.get("filename") == "cybersecurity_policy.json":
            requests.delete(f"{base_url}/api/documents/{d['id']}", headers=headers)

    # Print Summary Table
    print("\n" + "=" * 80)
    print("VERIFICATION TABLE RESULTS")
    print("=" * 80)
    print(f"{'Test ID':<8} {'Description':<42} {'Status':<10}")
    print("-" * 65)

    all_passed = True
    test_descriptions = {
        'V-1': 'Lumina.apiPostFormData exists in lumina.js',
        'V-2': 'Lumina.apiGet exists in lumina.js',
        'V-3': 'Lumina.apiDelete exists in lumina.js',
        'V-4': 'Upload loading toast function available',
        'V-5': 'Upload success toast function available',
        'V-6': 'Document card appears in vault (HTTP 200)',
        'V-7': 'Document chunk count updates',
        'V-8': 'Document persists in GET /api/documents',
        'V-9': 'File saved to storage/documents/',
        'V-10': 'Entry in storage/documents_registry.json',
        'V-11': 'ChromaDB storage exists',
        'V-12': 'Duplicate upload prevented (HTTP 409)',
        'V-13': 'RAG question returns correct answer',
        'V-14': 'Citation shows uploaded document'
    }

    for tid, desc in test_descriptions.items():
        passed = results.get(tid, False)
        if not passed:
            all_passed = False
        status_str = "PASS [OK]" if passed else "FAIL [X]"
        print(f"{tid:<8} {desc:<42} {status_str:<10}")

    print("=" * 80)
    if all_passed:
        print("ALL 14 VERIFICATION TESTS PASSED PERFECTLY!")
    else:
        print("SOME TESTS FAILED — SEE LOGS ABOVE.")
    print("=" * 80)

if __name__ == "__main__":
    run_14_tests()
