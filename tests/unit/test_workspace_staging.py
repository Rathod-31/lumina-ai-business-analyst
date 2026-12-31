import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.staging import WorkspaceConfig, create_app, workspace_app


class StagingTest(unittest.TestCase):
    def test_fail_closed(self):
        for env in ({}, {"APP_ENV":"production", "WORKSPACE_READ_ENABLED":"true"},
                    {"APP_ENV":"staging"}):
            with patch.dict(os.environ, env, clear=True), self.assertRaises(RuntimeError):
                create_app()

    def test_export_and_auth_boundary(self):
        config = WorkspaceConfig("https://fixture.supabase.co", "sb_publishable_fixture_only_example")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(RuntimeError):
                workspace_app(config, root)
            (root / "_next").mkdir()
            for name in ("index.html", "private.html", "_next/main.js", "other.txt"):
                (root / name).write_text(name)
            with TestClient(workspace_app(config, root)) as client:
                self.assertEqual(client.get("/healthz").json()["environment"], "staging")
                self.assertEqual(client.get("/private").text, "private.html")
                self.assertEqual(client.get("/").text, "index.html")
                self.assertEqual(client.get("/_next/main.js").text, "_next/main.js")
                for path in ("/docs", "/openapi.json", "/other.txt", "/api/query"):
                    self.assertEqual(client.get(path).status_code, 404)
                response = client.get("/api/private/workspaces", headers={"Origin":"https://example.org"})
                self.assertEqual(response.status_code, 401)
                self.assertNotIn("access-control-allow-origin", response.headers)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertIn("connect-src 'self' " + config.url, response.headers["content-security-policy"])
