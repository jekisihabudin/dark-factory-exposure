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

class TestStage1Item2(unittest.TestCase):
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
        # Reset state via POST /_test/reset
        payload = {
            "teams": [{"team_id": "t1", "token": "tok-t1"}],
            "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
            "feed_token": "tok-feed",
            "scanner_token": "tok-scanner",
            "ops_token": "tok-ops"
        }
        req = urllib.request.Request(f"{self.base_url}/_test/reset", data=json.dumps(payload).encode(), method="POST")
        urllib.request.urlopen(req)

    def test_unauthenticated(self):
        req = urllib.request.Request(f"{self.base_url}/deployments/d1")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 401)

    def test_forbidden(self):
        req = urllib.request.Request(f"{self.base_url}/deployments/d1", headers={"Authorization": "Bearer tok-feed"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 403)

    def test_deployment_not_found_other_team(self):
        # add team t2 with token tok-t2
        with store.conn:
            store.conn.execute("INSERT INTO teams (team_id, token) VALUES ('t2', 'tok-t2')")
            store.conn.execute("INSERT INTO tokens (token, role, team_id) VALUES ('tok-t2', 'team', 't2')")
            store.conn.execute("INSERT INTO token_history (token) VALUES ('tok-t2')")
            store.conn.execute("INSERT INTO deployments (deployment_id, team_id, criticality, windows) VALUES ('d2', 't2', 3, '[0]')")

        req = urllib.request.Request(f"{self.base_url}/deployments/d2", headers={"Authorization": "Bearer tok-t1"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 404)

    def test_token_rotation_and_taken(self):
        payload = {"team_id": "t1", "token": "tok-new-t1", "role": "team", "day": 5}
        req = urllib.request.Request(f"{self.base_url}/tokens", data=json.dumps(payload).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "key-1"
        }, method="POST")
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)

        # Try rotating with already taken token
        req2 = urllib.request.Request(f"{self.base_url}/tokens", data=json.dumps(payload).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "key-2"
        }, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req2)
        self.assertEqual(ctx.exception.code, 409)

    def test_stale_time(self):
        # set highest accepted day to 10 via a successful token rotation with day 10
        payload = {"team_id": "t1", "token": "tok-new-10", "role": "team", "day": 10}
        req = urllib.request.Request(f"{self.base_url}/tokens", data=json.dumps(payload).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "key-stale-setup"
        }, method="POST")
        urllib.request.urlopen(req)

        # Now try request with day 5 (stale)
        payload2 = {"team_id": "t1", "token": "tok-new-5", "role": "team", "day": 5}
        req2 = urllib.request.Request(f"{self.base_url}/tokens", data=json.dumps(payload2).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "key-stale-test"
        }, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req2)
        self.assertEqual(ctx.exception.code, 409)
        err = json.loads(ctx.exception.read().decode())
        self.assertEqual(err["error"]["code"], "stale_time")

    def test_idempotency_retry_and_reuse(self):
        payload = {"team_id": "t1", "token": "tok-idem-1", "role": "team", "day": 2}
        req = urllib.request.Request(f"{self.base_url}/tokens", data=json.dumps(payload).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "my-key"
        }, method="POST")
        with urllib.request.urlopen(req) as resp:
            data1 = resp.read()

        # Retry with same key and body -> returns cached response
        req2 = urllib.request.Request(f"{self.base_url}/tokens", data=json.dumps(payload).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "my-key"
        }, method="POST")
        with urllib.request.urlopen(req2) as resp2:
            data2 = resp2.read()
        self.assertEqual(data1, data2)

        # Retry with same key and different body -> 409 idempotency_key_reuse
        payload_diff = {"team_id": "t1", "token": "tok-idem-2", "role": "team", "day": 2}
        req3 = urllib.request.Request(f"{self.base_url}/tokens", data=json.dumps(payload_diff).encode(), headers={
            "Authorization": "Bearer tok-ops",
            "Idempotency-Key": "my-key"
        }, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req3)
        self.assertEqual(ctx.exception.code, 409)
        err = json.loads(ctx.exception.read().decode())
        self.assertEqual(err["error"]["code"], "idempotency_key_reuse")

if __name__ == "__main__":
    unittest.main()
