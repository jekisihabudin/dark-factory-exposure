import unittest
import urllib.request
import urllib.error
import json
import threading
import time
import os
import sys
import sqlite3

sys.path.insert(0, os.path.dirname(__file__))
from server import ThreadingHTTPServer, Handler, store

class TestStage1Item1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # use temporary test db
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

    def test_health(self):
        req = urllib.request.urlopen(f"{self.base_url}/health")
        self.assertEqual(req.status, 200)
        self.assertEqual(req.read(), b"OK")

    def test_reset_valid(self):
        payload = {
            "teams": [{"team_id": "t1", "token": "tok-t1"}],
            "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
            "feed_token": "tok-feed",
            "scanner_token": "tok-scanner",
            "ops_token": "tok-ops"
        }
        req_data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(f"{self.base_url}/_test/reset", data=req_data, method="POST")
        try:
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 204)
        except urllib.error.HTTPError as e:
            self.fail(f"Reset failed with {e.code}: {e.read().decode()}")

    def test_reset_invalid(self):
        payload = {
            "teams": "not-a-list",
            "deployments": [],
            "feed_token": "tok-feed",
            "scanner_token": "tok-scanner",
            "ops_token": "tok-ops"
        }
        req_data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(f"{self.base_url}/_test/reset", data=req_data, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 422)
        err = json.loads(ctx.exception.read().decode())
        self.assertEqual(err["error"]["code"], "validation_failed")

if __name__ == "__main__":
    unittest.main()
