# Release checks for the single-worker SQLite service

## Before replacing a running container

1. Stop incoming traffic and all writers. Keep the old container until restoration is verified. Earlier Compose configurations stored /app/storage/lumina_system.db in the container layer. Recreating that container first can lose accounts, role assignments and history.
2. Stop the backend without removing it. Copy the entire /app/storage directory from the stopped container to a protected backup, including any SQLite sidecar files. Back up the business database and existing document, report, index and log volumes separately. Record the image digest and configuration.
3. Restore the storage root into the new lumina_system_data volume before starting the replacement. Preserve the existing nested volumes. Check SQLite integrity, account and session counts, file ownership and permissions in an isolated restore. Never overwrite a populated volume without reconciling its contents.
4. Follow SECURITY.md for signing keys, named users and access controls. Keep the gateway private behind TLS. Confirm the intended business database is mounted. A new sample volume can start empty.

## Validation

- In a clean disposable checkout run `python -m scripts.check_packaging` and `sh scripts/check_container.sh`. The second requires Docker, recent Compose with --no-env-resolution, Python 3 and build network access. It builds the root image and recreates an offline container with a temporary storage volume. With networking disabled at runtime, it checks offline RAG readiness, dependency consistency, login, member restrictions and a cited document search. A replacement container must retain the account, session and indexed document without another upload. The empty business database must report degraded on both starts. This expected test condition does not qualify a production database for release. Check full Compose routing and nested mounts separately in staging with synthetic data.
- Check /live for process availability and /ready for required services. A 503 blocks rollout. HTTP 200 with degraded status requires inspecting business_data and rag. Verify the expected sales totals, one authorized document lookup with citations, sign-in and role restrictions after recreation. Validate configured models separately before enabling AI features.
- Run `python -m scripts.benchmark_health --port 8000` against a dedicated local test server. Compare repeated runs on equivalent hardware. Record RSS, file descriptors and CPU during sustained representative traffic. Health latency cannot predict query or model throughput.
- Keep one worker. If recovery, data checks or permissions fail, stop traffic and restore the prior image with its matching database and volume snapshots. Recheck readiness and account access before reopening.

## Local measurements for phase 1.13

Python 3.11, production settings, one Uvicorn worker, sample sales, offline models. Each row represents 100 timed requests after one warm-up. All returned 200. Readiness reported degraded because RAG was unavailable.

| Endpoint | Clients | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| /live | 1 | 2.92 | 4.51 |
| /live | 8 | 14.41 | 33.58 |
| /ready | 1 | 5.37 | 10.05 |
| /ready | 8 | 37.55 | 66.99 |

Process RSS went from 197388 to 200508 KiB and open descriptors from 14 to 18. This short run cannot establish long-term stability. Removing the isolated system database produced 503 on /ready while /live stayed available. Restoring it returned /ready to 200 without restarting. Docker execution and full model capacity remain unverified.
