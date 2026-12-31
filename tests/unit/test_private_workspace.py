"""HTTP boundary regression suite; Postgres RLS is tested separately in its real engine."""
import json
import unittest
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx

from api.routes.private_workspace import WorkspaceConfig, build_workspace_router


def uid(n):
    return str(UUID(int=n))


A, B, DATA = uid(1), uid(2), uid(5)
USER_A, USER_B = uid(11), uid(22)
URL = "https://fixture123.supabase.co"
KEY = "sb_publishable_fixture_only_not_a_real_key"
BASE = "/api/private/workspaces"


class Fixture:
    def __init__(self):
        self.calls = []
        self.revoke = False
        self.override = None

    def __call__(self, request):
        self.calls.append(request)
        token = request.headers.get("authorization")
        actor = {"Bearer a.token": USER_A, "Bearer b.token": USER_B,
                 "Bearer guest.token": USER_A}.get(token)
        assert request.url.host == "fixture123.supabase.co"
        assert request.headers["apikey"] == KEY
        if request.url.path == "/auth/v1/user":
            if not actor:
                return httpx.Response(401, json={"message": "raw authentication detail"})
            return httpx.Response(200, json={"id": actor, "role": "authenticated",
                                            "is_anonymous": token == "Bearer guest.token",
                                            "user_metadata": {"workspace_id": B}})
        assert request.headers["content-profile"] == "workspace_api"
        assert request.headers["accept-profile"] == "workspace_api"
        assert actor is not None
        if self.override:
            return self.override(request)
        visible = A if actor == USER_A else B
        params = json.loads(request.content)
        if self.revoke:
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/read_workspaces"):
            assert params == {}
            return httpx.Response(200, json=[{"workspace_id": visible,
                                              "organization_id": uid(101),
                                              "expires_at": None}])
        if params.get("p_workspace_id") != visible:
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/read_datasets"):
            return httpx.Response(200, json=[{"workspace_id": visible,
                                              "dataset_id": DATA, "revision": 1,
                                              "filename": "sales.csv"}])
        assert request.url.path.endswith("/read_total")
        if params["p_dataset_id"] != DATA or params["p_revision"] != 1:
            return httpx.Response(200, json=[])
        value, n = ("150.00", 2) if visible == A else ("900.00", 1)
        if params["p_region"] not in ("West", None):
            value, n = "0.00", 0
        return httpx.Response(200, json=[{"workspace_id": visible, "dataset_id": DATA,
             "revision": 1, "region": params["p_region"], "total": value, "row_count": n}])


class PrivateWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture()
        config = WorkspaceConfig(URL, KEY)
        self.app = FastAPI()
        self.app.include_router(build_workspace_router(
            config, lambda: httpx.Client(base_url=config.url,
                transport=httpx.MockTransport(self.fixture), follow_redirects=False)))
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()

    def request(self, method, path, user="a", **kwargs):
        headers = kwargs.pop("headers", {})
        return self.client.request(method, BASE + path, headers={
            **headers, "Authorization": f"Bearer {user}.token"}, **kwargs)

    def total(self, workspace=A, dataset=DATA, revision=1, user="a", region="West"):
        return self.request("POST", f"/{workspace}/datasets/{dataset}/versions/{revision}/total",
                            user, json={"region": region})

    def test_config_refuses_untrusted_hosts_and_elevated_keys(self):
        for url, key in [
            ("http://fixture123.supabase.co", KEY), ("https://evil.test", KEY),
            ("https://fixture123.supabase.co.evil.test", KEY),
            (URL + "/auth/v1", KEY), (URL + "?x=1", KEY),
            (URL, "sb_secret_not_allowed"), (URL, "legacy.jwt.key"),
        ]:
            with self.subTest(url=url, key=key), self.assertRaises(ValueError):
                WorkspaceConfig(url, key)

    def test_named_accounts_list_only_their_workspaces(self):
        for user, expected in [("a", A), ("b", B)]:
            res = self.request("GET", "", user)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["items"][0]["workspace_id"], expected)
            self.assertFalse(res.json()["truncated"])
            self.assertEqual(res.headers["cache-control"], "no-store")

    def test_missing_or_query_token_denied_before_network(self):
        self.assertEqual(self.client.get(BASE).status_code, 401)
        self.assertEqual(self.client.get(BASE + "?access_token=a.token").status_code, 401)
        self.assertEqual(self.client.get(BASE, headers={"X-Actor": USER_A}).status_code, 401)
        self.assertEqual(self.fixture.calls, [])

    def test_bad_token_has_no_rpc_and_no_upstream_details(self):
        res = self.request("GET", "", "forged")
        self.assertEqual(res.status_code, 401)
        self.assertNotIn("raw authentication detail", res.text)
        self.assertEqual([x.url.path for x in self.fixture.calls], ["/auth/v1/user"])

    def test_guest_does_not_reach_data_api(self):
        self.assertEqual(self.request("GET", "", "guest").status_code, 401)
        self.assertEqual(len(self.fixture.calls), 1)

    def test_same_dataset_id_yields_independent_exact_totals(self):
        for user, ws, total, n in [("a", A, "150.00", 2), ("b", B, "900.00", 1)]:
            res = self.total(workspace=ws, user=user)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json(), {"workspace_id": ws, "dataset_id": DATA,
                "revision": 1, "region": "West", "total": total, "row_count": n})
            self.assertEqual(res.headers["cache-control"], "no-store")
            self.assertEqual(self.fixture.calls[-1].headers["authorization"], f"Bearer {user}.token")

    def test_cross_workspace_and_missing_id_indistinguishable(self):
        for workspace, dataset, revision in [(B, DATA, 1), (A, uid(99), 1), (A, DATA, 3)]:
            res = self.total(workspace, dataset, revision)
            self.assertEqual(res.status_code, 404)
            self.assertEqual(res.json(), {"detail": "Dataset version unavailable"})

    def test_membership_revocation_has_no_cached_result(self):
        self.assertEqual(self.total().status_code, 200)
        self.fixture.revoke = True
        self.assertEqual(self.total().status_code, 404)
        self.assertEqual(self.request("GET", "").json()["items"], [])

    def test_dataset_list_explicit_workspace(self):
        self.assertEqual(self.request("GET", f"/{A}/datasets").json()["items"][0]["dataset_id"], DATA)
        self.assertEqual(self.request("GET", f"/{B}/datasets").json()["items"], [])

    def test_filter_is_exact_and_whitespace_trimmed(self):
        res = self.total(region=" West ")
        self.assertEqual(res.json()["total"], "150.00")
        self.assertEqual(res.json()["region"], "West")
        self.assertEqual(self.total(region="North").json()["row_count"], 0)
        self.assertEqual(self.total(region=None).status_code, 200)

    def test_unsafe_request_rejected_before_rpc(self):
        for region in [" ", "West\nEast", "X"*101]:
            self.assertEqual(self.total(region=region).status_code, 422)
        res = self.request("POST", f"/{A}/datasets/{DATA}/versions/1/total",
                           json={"region": "West", "actor_id": USER_B})
        self.assertEqual(res.status_code, 422)
        self.assertTrue(all(x.url.path == "/auth/v1/user" for x in self.fixture.calls))

    def test_wrong_scope_and_malformed_provider_result_fail_closed(self):
        for payload in [
            [{"workspace_id": B, "dataset_id": DATA, "revision": 1,
              "region": "West", "total": "900.00", "row_count": 1}],
            [{"workspace_id": A, "dataset_id": DATA, "revision": 1,
              "region": "West", "total": 150.0, "row_count": 2}],
            [{"workspace_id": A, "dataset_id": DATA, "revision": 1,
              "region": "West", "total": "150.00", "row_count": 0}],
            {"unexpected": "response"},
        ]:
            self.fixture.override = lambda _req: httpx.Response(200, json=payload)
            self.assertEqual(self.total().status_code, 503)

    def test_remote_failure_never_falls_back_to_sample(self):
        for status in [429, 500, 302]:
            self.fixture.override = lambda _req: httpx.Response(status,
                json={"message": "internal detail", "sample_total": 123})
            res = self.total()
            self.assertEqual(res.status_code, 503)
            self.assertNotIn("internal detail", res.text)

    def test_transport_failure_is_redacted(self):
        def fail(request):
            raise httpx.ConnectError("provider internal address", request=request)
        self.fixture.override = fail
        res = self.total()
        self.assertEqual(res.status_code, 503)
        self.assertNotIn("internal address", res.text)
