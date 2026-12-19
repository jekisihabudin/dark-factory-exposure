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

class TestStage1Item3(unittest.TestCase):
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

    def test_release_and_advisory_lifecycle(self):
        # Publish release
        rel_payload = {"package": "libz", "version": "1.0.0", "day": 0}
        req = urllib.request.Request(f"{self.base_url}/releases", data=json.dumps(rel_payload).encode(), headers={
            "Authorization": "Bearer tok-feed",
            "Idempotency-Key": "rel-key-1"
        }, method="POST")
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 201)

        # Duplicate release -> 409 already_released
        req2 = urllib.request.Request(f"{self.base_url}/releases", data=json.dumps(rel_payload).encode(), headers={
            "Authorization": "Bearer tok-feed",
            "Idempotency-Key": "rel-key-2"
        }, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req2)
        self.assertEqual(ctx.exception.code, 409)
        err = json.loads(ctx.exception.read().decode())
        self.assertEqual(err["error"]["code"], "already_released")

        # Publish advisory
        adv_payload = {
            "advisory_id": "A1",
            "package": "libz",
            "ranges": [{"introduced": "0.9.0", "fixed": "1.2.0"}],
            "severity": 95,
            "likelihood": 100,
            "day": 1
        }
        req_adv = urllib.request.Request(f"{self.base_url}/advisories", data=json.dumps(adv_payload).encode(), headers={
            "Authorization": "Bearer tok-feed",
            "Idempotency-Key": "adv-key-1"
        }, method="POST")
        with urllib.request.urlopen(req_adv) as resp:
            self.assertEqual(resp.status, 201)

        # Scan deployment with libz 1.0.0
        scan_payload = {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}
        req_scan = urllib.request.Request(f"{self.base_url}/deployments/d1/scans", data=json.dumps(scan_payload).encode(), headers={
            "Authorization": "Bearer tok-scanner",
            "Idempotency-Key": "scan-key-1"
        }, method="POST")
        with urllib.request.urlopen(req_scan) as resp:
            self.assertEqual(resp.status, 200)

        # Check exposure created
        req_exp = urllib.request.Request(f"{self.base_url}/exposures", headers={"Authorization": "Bearer tok-t1"})
        with urllib.request.urlopen(req_exp) as resp:
            data = json.loads(resp.read().decode())
            self.assertEqual(len(data["exposures"]), 1)
            exp = data["exposures"][0]
            self.assertEqual(exp["deployment_id"], "d1")
            self.assertEqual(exp["advisory_id"], "A1")
            self.assertEqual(exp["fix_by"], 2 + 7) # opened_day 2 + 7 for severity 95 >= 90

        # Flag advisory exploited
        exp_payload = {"day": 3}
        req_exp_flag = urllib.request.Request(f"{self.base_url}/advisories/A1/exploited", data=json.dumps(exp_payload).encode(), headers={
            "Authorization": "Bearer tok-feed",
            "Idempotency-Key": "exploited-key-1"
        }, method="POST")
        with urllib.request.urlopen(req_exp_flag) as resp:
            self.assertEqual(resp.status, 200)

        # Check exposure exploited is True
        req_exp2 = urllib.request.Request(f"{self.base_url}/exposures", headers={"Authorization": "Bearer tok-t1"})
        with urllib.request.urlopen(req_exp2) as resp:
            data = json.loads(resp.read().decode())
            self.assertTrue(data["exposures"][0]["exploited"])

if __name__ == "__main__":
    unittest.main()
