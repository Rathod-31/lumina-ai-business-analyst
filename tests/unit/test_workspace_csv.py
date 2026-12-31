import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx

from api.routes.workspace_csv import parse_sales, LIMIT
from api.routes.private_workspace import WorkspaceConfig, build_workspace_router
if __package__:
    from .test_private_workspace import A, B, DATA, BASE, URL, KEY, Fixture
else:  # unittest discovery from tests/unit in the staging build
    from test_private_workspace import A, B, DATA, BASE, URL, KEY, Fixture


class CSVTests(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.payloads = []

        def respond(req):
            import json
            self.assertEqual(req.url.path, '/rest/v1/rpc/change_dataset')
            p = json.loads(req.content)
            self.payloads.append(p)
            if p['p_workspace_id'] != A:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[dict(workspace_id=A, dataset_id=DATA,
                revision=p['p_expected'] + int(p['p_operation']=='save'), filename='sales.csv')])

        self.fixture.override = respond
        app = FastAPI()
        app.include_router(build_workspace_router(WorkspaceConfig(URL, KEY),
            lambda: httpx.Client(base_url=URL, transport=httpx.MockTransport(self.fixture)), writes=True))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = {'authorization':'Bearer a.token', 'x-filename':'sales.csv','content-type':'text/csv'}
        self.body = b'\xef\xbb\xbfRegion,Amount\r\n"West, coast",-1.20\r\nEast,0\r\n'

    def post(self, data=None, ws=A, **headers):
        return self.client.post(f'{BASE}/{ws}/csv', headers=self.headers | headers,
                                content=self.body if data is None else data)

    def test_new_version_and_delete(self):
        self.assertEqual(self.post().json()['revision'], 1)
        self.assertEqual(self.payloads[0]['p_rows'], [['West, coast','-1.20'],['East','0']])
        self.assertNotIn('owner_id',self.payloads[0])
        self.assertEqual(self.post(**{'x-dataset':DATA,'x-revision':'1'}).json()['revision'],2)
        r=self.client.delete(f'{BASE}/{A}/datasets/{DATA}/revisions/2', headers=self.headers)
        self.assertEqual(r.json()['revision'],2)
        self.assertEqual(self.payloads[-1]['p_operation'],'delete')
        self.assertIsNone(self.payloads[-1]['p_rows'])

    def test_invalid_rows_never_reach_storage(self):
        for row in [b'',b'X,1.234',b'X,NaN',b'X,1e3',b'X,1,2',b'=X,1',b'X,',b'\xff,1',
                    b'A\0,2',b'"X,10',b'X,12345678901234567',b'X,1\n\n',b'X'*101+b',1']:
            self.assertEqual(self.post(b'region,amount\n'+row).status_code,422,row)
        self.assertEqual(self.post(b'name,amount\na,1').status_code,422)
        self.assertFalse(self.payloads)

    def test_bounds(self):
        self.assertEqual(self.post(b'a'*(LIMIT+1)).status_code,413)
        raw=b'region,amount\n'+b'x,1\n'*10000
        self.assertEqual(len(parse_sales(raw)),10000)
        self.assertEqual(self.post(raw+b'x,1').status_code,413)
        self.assertFalse(self.payloads)

    def test_headers(self):
        for h in [{'x-filename':'../sales.csv'},{'x-filename':'x.xls'},{'x-revision':'1'},
                  {'x-dataset':DATA},{'content-type':'application/json'},{'content-encoding':'gzip'}]:
            self.assertEqual(self.post(**h).status_code,422)
        self.assertFalse(self.payloads)

    def test_denied(self):
        for token in ['', 'Bearer guest.token', 'Bearer unknown']:
            self.assertEqual(self.post(authorization=token).status_code,401)
        self.assertFalse(self.payloads)
        self.assertEqual(self.post(ws=B).status_code,409)
        self.assertEqual(self.client.delete(f'{BASE}/{B}/datasets/{DATA}/revisions/1',
                         headers=self.headers).status_code,409)

    def test_foreign_receipt(self):
        self.fixture.override=lambda req: httpx.Response(200,json=[dict(workspace_id=B,
            dataset_id=DATA,revision=1,filename='sales.csv')])
        self.assertEqual(self.post().status_code,503)
