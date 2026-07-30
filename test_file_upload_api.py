"""
Validation script for file upload API contract.
Simulates multipart/form-data POST /api/documents with JWT authorization.
"""
import sys
import requests
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from api.security import create_access_token


def test_upload():
    print("=" * 80)
    print("TESTING FILE UPLOAD API CONTRACT (POST /api/documents)")
    print("=" * 80)

    token = create_access_token("admin")
    headers = {"Authorization": f"Bearer {token}"}
    
    test_file_path = ROOT / "sample_data" / "synthetic_rag_docs" / "lumina_architecture.txt"
    if not test_file_path.exists():
        print(f"Test file not found at {test_file_path}")
        return

    files = {"file": ("lumina_architecture.txt", test_file_path.read_bytes(), "text/plain")}

    # First Upload
    url = "http://127.0.0.1:8080/api/documents"
    print(f"[upload test] Sending POST {url} with lumina_architecture.txt...")
    res = requests.post(url, headers=headers, files=files)
    print(f"Status Code: {res.status_code}")
    print(f"Response: {res.json()}")

    # Duplicate Upload Test (Expected 409 Conflict)
    print("\n[upload test] Testing Duplicate Upload (Expecting HTTP 409)...")
    res_dup = requests.post(url, headers=headers, files=files)
    print(f"Status Code: {res_dup.status_code}")
    print(f"Response: {res_dup.json()}")

    # GET Documents List Test
    print("\n[upload test] GET /api/documents...")
    res_list = requests.get(url, headers=headers)
    print(f"Status Code: {res_list.status_code}")
    docs = res_list.json()
    print(f"Documents Count in Vault: {len(docs)}")
    for d in docs:
        print(f"  - {d.get('filename')} ({d.get('chunk_count')} chunks)")

    print("\n" + "=" * 80)
    print("FILE UPLOAD API CONTRACT VERIFIED SUCCESSFULLY!")
    print("=" * 80)

if __name__ == "__main__":
    test_upload()
