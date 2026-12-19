import unittest
import urllib.request
import urllib.error
import json
import threading
import os
import sys
import sqlite3

sys.path.insert(0, os.path.dirname(__file__))
from server import ThreadingHTTPServer, Handler, store

class TestStage1Item5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.db_path = ":memory:"
        store.conn = sqlite3.connect(":memory:", check_same_thread=False)
        store.conn.row_factory = sqlite3.Row
        store._init_db()

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        payload = {
            "teams": [{"team_id": "t1", "token": "tok-t1"}],
            "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
            "feed_token": "tok-feed",
            "scanner_token": "tok-scanner",
            "ops_token": "tok-ops"
        }
        req = urllib.request.Request(f"{self.base_url}/_test/reset", data=json.dumps(payload).encode(), method="POST")
        urllib.request.urlopen(req)

    def test_export_and_import(self):
        # 1. Perform some action (release)
        rel_payload = {"package": "libz", "version": "1.0.0", "day": 1}
        req = urllib.request.Request(f"{self.base_url}/releases", data=json.dumps(rel_payload).encode(), headers={
            "Authorization": "Bearer tok-feed",
            "Idempotency-Key": "rel-1"
        }, method="POST")
        urllib.request.urlopen(req)

        # 2. Export state
        req_export = urllib.request.Request(f"{self.base_url}/_test/export")
        with urllib.request.urlopen(req_export) as resp:
            export_data = json.loads(resp.read().decode())
            self.assertEqual(export_data["highest_accepted_day"], 1)
            self.assertEqual(len(export_data["releases"]), 1)

        # 3. Reset to clear
        payload = {
            "teams": [{"team_id": "t1", "token": "tok-t1"}],
            "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
            "feed_token": "tok-feed",
            "scanner_token": "tok-scanner",
            "ops_token": "tok-ops"
        }
        req_reset = urllib.request.Request(f"{self.base_url}/_test/reset", data=json.dumps(payload).encode(), method="POST")
        urllib.request.urlopen(req_reset)

        # 4. Import exported state
        req_import = urllib.request.Request(f"{self.base_url}/_test/import", data=json.dumps(export_data).encode(), method="POST")
        with urllib.request.urlopen(req_import) as resp:
            self.assertEqual(resp.status, 204)

        # 5. Verify state restored
        req_export2 = urllib.request.Request(f"{self.base_url}/_test/export")
        with urllib.request.urlopen(req_export2) as resp:
            export_data2 = json.loads(resp.read().decode())
            self.assertEqual(export_data, export_data2)

        # 6. Invalid import -> 422
        req_bad_import = urllib.request.Request(f"{self.base_url}/_test/import", data=json.dumps({"invalid": True}).encode(), method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_bad_import)
        self.assertEqual(ctx.exception.code, 422)

if __name__ == "__main__":
    unittest.main()
