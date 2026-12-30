#!/bin/sh
# Run from a clean checkout on an isolated Docker host. No published ports.
set -eu
python3 -m scripts.check_packaging
docker compose --env-file /dev/null config --no-interpolate --no-env-resolution --quiet
image=$(docker build -q -f Dockerfile .)
volume=$(docker volume create)
container=''
cleanup() {
    if [ -n "$container" ]; then docker rm -f "$container" >/dev/null; fi
    docker volume rm "$volume" >/dev/null
}
trap cleanup EXIT
export JWT_SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
export PROBE_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
start() {
    container=$(docker run -d --network none -e APP_ENV=production -e DEBUG=false \
        -e JWT_SECRET -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 -e ANONYMIZED_TELEMETRY=False \
        -v "$volume:/app/storage" "$image")
    for attempt in $(seq 1 60); do
        if docker exec "$container" curl -fs --max-time 5 http://127.0.0.1:8000/ready; then
            docker exec "$container" curl -fs --max-time 5 http://127.0.0.1:8000/live
            docker exec "$container" curl -fsI --max-time 5 http://127.0.0.1:8000/health
            return
        fi
        if [ "$(docker inspect -f '{{.State.Running}}' "$container")" != true ]; then break; fi
        sleep 2
    done
    docker logs --tail 30 "$container" >&2
    exit 1
}
probe() {
    docker exec -i -e PROBE_PASSWORD "$container" python - "$1" <<'PY'
import os
import sys

import httpx
from api.access import provision
from database import system_db as db

first = sys.argv[1] == "first"
password = os.environ["PROBE_PASSWORD"]
with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30, trust_env=False) as client:
    ready = client.get("/ready").raise_for_status().json()
    assert ready["status"] == "degraded" and ready["components"]["business_data"] is False
    assert ready["components"]["rag"] is True, "Offline RAG unavailable"
    assert client.get("/api/auth/options").json()["registration"] is False
    if first:
        provision("probe_user", "member", password)
        db.db_save_session("probe", "probe_user", "probe", {"value": 42})
    session = db.db_get_session("probe")
    assert session["user"] == "probe_user" and session["state"] == {"value": 42}
    token = client.post("/api/auth/login", json={"username": "probe_user", "password": password})
    client.headers["Authorization"] = "Bearer " + token.raise_for_status().json()["access_token"]
    assert client.get("/api/auth/me").raise_for_status().json()["role"] == "member"
    # One signed session must reflect both assignment and revocation immediately.
    provision("probe_user", "analyst")
    assert client.get("/api/auth/me").raise_for_status().json()["role"] == "analyst"
    provision("probe_user", "member")
    assert client.get("/api/auth/me").raise_for_status().json()["role"] == "member"
    denied = client.post("/api/mcp/execute", json={"tool_name": "sales_summary",
                                                  "arguments": {"question": "Show revenue by region"}})
    assert denied.status_code == 403
    if first:
        upload = client.post("/api/documents", files={"file": ("probe.txt", b"West budget INR 4930.")})
        assert upload.raise_for_status().json()["indexed"]
    search = client.post("/api/mcp/execute", json={"tool_name": "document_search",
                                                  "arguments": {"question": "What is the West budget?"}})
    result = search.raise_for_status().json()["result"]
    assert result["verification"] == "evidence_checked" and "4930" in result["analysis"]
    assert result["citations"][0]["source"] == "probe.txt"
print("Offline readiness, session, login, role and citation checks passed.")
PY
}
start
docker exec "$container" python -m pip check
probe first
docker stop "$container" >/dev/null
docker rm "$container" >/dev/null
container=''
start
probe restored
echo "Container recreation preserved the test session and document."
