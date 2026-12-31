"""Exercise the actual browser client against local FastAPI with a fake Supabase."""
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "unit")]
from api.staging import workspace_app, WorkspaceConfig
from test_private_workspace import Fixture, URL, KEY, A, B, DATA


def check():
    fixture = Fixture()
    config = WorkspaceConfig(URL, KEY)
    versions = {A: 1, B: 1}

    def respond(request):
        if request.url.path != '/rest/v1/rpc/change_dataset':
            return fixture(request)
        p = json.loads(request.content)
        ws = {'Bearer a.token': A, 'Bearer b.token': B}[request.headers['authorization']]
        if (p['p_workspace_id'] != ws or p['p_expected'] != versions.get(ws)
                or p['p_dataset_id'] != DATA):
            return httpx.Response(200, json=[])
        if p['p_operation'] == 'save':
            assert p['p_rows'] == [['West', '12.50']]
            versions[ws] += 1
            revision = versions[ws]
        else:
            assert p['p_operation'] == 'delete' and p['p_rows'] is None
            revision = versions.pop(ws)
        return httpx.Response(200, json=[dict(workspace_id=ws, dataset_id=DATA,
                                             revision=revision, filename='sales.csv')])

    def client():
        return httpx.Client(base_url=URL, transport=httpx.MockTransport(respond))

    with tempfile.TemporaryDirectory() as tmp, patch.object(config, "client", client), socket.socket() as sock:
        root = Path(tmp)
        (root / "_next").mkdir()
        for filename in ("index.html", "private.html"):
            (root / filename).touch()
        app = workspace_app(config, root)
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("Local API did not start")
            subprocess.run(["node", "--experimental-strip-types", "staging/test_bridge.mjs",
                            str(sock.getsockname()[1])], cwd=ROOT, timeout=25, check=True)
            assert not versions
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    check()
