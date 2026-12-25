#!/bin/sh
# Run from a clean checkout on an isolated Docker host. No published ports.
set -eu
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
start() {
    container=$(docker run -d --network none -e APP_ENV=production -e DEBUG=false \
        -e JWT_SECRET -e HF_HUB_OFFLINE=1 -v "$volume:/app/storage" "$image")
    for attempt in $(seq 1 60); do
        if docker exec "$container" curl -fs --max-time 5 http://127.0.0.1:8000/ready; then
            docker exec "$container" curl -fs --max-time 5 http://127.0.0.1:8000/live
            # Empty sales data is expected in an unseeded image. Missing RAG is a failure.
            docker exec "$container" curl -fs --max-time 5 http://127.0.0.1:8000/ready |
                python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)["components"]["rag"] is True else "RAG unavailable")'
            return
        fi
        sleep 2
    done
    docker logs --tail 30 "$container" >&2
    exit 1
}
start
docker exec "$container" python -m pip check
docker exec "$container" python -c 'from database import system_db as db; db.db_save_session("probe","synthetic","probe",{})'
docker stop "$container" >/dev/null
docker rm "$container" >/dev/null
container=''
start
docker exec "$container" python -c 'from database import system_db as db; assert db.db_get_session("probe")["user"] == "synthetic"'
echo "Container recreation preserved the test session."
