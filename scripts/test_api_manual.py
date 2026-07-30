import requests
import json

BASE_URL = "http://127.0.0.1:8080"

# Login first
login_response = requests.post(
    f"{BASE_URL}/api/auth/login",
    json={"username": "testuser", "password": "Test1234!"}
)

token = login_response.json()["access_token"]
print(f"Token: {token[:50]}...")
print()

# Now call analysis
print("Calling /api/analysis...")
print("Wait 10-30 seconds...")
print()

analysis_response = requests.post(
    f"{BASE_URL}/api/analysis",
    headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    },
    json={
        "question": "Why did North region sales drop in Q3?",
        "session_id": "test-session-001"
    }
)

print(f"Status Code: {analysis_response.status_code}")
print()
print("Response:")
print(json.dumps(analysis_response.json(), indent=2))

