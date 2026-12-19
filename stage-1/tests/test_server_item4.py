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

class TestStage1Item4(unittest.TestCase):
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

    def test_plan_and_summary(self):
        for ver in ["1.0.0", "1.2.0"]:
            rel_payload = {"package": "libz", "version": ver, "day": 0}
            req = urllib.request.Request(f"{self.base_url}/releases", data=json.dumps(rel_payload).encode(), headers={
                "Authorization": "Bearer tok-feed",
                "Idempotency-Key": f"rel-{ver}"
            }, method="POST")
            urllib.request.urlopen(req)

        adv_payload = {
            "advisory_id": "A1",
            "package": "libz",
            "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": 80,
            "likelihood": 100,
            "day": 0
        }
        req_adv = urllib.request.Request(f"{self.base_url}/advisories", data=json.dumps(adv_payload).encode(), headers={
            "Authorization": "Bearer tok-feed",
            "Idempotency-Key": "adv-A1"
        }, method="POST")
        urllib.request.urlopen(req_adv)

        scan_payload = {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]}
        req_scan = urllib.request.Request(f"{self.base_url}/deployments/d1/scans", data=json.dumps(scan_payload).encode(), headers={
            "Authorization": "Bearer tok-scanner",
            "Idempotency-Key": "scan-d1"
        }, method="POST")
        urllib.request.urlopen(req_scan)

        req_sum = urllib.request.Request(f"{self.base_url}/summary", headers={"Authorization": "Bearer tok-ops"})
        with urllib.request.urlopen(req_sum) as resp:
            sum_data = json.loads(resp.read().decode())
            self.assertEqual(sum_data["open_exposures"], 1)
            self.assertEqual(sum_data["risk"], 240)

        plan_payload = {"day": 0, "slots": 1}
        # First plan request with idempotency key "plan-day-0"
        req_plan = urllib.request.Request(f"{self.base_url}/plans", data=json.dumps(plan_payload).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "plan-day-0"
        }, method="POST")
        with urllib.request.urlopen(req_plan) as resp:
            self.assertEqual(resp.status, 201)
            plan_data = json.loads(resp.read().decode())
            upgrades = plan_data["plan"]["upgrades"]
            self.assertEqual(len(upgrades), 1)
            self.assertEqual(upgrades[0]["deployment_id"], "d1")
            self.assertEqual(upgrades[0]["package"], "libz")
            self.assertEqual(upgrades[0]["version"], "1.2.0")

        # Second plan request for same day with a DIFFERENT idempotency key "plan-day-0-retry" -> 409 already_planned
        req_plan_dup = urllib.request.Request(f"{self.base_url}/plans", data=json.dumps(plan_payload).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "plan-day-0-retry"
        }, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_plan_dup)
        self.assertEqual(ctx.exception.code, 409)
        err = json.loads(ctx.exception.read().decode())
        self.assertEqual(err["error"]["code"], "already_planned")

if __name__ == "__main__":
    unittest.main()
