#!/bin/sh
# Run from a clean checkout on an isolated Docker host. No published ports.
set -eu
python3 -m scripts.check_packaging
docker compose --env-file /dev/null config --no-interpolate --no-env-resolution --quiet
image=$(docker build -q -f Dockerfile .)
volume=$(docker volume create)
container=''
project=lumina_check_$(python3 -c 'import secrets;print(secrets.token_hex(8))')
work=$(mktemp -d)
compose() {
    docker compose --env-file /dev/null -p "$project" -f "$work/compose.json" "$@"
}
snapshot=''
candidate() {
    docker compose --env-file /dev/null -p "${project}_restore" -f "$work/compose.json" "$@"
}
cleanup() {
    if [ -n "$snapshot" ]; then
        candidate down --volumes --timeout 10
        docker volume rm "$snapshot" >/dev/null
    fi
    if [ -s "$work/compose.json" ]; then
        compose down --volumes --timeout 10
    fi
    if [ -n "$container" ]; then docker rm -f "$container" >/dev/null 2>&1 || true; fi
    docker image rm "$project:probe" >/dev/null 2>&1 || true
    rm -f "$work/source.json" "$work/compose.json" "$work/gateway.log"
    rm -f "$work/probe.key" "$work/probe.crt" "$work/staging.conf"
    rmdir "$work"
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
    docker exec -i -e PROBE_PASSWORD "${3:-$container}" python - "$1" "${2:-direct}" <<'PY'
import os
import sys

import httpx
from api.access import provision
from database import system_db as db

first = sys.argv[1] == "first"
password = os.environ["PROBE_PASSWORD"]
import ssl
tls = sys.argv[2] == "staging"
gateway = tls or sys.argv[2] == "gateway"
url = "http://nginx" if gateway else "http://127.0.0.1:8000"
verify = True
if tls:
    url = "https://nginx"
    verify = ssl.create_default_context(cafile="/tmp/probe.crt")
    with httpx.Client(trust_env=False, timeout=10) as plain:
        redirect = plain.get("http://nginx/live?transport=test")
        assert redirect.status_code == 308
        assert redirect.headers["location"] == "https://nginx/live?transport=test"
        try:
            plain.get(url + "/live")
        except httpx.ConnectError as exc:
            assert "CERTIFICATE_VERIFY_FAILED" in str(exc)
        else:
            raise AssertionError("Unexpected trust for ephemeral certificate")
with httpx.Client(base_url=url, timeout=30, trust_env=False, verify=verify) as client:
    if tls:
        with client.stream("GET", "/live") as response:
            response.raise_for_status()
            connection = response.extensions["network_stream"].get_extra_info("ssl_object")
            assert connection.version() in {"TLSv1.2", "TLSv1.3"}
            print("Staging redirect, certificate trust and HTTPS verified", connection.version())
    if gateway:
        from pathlib import Path
        from sample_data.generate import generate
        from scripts.benchmark_analysis import QUESTIONS, expected_rows, valid
        from config.settings import settings
        assert settings.APP_ENV == ("staging" if tls else "production") and not settings.DEBUG

        page = client.get("/pages/ask.html").raise_for_status()
        assert "nginx" in page.headers["server"].lower() and "Lumina" in page.text
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/live", params={"probe": "lumina_private_probe"}).json()["status"] == "alive"
        assert client.head("/health").is_success
        assert settings.business_path == Path("/app/sample_data/business.sqlite3")
        if first:
            assert client.get("/ready").raise_for_status().json()["components"]["business_data"] is False
            assert generate()["counts"]["sales"] == 1000
        expected = expected_rows(settings.business_path)
        for folder in ("chromadb", "logs", "reports"):
            marker = Path("/app/storage") / folder / ".compose-probe"
            if first:
                marker.write_text("persistent")
            assert marker.read_text() == "persistent"
    ready = client.get("/ready").raise_for_status().json()
    assert ready["status"] == ("ok" if gateway else "degraded")
    assert ready["components"]["business_data"] is gateway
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
    if gateway:
        for kind, question in QUESTIONS.items():
            answer = client.post("/api/analysis", json={"question": question}).raise_for_status().json()
            assert valid(answer, kind, expected), f"Incorrect {kind} answer"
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
    if gateway:
        files = list(Path("/app/storage/documents").glob("*_probe.txt"))
        assert len(files) == 1 and files[0].read_bytes() == b"West budget INR 4930."
        print("Nginx, authenticated analysis, nested mounts and original upload verified:", sys.argv[1])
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

# Reuse the tested image without publishing any host ports or sharing production volumes.
docker rm -f "$container" >/dev/null
container=''
docker tag "$image" "$project:probe"
docker compose --env-file /dev/null -p "$project" -f docker-compose.yml config \
    --no-env-resolution --format json > "$work/source.json"
check_gateway() {
    for stage in first restored; do
        compose up -d --no-build --wait --wait-timeout 180
        compose exec -T nginx nginx -t
        probe "$stage" "$1" "$(compose ps -q backend)"
        compose logs --no-color nginx > "$work/gateway.log"
        grep -q 'GET /live HTTP' "$work/gateway.log"
        if grep -q 'lumina_private_probe' "$work/gateway.log"; then
            echo "Gateway logged query parameters" >&2
            exit 1
        fi
        echo "Gateway logged the request without its query string."
        if [ "$stage" = first ]; then compose down --timeout 10; fi
    done
    echo "Compose gateway and storage checks passed across recreation."
}

python3 -m scripts.compose_probe "$project:probe" < "$work/source.json" > "$work/compose.json"
check_gateway gateway
compose down --volumes --timeout 10

# Separate staging data and temporary certificate. Only Nginx receives the key.
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=nginx \
    -addext "subjectAltName=DNS:nginx" -keyout "$work/probe.key" -out "$work/probe.crt"
chmod 644 "$work/probe.crt"
python3 -m scripts.compose_probe "$project:probe" --staging "$work" \
    < "$work/source.json" > "$work/compose.json"
check_gateway staging

# Preserve the original stack, including its image and private volumes.
original=$(compose ps -q backend)
compose stop --timeout 30
snapshot=$(docker volume create)
docker run --rm --network none --volumes-from "$original:ro" \
    -v "$snapshot:/backup" "$image" python -m scripts.recovery backup /backup/baseline

# Fresh Compose project, no published ports, backup mounted read-only.
candidate run --rm -T --no-deps -v "$snapshot:/backup:ro" backend \
    python -m scripts.recovery restore /backup/baseline
candidate up -d --no-build --wait --wait-timeout 180
replacement=$(candidate ps -q backend)
test "$original" != "$replacement"
probe recovered staging "$replacement"
echo "Fresh-volume restore passed over HTTPS."

# Simulate a bad release changing a synthetic report in the candidate only.
candidate exec -T backend sh -ec 'echo changed > /app/storage/reports/.compose-probe'
if candidate exec -T backend grep -qx persistent /app/storage/reports/.compose-probe; then
    echo "Candidate fault was not detected" >&2
    exit 1
fi
candidate exec -T backend grep -qx changed /app/storage/reports/.compose-probe
candidate stop --timeout 30
compose up -d --no-build --no-recreate --wait --wait-timeout 180
test "$(compose ps -q backend)" = "$original"
probe rollback staging "$original"
docker run --rm --network none -v "$snapshot:/backup:ro" "$image" \
    python -m scripts.recovery verify /backup/baseline
echo "Rollback to the original container and volumes passed over HTTPS."
