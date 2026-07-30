"""
Test script for validating GET /api/documents/{doc_id} details & chunk preview endpoint.
"""
import sys
import requests
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from api.security import create_access_token

def test_doc_details():
    print("=" * 80)
    print("TESTING GET /api/documents/{doc_id} ENDPOINT")
    print("=" * 80)

    token = create_access_token("admin")
    headers = {"Authorization": f"Bearer {token}"}
    base_url = "http://127.0.0.1:8080"

    # Upload test doc
    test_file_path = ROOT / "sample_data" / "synthetic_rag_docs" / "lumina_architecture.txt"
    files = {"file": ("lumina_architecture.txt", test_file_path.read_bytes(), "text/plain")}
    
    # Upload
    res_up = requests.post(f"{base_url}/api/documents", headers=headers, files=files)
    if res_up.status_code == 409:
        print("Doc already uploaded, listing docs...")
        res_list = requests.get(f"{base_url}/api/documents", headers=headers)
        doc_id = res_list.json()[0]["id"]
    else:
        doc_id = res_up.json()["id"]

    print(f"[test] Fetching details for doc_id={doc_id}...")
    res = requests.get(f"{base_url}/api/documents/{doc_id}", headers=headers)
    print(f"Status Code: {res.status_code}")
    data = res.json()
    print(f"Filename: {data.get('filename')}")
    print(f"Chunk Count: {data.get('chunk_count')}")
    print(f"Content Preview Length: {len(data.get('content_preview', ''))} chars")
    print(f"Sample Chunks: {len(data.get('chunks_preview', []))}")

    if res.status_code == 200 and len(data.get("chunks_preview", [])) > 0:
        print("\nGET /api/documents/{doc_id} PREVIEW TEST PASSED!")
    else:
        print("\nTEST FAILED!")

if __name__ == "__main__":
    test_doc_details()
