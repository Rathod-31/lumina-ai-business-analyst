#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test "$APP_ENV" = staging
test "$WORKSPACE_READ_ENABLED" = true
python -m pip install -r staging/requirements.txt
python - <<'PY'
from api.routes.private_workspace import WorkspaceConfig
import os, re
WorkspaceConfig(os.environ['SUPABASE_URL'], os.environ['SUPABASE_PUBLISHABLE_KEY'])
if not re.fullmatch(r'https://[a-z0-9-]+\.onrender\.com',os.environ['RENDER_EXTERNAL_URL']):
    raise SystemExit("Expected the assigned Render HTTPS origin")
PY
python -m unittest discover -s tests/unit -p 'test_private_workspace.py'
python -m unittest discover -s tests/unit -p 'test_workspace_staging.py'
python -m unittest discover -s tests/unit -p 'test_workspace_csv.py'
python staging/test_bridge.py
cd web
npm ci --include=dev --no-audit --no-fund
npm test
export NEXT_PUBLIC_SUPABASE_URL="${SUPABASE_URL%/}"
export NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY="$SUPABASE_PUBLISHABLE_KEY"
export NEXT_PUBLIC_WORKSPACE_API="$RENDER_EXTERNAL_URL"
export NEXT_PUBLIC_STAGING_ONLY=true
export NEXT_TELEMETRY_DISABLED=1
npm run build
test -s out/private.html
