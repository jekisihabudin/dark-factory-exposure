import os
import sqlite3
import json
import hashlib
from store import Store
from domain import validate_id, validate_version, validate_package_name, VersionRange, compare_versions

DB_PATH = os.environ.get("DB_PATH", "data/exposure.db")
store = Store(DB_PATH)

MUTATING_ENDPOINTS = {
    "/releases",
    "/advisories",
    "/tokens",
    "/plans"
}

def is_mutating_path(path):
    if path in MUTATING_ENDPOINTS:
        return True
    if path.startswith("/advisories/") and path.endswith("/exploited"):
        return True
    if path.startswith("/deployments/") and (path.endswith("/scans") or path.endswith("/changes")):
        return True
    return False

import http.server
import socketserver

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        parsed_path = self.path.split("?")[0]
        query_string = self.path.split("?")[1] if "?" in self.path else ""
        
        if parsed_path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
            return
        
        if parsed_path == "/_test/export":
            state = store.export_state()
            self.send_json_response(200, state)
            return

        auth_header = self.headers.get("Authorization")
        token = None
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()

        if not token or not store.get_token_info(token):
            self.send_error_response(401, "unauthenticated", "Missing or unknown token")
            return

        token_info = store.get_token_info(token)
        role = token_info["role"]
        team_id = token_info["team_id"]

        parts = [p for p in parsed_path.strip("/").split("/")]

        if parsed_path == "/summary":
            if role != "ops":
                self.send_error_response(403, "forbidden", "Only ops can get summary")
                return
            summary = store.get_summary()
            self.send_json_response(200, summary)
            return

        if len(parts) == 2 and parts[0] == "advisories":
            if role != "ops":
                self.send_error_response(403, "forbidden", "Only ops can read advisories")
                return
            adv_id = parts[1]
            try:
                validate_id(adv_id)
            except ValueError:
                self.send_error_response(422, "validation_failed", "Invalid advisory_id")
                return
            adv = store.get_advisory(adv_id)
            if not adv:
                self.send_error_response(404, "not_found", "Advisory not found")
                return
            self.send_json_response(200, {"advisory": adv})
            return

        if len(parts) == 2 and parts[0] == "deployments":
            dep_id = parts[1]
            try:
                validate_id(dep_id)
            except ValueError:
                self.send_error_response(422, "validation_failed", "Invalid deployment_id")
                return
            
            dep = store.get_deployment(dep_id)
            if not dep:
                self.send_error_response(404, "not_found", "Deployment not found")
                return

            if role == "team" and team_id != dep["team_id"]:
                self.send_error_response(404, "not_found", "Deployment not found")
                return
            if role not in ["team", "ops"]:
                self.send_error_response(403, "forbidden", "Forbidden role")
                return

            self.send_json_response(200, {"deployment": dep})
            return

        if parsed_path == "/exposures":
            if role not in ["team", "ops"]:
                self.send_error_response(403, "forbidden", "Forbidden role")
                return
            
            params = {}
            if query_string:
                for pair in query_string.split("&"):
                    if "=" in pair:
                        k, v = pair.split("=", 1)
                        params[k] = v

            filter_dep_id = params.get("deployment_id")
            if filter_dep_id:
                try:
                    validate_id(filter_dep_id)
                except ValueError:
                    self.send_error_response(422, "validation_failed", "Invalid deployment_id query parameter")
                    return
                dep_check = store.get_deployment(filter_dep_id)
                if not dep_check or (role == "team" and dep_check["team_id"] != team_id):
                    self.send_error_response(404, "not_found", "Deployment not found")
                    return

            limit = 100
            if "limit" in params:
                try:
                    limit = int(params["limit"])
                    if not (1 <= limit <= 500):
                        raise ValueError()
                except ValueError:
                    self.send_error_response(422, "validation_failed", "Invalid limit")
                    return

            after = params.get("after")
            if after:
                if "/" not in after or after.count("/") != 1:
                    self.send_error_response(422, "validation_failed", "Invalid after parameter format")
                    return

            exposures, has_more = store.get_exposures(role, team_id, filter_dep_id, limit, after)
            self.send_json_response(200, {"exposures": exposures, "has_more": has_more})
            return

        self.send_error_response(404, "not_found", "Not Found")

    def do_POST(self):
        parsed_path = self.path.split("?")[0]
        
        if parsed_path == "/_test/reset":
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            except Exception:
                self.send_error_response(422, "validation_failed", "Malformed JSON")
                return
            try:
                store.reset(body)
            except ValueError as e:
                self.send_error_response(422, "validation_failed", str(e))
                return
            self.send_response(204)
            self.end_headers()
            return

        if parsed_path == "/_test/import":
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            except Exception:
                self.send_error_response(422, "validation_failed", "Malformed JSON")
                return
            try:
                store.import_state(body)
            except Exception:
                self.send_error_response(422, "validation_failed", "Invalid import state")
                return
            self.send_response(204)
            self.end_headers()
            return

        auth_header = self.headers.get("Authorization")
        token = None
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()

        if not token or not store.get_token_info(token):
            self.send_error_response(401, "unauthenticated", "Missing or unknown token")
            return

        token_info = store.get_token_info(token)
        role = token_info["role"]

        if parsed_path == "/releases" or parsed_path == "/advisories" or (parsed_path.startswith("/advisories/") and parsed_path.endswith("/exploited")):
            if role != "feed":
                self.send_error_response(403, "forbidden", "Only feed can perform this action")
                return
        elif parsed_path.endswith("/scans"):
            if role != "scanner":
                self.send_error_response(403, "forbidden", "Only scanner can report scans")
                return
        elif parsed_path.endswith("/changes") or parsed_path == "/tokens" or parsed_path == "/plans":
            if role != "ops":
                self.send_error_response(403, "forbidden", "Only ops can perform this action")
                return
        else:
            self.send_error_response(404, "not_found", "Not Found")
            return

        idem_key = self.headers.get("Idempotency-Key")
        if not idem_key or not isinstance(idem_key, str) or not (1 <= len(idem_key) <= 200):
            self.send_error_response(422, "validation_failed", "Missing or invalid Idempotency-Key header")
            return

        content_length = int(self.headers.get('Content-Length', 0))
        body_bytes = self.rfile.read(content_length)
        body_hash = hashlib.sha256(body_bytes).hexdigest()

        try:
            body = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
        except Exception:
            self.send_error_response(422, "validation_failed", "Malformed JSON")
            return

        cached = store.get_idempotency(token, idem_key)
        if cached:
            if cached["path"] != parsed_path or cached["request_body_hash"] != body_hash:
                self.send_error_response(409, "idempotency_key_reuse", "Idempotency key reuse with different request")
                return
            self.send_cached_response(cached["status"], cached["response_body"])
            return

        req_day = body.get("day") if isinstance(body, dict) else None
        if req_day is not None:
            if not isinstance(req_day, int) or req_day < 0:
                self.send_error_response(422, "validation_failed", "Invalid day")
                return
            highest_day = store.get_highest_accepted_day()
            if req_day < highest_day:
                self.send_error_response(409, "stale_time", "Request day is lower than highest accepted day")
                return

        try:
            status, resp_data = store.execute_mutation(parsed_path, body, req_day, token, role)
        except ValueError as e:
            msg = str(e)
            if "already_released" in msg:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 409, "already_released", msg)
            elif "already_exists" in msg:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 409, "already_exists", msg)
            elif "already_exploited" in msg:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 409, "already_exploited", msg)
            elif "unknown_release" in msg:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 409, "unknown_release", msg)
            elif "token_taken" in msg:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 409, "token_taken", msg)
            elif "already_planned" in msg:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 409, "already_planned", msg)
            elif "not_found" in msg:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 404, "not_found", msg)
            else:
                self.cache_and_error(token, idem_key, parsed_path, body_hash, 422, "validation_failed", msg)
            return
        except Exception as e:
            self.send_error_response(422, "validation_failed", str(e))
            return

        self.cache_and_respond(token, idem_key, parsed_path, body_hash, status, resp_data)

    def cache_and_respond(self, caller_token, key, path, body_hash, status, data):
        resp_body = json.dumps(data)
        store.save_idempotency(caller_token, key, path, body_hash, status, resp_body)
        resp_bytes = resp_body.encode('utf-8')
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.end_headers()
        self.wfile.write(resp_bytes)

    def send_cached_response(self, status, resp_body):
        resp_bytes = resp_body.encode('utf-8')
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.end_headers()
        self.wfile.write(resp_bytes)

    def cache_and_error(self, caller_token, key, path, body_hash, status, code, message):
        resp = {"error": {"code": code, "message": message}}
        resp_body = json.dumps(resp)
        store.save_idempotency(caller_token, key, path, body_hash, status, resp_body)
        resp_bytes = resp_body.encode('utf-8')
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.end_headers()
        self.wfile.write(resp_bytes)

    def send_json_response(self, status, data):
        body = json.dumps(data).encode('utf-8')
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error_response(self, status, code, message):
        resp = {"error": {"code": code, "message": message}}
        body = json.dumps(resp).encode('utf-8')
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return

class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

def run():
    port = int(os.environ.get("PORT", 8080))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()

if __name__ == "__main__":
    run()
