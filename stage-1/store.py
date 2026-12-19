import sqlite3
import json
import os
from domain import validate_version, validate_package_name, validate_id, VersionRange, compare_versions

class Store:
    def __init__(self, db_path="data/exposure.db"):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True) if db_path != ":memory:" and os.path.dirname(db_path) else None
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self):
        with self.conn:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS teams (
                    team_id TEXT PRIMARY KEY,
                    token TEXT NOT NULL
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS deployments (
                    deployment_id TEXT PRIMARY KEY,
                    team_id TEXT NOT NULL,
                    criticality INTEGER NOT NULL,
                    windows TEXT NOT NULL,
                    last_scan_day INTEGER
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS deployment_packages (
                    deployment_id TEXT,
                    package TEXT,
                    version TEXT,
                    PRIMARY KEY (deployment_id, package)
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS releases (
                    package TEXT,
                    version TEXT,
                    day INTEGER,
                    PRIMARY KEY (package, version)
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS advisories (
                    advisory_id TEXT PRIMARY KEY,
                    package TEXT NOT NULL,
                    ranges TEXT NOT NULL,
                    severity INTEGER NOT NULL,
                    likelihood INTEGER NOT NULL,
                    published_day INTEGER NOT NULL,
                    exploited_day INTEGER
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS exposures (
                    deployment_id TEXT,
                    advisory_id TEXT,
                    package TEXT,
                    version TEXT,
                    opened_day INTEGER,
                    fix_by INTEGER,
                    PRIMARY KEY (deployment_id, advisory_id)
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS plans (
                    day INTEGER PRIMARY KEY,
                    slots INTEGER NOT NULL,
                    upgrades TEXT NOT NULL
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS tokens (
                    token TEXT PRIMARY KEY,
                    role TEXT NOT NULL,
                    team_id TEXT
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS token_history (
                    token TEXT PRIMARY KEY
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS idempotency (
                    caller_token TEXT,
                    key TEXT,
                    path TEXT,
                    request_body_hash TEXT,
                    status INTEGER,
                    response_body TEXT,
                    PRIMARY KEY (caller_token, key)
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS deployment_changes (
                    deployment_id TEXT,
                    day INTEGER,
                    criticality INTEGER,
                    windows TEXT,
                    PRIMARY KEY (deployment_id, day)
                )
            """)
        cur = self.conn.cursor()
        cur.execute("SELECT value FROM meta WHERE key = 'highest_accepted_day'")
        if not cur.fetchone():
            with self.conn:
                self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('highest_accepted_day', '0')")

    def get_highest_accepted_day(self):
        cur = self.conn.cursor()
        cur.execute("SELECT value FROM meta WHERE key = 'highest_accepted_day'")
        row = cur.fetchone()
        return int(row["value"]) if row else 0

    def set_highest_accepted_day(self, day):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('highest_accepted_day', ?)", (str(day),))

    def get_token_info(self, token):
        cur = self.conn.cursor()
        cur.execute("SELECT token, role, team_id FROM tokens WHERE token = ?", (token,))
        row = cur.fetchone()
        return dict(row) if row else None

    def is_token_known(self, token):
        cur = self.conn.cursor()
        cur.execute("SELECT 1 FROM token_history WHERE token = ?", (token,))
        return cur.fetchone() is not None

    def get_idempotency(self, caller_token, key):
        cur = self.conn.cursor()
        cur.execute("SELECT path, request_body_hash, status, response_body FROM idempotency WHERE caller_token = ? AND key = ?", (caller_token, key))
        row = cur.fetchone()
        return dict(row) if row else None

    def save_idempotency(self, caller_token, key, path, body_hash, status, response_body):
        with self.conn:
            self.conn.execute(
                "INSERT INTO idempotency (caller_token, key, path, request_body_hash, status, response_body) VALUES (?, ?, ?, ?, ?, ?)",
                (caller_token, key, path, body_hash, status, response_body)
            )

    def reset(self, data):
        if not isinstance(data, dict):
            raise ValueError("Invalid reset body")
        teams = data.get("teams")
        deployments = data.get("deployments")
        feed_token = data.get("feed_token")
        scanner_token = data.get("scanner_token")
        ops_token = data.get("ops_token")

        if not isinstance(teams, list) or not isinstance(deployments, list):
            raise ValueError("teams and deployments must be lists")
        if not isinstance(feed_token, str) or not feed_token:
            raise ValueError("feed_token must be a non-empty string")
        if not isinstance(scanner_token, str) or not scanner_token:
            raise ValueError("scanner_token must be a non-empty string")
        if not isinstance(ops_token, str) or not ops_token:
            raise ValueError("ops_token must be a non-empty string")

        team_ids = set()
        for t in teams:
            if not isinstance(t, dict):
                raise ValueError("team must be an object")
            tid = t.get("team_id")
            tok = t.get("token")
            if not isinstance(tid, str) or not tid or not isinstance(tok, str) or not tok:
                raise ValueError("invalid team fields")
            if tid in team_ids:
                raise ValueError("duplicate team_id")
            team_ids.add(tid)

        dep_ids = set()
        for d in deployments:
            if not isinstance(d, dict):
                raise ValueError("deployment must be an object")
            did = d.get("deployment_id")
            dtid = d.get("team_id")
            crit = d.get("criticality")
            wins = d.get("windows")
            if not isinstance(did, str) or not did:
                raise ValueError("invalid deployment_id")
            if dtid not in team_ids:
                raise ValueError("deployment team_id not found in teams")
            if not isinstance(crit, int) or not (1 <= crit <= 5):
                raise ValueError("criticality must be integer 1 to 5")
            if not isinstance(wins, list) or not wins or not all(isinstance(w, int) and 0 <= w <= 6 for w in wins) or len(wins) != len(set(wins)):
                raise ValueError("windows must be non-empty list of distinct ints 0 to 6")
            if did in dep_ids:
                raise ValueError("duplicate deployment_id")
            dep_ids.add(did)

        with self.conn:
            self.conn.executescript("""
                DELETE FROM teams;
                DELETE FROM deployments;
                DELETE FROM deployment_packages;
                DELETE FROM releases;
                DELETE FROM advisories;
                DELETE FROM exposures;
                DELETE FROM plans;
                DELETE FROM tokens;
                DELETE FROM token_history;
                DELETE FROM idempotency;
                DELETE FROM deployment_changes;
            """)
            self.set_highest_accepted_day(0)

            for t in teams:
                self.conn.execute("INSERT INTO teams (team_id, token) VALUES (?, ?)", (t["team_id"], t["token"]))
                self.conn.execute("INSERT INTO tokens (token, role, team_id) VALUES (?, ?, ?)", (t["token"], "team", t["team_id"]))
                self.conn.execute("INSERT INTO token_history (token) VALUES (?)", (t["token"],))

            for tok_val in [feed_token, scanner_token, ops_token]:
                role_name = "feed" if tok_val == feed_token else ("scanner" if tok_val == scanner_token else "ops")
                self.conn.execute("INSERT INTO tokens (token, role, team_id) VALUES (?, ?, ?)", (tok_val, role_name, None))
                self.conn.execute("INSERT INTO token_history (token) VALUES (?)", (tok_val,))

            for d in deployments:
                self.conn.execute("INSERT INTO deployments (deployment_id, team_id, criticality, windows, last_scan_day) VALUES (?, ?, ?, ?, NULL)",
                                  (d["deployment_id"], d["team_id"], d["criticality"], json.dumps(d["windows"])))

    def export_state(self):
        state = {
            "highest_accepted_day": self.get_highest_accepted_day(),
            "teams": [],
            "tokens": [],
            "token_history": [],
            "deployments": [],
            "deployment_packages": [],
            "releases": [],
            "advisories": [],
            "exposures": [],
            "plans": [],
            "idempotency": [],
            "deployment_changes": []
        }
        cur = self.conn.cursor()
        for row in cur.execute("SELECT team_id, token FROM teams"):
            state["teams"].append(dict(row))
        for row in cur.execute("SELECT token, role, team_id FROM tokens"):
            state["tokens"].append(dict(row))
        for row in cur.execute("SELECT token FROM token_history"):
            state["token_history"].append(row["token"])
        for row in cur.execute("SELECT deployment_id, team_id, criticality, windows, last_scan_day FROM deployments"):
            d = dict(row)
            d["windows"] = json.loads(d["windows"])
            state["deployments"].append(d)
        for row in cur.execute("SELECT deployment_id, package, version FROM deployment_packages"):
            state["deployment_packages"].append(dict(row))
        for row in cur.execute("SELECT package, version, day FROM releases"):
            state["releases"].append(dict(row))
        for row in cur.execute("SELECT advisory_id, package, ranges, severity, likelihood, published_day, exploited_day FROM advisories"):
            r = dict(row)
            r["ranges"] = json.loads(r["ranges"])
            state["advisories"].append(r)
        for row in cur.execute("SELECT deployment_id, advisory_id, package, version, opened_day, fix_by FROM exposures"):
            state["exposures"].append(dict(row))
        for row in cur.execute("SELECT day, slots, upgrades FROM plans"):
            p = dict(row)
            p["upgrades"] = json.loads(p["upgrades"])
            state["plans"].append(p)
        for row in cur.execute("SELECT caller_token, key, path, request_body_hash, status, response_body FROM idempotency"):
            state["idempotency"].append(dict(row))
        for row in cur.execute("SELECT deployment_id, day, criticality, windows FROM deployment_changes"):
            dc = dict(row)
            if dc["windows"]:
                dc["windows"] = json.loads(dc["windows"])
            state["deployment_changes"].append(dc)
        return state

    def import_state(self, state):
        if not isinstance(state, dict) or "highest_accepted_day" not in state:
            raise ValueError("Invalid export format")
        with self.conn:
            self.conn.executescript("""
                DELETE FROM teams;
                DELETE FROM tokens;
                DELETE FROM token_history;
                DELETE FROM deployments;
                DELETE FROM deployment_packages;
                DELETE FROM releases;
                DELETE FROM advisories;
                DELETE FROM exposures;
                DELETE FROM plans;
                DELETE FROM idempotency;
                DELETE FROM deployment_changes;
            """)
            self.set_highest_accepted_day(state["highest_accepted_day"])
            for t in state.get("teams", []):
                self.conn.execute("INSERT INTO teams (team_id, token) VALUES (?, ?)", (t["team_id"], t["token"]))
            for tok in state.get("tokens", []):
                self.conn.execute("INSERT INTO tokens (token, role, team_id) VALUES (?, ?, ?)", (tok["token"], tok["role"], tok.get("team_id")))
            for th in state.get("token_history", []):
                self.conn.execute("INSERT INTO token_history (token) VALUES (?)", (th,))
            for d in state.get("deployments", []):
                self.conn.execute("INSERT INTO deployments (deployment_id, team_id, criticality, windows, last_scan_day) VALUES (?, ?, ?, ?, ?)",
                                  (d["deployment_id"], d["team_id"], d["criticality"], json.dumps(d["windows"]), d.get("last_scan_day")))
            for dp in state.get("deployment_packages", []):
                self.conn.execute("INSERT INTO deployment_packages (deployment_id, package, version) VALUES (?, ?, ?)", (dp["deployment_id"], dp["package"], dp["version"]))
            for rel in state.get("releases", []):
                self.conn.execute("INSERT INTO releases (package, version, day) VALUES (?, ?, ?)", (rel["package"], rel["version"], rel["day"]))
            for adv in state.get("advisories", []):
                self.conn.execute("INSERT INTO advisories (advisory_id, package, ranges, severity, likelihood, published_day, exploited_day) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                  (adv["advisory_id"], adv["package"], json.dumps(adv["ranges"]), adv["severity"], adv["likelihood"], adv["published_day"], adv.get("exploited_day")))
            for exp in state.get("exposures", []):
                self.conn.execute("INSERT INTO exposures (deployment_id, advisory_id, package, version, opened_day, fix_by) VALUES (?, ?, ?, ?, ?, ?)",
                                  (exp["deployment_id"], exp["advisory_id"], exp["package"], exp["version"], exp["opened_day"], exp["fix_by"]))
            for p in state.get("plans", []):
                self.conn.execute("INSERT INTO plans (day, slots, upgrades) VALUES (?, ?, ?)", (p["day"], p["slots"], json.dumps(p["upgrades"])))
            for idem in state.get("idempotency", []):
                self.conn.execute("INSERT INTO idempotency (caller_token, key, path, request_body_hash, status, response_body) VALUES (?, ?, ?, ?, ?, ?)",
                                  (idem["caller_token"], idem["key"], idem["path"], idem["request_body_hash"], idem["status"], idem["response_body"]))
            for dc in state.get("deployment_changes", []):
                self.conn.execute("INSERT INTO deployment_changes (deployment_id, day, criticality, windows) VALUES (?, ?, ?, ?)",
                                  (dc["deployment_id"], dc["day"], dc.get("criticality"), json.dumps(dc["windows"]) if dc.get("windows") is not None else None))

    def get_deployment_criticality_on_day(self, deployment_id, day):
        cur = self.conn.cursor()
        cur.execute("SELECT criticality, windows FROM deployments WHERE deployment_id = ?", (deployment_id,))
        row = cur.fetchone()
        if not row:
            return 3, []
        crit = row["criticality"]
        wins = json.loads(row["windows"])

        cur.execute("SELECT day, criticality, windows FROM deployment_changes WHERE deployment_id = ? AND day <= ? ORDER BY day ASC", (deployment_id, day))
        for ch in cur.fetchall():
            if ch["criticality"] is not None:
                crit = ch["criticality"]
            if ch["windows"] is not None:
                wins = json.loads(ch["windows"])
        return crit, wins

    def get_deployment(self, deployment_id):
        cur = self.conn.cursor()
        cur.execute("SELECT deployment_id, team_id, criticality, windows, last_scan_day FROM deployments WHERE deployment_id = ?", (deployment_id,))
        row = cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["windows"] = json.loads(d["windows"])
        
        cur.execute("SELECT package, version FROM deployment_packages WHERE deployment_id = ? ORDER BY package ASC", (deployment_id,))
        pkgs = [dict(r) for r in cur.fetchall()]
        d["packages"] = pkgs
        return d

    def get_advisory(self, advisory_id):
        cur = self.conn.cursor()
        cur.execute("SELECT advisory_id, package, ranges, severity, likelihood, published_day, exploited_day FROM advisories WHERE advisory_id = ?", (advisory_id,))
        row = cur.fetchone()
        if not row:
            return None
        r = dict(row)
        r["ranges"] = json.loads(r["ranges"])
        return r

    def compute_fix_by(self, opened_day, severity):
        if severity >= 90:
            return opened_day + 7
        elif severity >= 70:
            return opened_day + 30
        elif severity >= 40:
            return opened_day + 90
        else:
            return opened_day + 180

    def evaluate_exposures_for_deployment(self, deployment_id, scan_day):
        dep = self.get_deployment(deployment_id)
        if not dep:
            return
        running_pkgs = {p["package"]: p["version"] for p in dep["packages"]}

        cur = self.conn.cursor()
        cur.execute("SELECT advisory_id, package, ranges, severity, published_day, exploited_day FROM advisories")
        advisories = cur.fetchall()

        for adv in advisories:
            adv_id = adv["advisory_id"]
            pkg = adv["package"]
            if pkg not in running_pkgs:
                with self.conn:
                    self.conn.execute("DELETE FROM exposures WHERE deployment_id = ? AND advisory_id = ?", (deployment_id, adv_id))
                continue

            ver = running_pkgs[pkg]
            ranges_data = json.loads(adv["ranges"])
            in_range = False
            for r_dict in ranges_data:
                vr = VersionRange(r_dict.get("introduced"), r_dict.get("fixed"))
                if vr.contains(ver):
                    in_range = True
                    break

            if in_range:
                cur.execute("SELECT opened_day FROM exposures WHERE deployment_id = ? AND advisory_id = ?", (deployment_id, adv_id))
                exp_row = cur.fetchone()
                if not exp_row:
                    opened_day = max(scan_day, adv["published_day"])
                    fix_by = self.compute_fix_by(opened_day, adv["severity"])
                    with self.conn:
                        self.conn.execute(
                            "INSERT OR REPLACE INTO exposures (deployment_id, advisory_id, package, version, opened_day, fix_by) VALUES (?, ?, ?, ?, ?, ?)",
                            (deployment_id, adv_id, pkg, ver, opened_day, fix_by)
                        )
            else:
                with self.conn:
                    self.conn.execute("DELETE FROM exposures WHERE deployment_id = ? AND advisory_id = ?", (deployment_id, adv_id))

    def evaluate_exposures_for_advisory(self, advisory_id):
        adv = self.get_advisory(advisory_id)
        if not adv:
            return
        pkg = adv["package"]
        ranges_data = adv["ranges"]
        published_day = adv["published_day"]
        severity = adv["severity"]

        cur = self.conn.cursor()
        cur.execute("SELECT deployment_id FROM deployment_packages WHERE package = ?", (pkg,))
        deployments = cur.fetchall()

        for d_row in deployments:
            dep_id = d_row["deployment_id"]
            dep = self.get_deployment(dep_id)
            if not dep:
                continue
            running_pkgs = {p["package"]: p["version"] for p in dep["packages"]}
            ver = running_pkgs.get(pkg)
            if not ver:
                continue

            in_range = False
            for r_dict in ranges_data:
                vr = VersionRange(r_dict.get("introduced"), r_dict.get("fixed"))
                if vr.contains(ver):
                    in_range = True
                    break

            if in_range:
                cur.execute("SELECT opened_day FROM exposures WHERE deployment_id = ? AND advisory_id = ?", (dep_id, advisory_id))
                exp_row = cur.fetchone()
                if not exp_row:
                    last_scan = dep.get("last_scan_day") or published_day
                    opened_day = max(last_scan, published_day)
                    fix_by = self.compute_fix_by(opened_day, severity)
                    with self.conn:
                        self.conn.execute(
                            "INSERT OR REPLACE INTO exposures (deployment_id, advisory_id, package, version, opened_day, fix_by) VALUES (?, ?, ?, ?, ?, ?)",
                            (dep_id, advisory_id, pkg, ver, opened_day, fix_by)
                        )
            else:
                with self.conn:
                    self.conn.execute("DELETE FROM exposures WHERE deployment_id = ? AND advisory_id = ?", (dep_id, advisory_id))

    def get_exposures(self, role, team_id, filter_dep_id, limit, after):
        highest_day = self.get_highest_accepted_day()
        cur = self.conn.cursor()
        
        query = """
            SELECT e.deployment_id, e.advisory_id, e.package, e.version, e.opened_day, e.fix_by,
                   a.severity, a.exploited_day, d.team_id
            FROM exposures e
            JOIN advisories a ON e.advisory_id = a.advisory_id
            JOIN deployments d ON e.deployment_id = d.deployment_id
        """
        conditions = []
        params = []

        if role == "team":
            conditions.append("d.team_id = ?")
            params.append(team_id)

        if filter_dep_id:
            conditions.append("e.deployment_id = ?")
            params.append(filter_dep_id)

        if after:
            after_dep, after_adv = after.split("/", 1)
            conditions.append("(e.deployment_id > ? OR (e.deployment_id = ? AND e.advisory_id > ?))")
            params.extend([after_dep, after_dep, after_adv])

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        query += " ORDER BY e.deployment_id ASC, e.advisory_id ASC LIMIT ?"
        params.append(limit + 1)

        cur.execute(query, params)
        rows = cur.fetchall()

        has_more = False
        if len(rows) > limit:
            has_more = True
            rows = rows[:limit]

        exposures = []
        for row in rows:
            exploited = row["exploited_day"] is not None
            overdue = highest_day > row["fix_by"]
            exposures.append({
                "deployment_id": row["deployment_id"],
                "advisory_id": row["advisory_id"],
                "package": row["package"],
                "version": row["version"],
                "opened_day": row["opened_day"],
                "fix_by": row["fix_by"],
                "exploited": exploited,
                "overdue": overdue
            })

        return exposures, has_more

    def compute_exposure_weight(self, exp_row, day):
        # weight = criticality x severity x (10 if exploited_day <= d else 1) x (5 if d > fix_by else 1)
        crit, _ = self.get_deployment_criticality_on_day(exp_row["deployment_id"], day)
        severity = exp_row["severity"]
        exploited_day = exp_row["exploited_day"]
        fix_by = exp_row["fix_by"]

        mult_exp = 10 if (exploited_day is not None and exploited_day <= day) else 1
        mult_overdue = 5 if day > fix_by else 1
        return crit * severity * mult_exp * mult_overdue

    def get_summary(self):
        d = self.get_highest_accepted_day()
        cur = self.conn.cursor()
        cur.execute("""
            SELECT e.deployment_id, e.advisory_id, e.package, e.version, e.opened_day, e.fix_by,
                   a.severity, a.exploited_day
            FROM exposures e
            JOIN advisories a ON e.advisory_id = a.advisory_id
        """)
        rows = cur.fetchall()
        open_exposures = len(rows)
        overdue = 0
        exploited_open = 0
        total_risk = 0

        for row in rows:
            fix_by = row["fix_by"]
            exploited_day = row["exploited_day"]
            if d > fix_by:
                overdue += 1
            if exploited_day is not None and exploited_day <= d:
                exploited_open += 1
            total_risk += self.compute_exposure_weight(row, d)

        return {
            "day": d,
            "open_exposures": open_exposures,
            "overdue": overdue,
            "exploited_open": exploited_open,
            "risk": total_risk
        }

    def execute_mutation(self, path, body, req_day, token, role):
        cur = self.conn.cursor()

        # POST /releases
        if path == "/releases":
            pkg = body.get("package")
            ver = body.get("version")
            if not isinstance(pkg, str) or not isinstance(ver, str):
                raise ValueError("Invalid release body fields")
            validate_package_name(pkg)
            validate_version(ver)

            cur.execute("SELECT 1 FROM releases WHERE package = ? AND version = ?", (pkg, ver))
            if cur.fetchone():
                raise ValueError("already_released")

            with self.conn:
                self.conn.execute("INSERT INTO releases (package, version, day) VALUES (?, ?, ?)", (pkg, ver, req_day))
                if req_day > self.get_highest_accepted_day():
                    self.set_highest_accepted_day(req_day)

            return 201, {"release": {"package": pkg, "version": ver, "day": req_day}}

        # POST /advisories
        if path == "/advisories":
            adv_id = body.get("advisory_id")
            pkg = body.get("package")
            ranges = body.get("ranges")
            severity = body.get("severity")
            likelihood = body.get("likelihood")

            if not isinstance(adv_id, str) or not isinstance(pkg, str) or not isinstance(ranges, list) or not isinstance(severity, int) or not isinstance(likelihood, int):
                raise ValueError("Invalid advisory fields")
            validate_id(adv_id)
            validate_package_name(pkg)
            if not (1 <= len(ranges) <= 10):
                raise ValueError("Ranges must be between 1 and 10")
            if not (0 <= severity <= 100) or not (0 <= likelihood <= 1000):
                raise ValueError("Severity or likelihood out of range")

            validated_ranges = []
            for r in ranges:
                if not isinstance(r, dict):
                    raise ValueError("Range must be an object")
                intro = r.get("introduced")
                fixed = r.get("fixed")
                vr = VersionRange(intro, fixed)
                validated_ranges.append(vr.to_dict())

            cur.execute("SELECT 1 FROM advisories WHERE advisory_id = ?", (adv_id,))
            if cur.fetchone():
                raise ValueError("already_exists")

            with self.conn:
                self.conn.execute(
                    "INSERT INTO advisories (advisory_id, package, ranges, severity, likelihood, published_day, exploited_day) VALUES (?, ?, ?, ?, ?, ?, NULL)",
                    (adv_id, pkg, json.dumps(validated_ranges), severity, likelihood, req_day)
                )
                if req_day > self.get_highest_accepted_day():
                    self.set_highest_accepted_day(req_day)

            self.evaluate_exposures_for_advisory(adv_id)

            return 201, {
                "advisory": {
                    "advisory_id": adv_id,
                    "package": pkg,
                    "ranges": validated_ranges,
                    "severity": severity,
                    "likelihood": likelihood,
                    "published_day": req_day,
                    "exploited_day": None
                }
            }

        # POST /advisories/{advisory_id}/exploited
        if path.startswith("/advisories/") and path.endswith("/exploited"):
            parts = path.strip("/").split("/")
            adv_id = parts[1]
            try:
                validate_id(adv_id)
            except ValueError:
                raise ValueError("Invalid advisory_id")

            adv = self.get_advisory(adv_id)
            if not adv:
                raise ValueError("not_found: Advisory not found")

            if adv["exploited_day"] is not None:
                raise ValueError("already_exploited")

            with self.conn:
                self.conn.execute("UPDATE advisories SET exploited_day = ? WHERE advisory_id = ?", (req_day, adv_id))
                if req_day > self.get_highest_accepted_day():
                    self.set_highest_accepted_day(req_day)

            adv["exploited_day"] = req_day
            return 200, {"advisory": adv}

        # POST /deployments/{deployment_id}/scans
        if path.startswith("/deployments/") and path.endswith("/scans"):
            parts = path.strip("/").split("/")
            dep_id = parts[1]
            try:
                validate_id(dep_id)
            except ValueError:
                raise ValueError("Invalid deployment_id")

            dep = self.get_deployment(dep_id)
            if not dep:
                raise ValueError("not_found: Deployment not found")

            pkgs = body.get("packages")
            if not isinstance(pkgs, list):
                raise ValueError("packages must be a list")

            pkg_names_seen = set()
            validated_pkgs = []
            for p in pkgs:
                if not isinstance(p, dict):
                    raise ValueError("package entry must be an object")
                pname = p.get("package")
                pver = p.get("version")
                if not isinstance(pname, str) or not isinstance(pver, str):
                    raise ValueError("Invalid package fields")
                validate_package_name(pname)
                validate_version(pver)

                if pname in pkg_names_seen:
                    raise ValueError("Duplicate package in scan")
                pkg_names_seen.add(pname)

                cur.execute("SELECT 1 FROM releases WHERE package = ? AND version = ?", (pname, pver))
                if not cur.fetchone():
                    raise ValueError("unknown_release")

                validated_pkgs.append({"package": pname, "version": pver})

            validated_pkgs.sort(key=lambda x: x["package"])

            with self.conn:
                self.conn.execute("DELETE FROM deployment_packages WHERE deployment_id = ?", (dep_id,))
                for p in validated_pkgs:
                    self.conn.execute("INSERT INTO deployment_packages (deployment_id, package, version) VALUES (?, ?, ?)",
                                      (dep_id, p["package"], p["version"]))
                self.conn.execute("UPDATE deployments SET last_scan_day = ? WHERE deployment_id = ?", (req_day, dep_id))
                if req_day > self.get_highest_accepted_day():
                    self.set_highest_accepted_day(req_day)

            self.evaluate_exposures_for_deployment(dep_id, req_day)

            updated_dep = self.get_deployment(dep_id)
            return 200, {"deployment": updated_dep}

        # POST /deployments/{deployment_id}/changes
        if path.startswith("/deployments/") and path.endswith("/changes"):
            parts = path.strip("/").split("/")
            dep_id = parts[1]
            try:
                validate_id(dep_id)
            except ValueError:
                raise ValueError("Invalid deployment_id")

            dep = self.get_deployment(dep_id)
            if not dep:
                raise ValueError("not_found: Deployment not found")

            crit = body.get("criticality")
            wins = body.get("windows")

            if crit is None and wins is None:
                raise ValueError("At least criticality or windows must be provided")

            if crit is not None:
                if not isinstance(crit, int) or not (1 <= crit <= 5):
                    raise ValueError("Invalid criticality")
            if wins is not None:
                if not isinstance(wins, list) or not wins or not all(isinstance(w, int) and 0 <= w <= 6 for w in wins) or len(wins) != len(set(wins)):
                    raise ValueError("Invalid windows")

            new_crit = crit if crit is not None else dep["criticality"]
            new_wins = wins if wins is not None else dep["windows"]

            with self.conn:
                self.conn.execute("UPDATE deployments SET criticality = ?, windows = ? WHERE deployment_id = ?",
                                  (new_crit, json.dumps(new_wins), dep_id))
                self.conn.execute("INSERT OR REPLACE INTO deployment_changes (deployment_id, day, criticality, windows) VALUES (?, ?, ?, ?)",
                                  (dep_id, req_day, crit, json.dumps(wins) if wins is not None else None))
                if req_day > self.get_highest_accepted_day():
                    self.set_highest_accepted_day(req_day)

            updated_dep = self.get_deployment(dep_id)
            return 200, {"deployment": updated_dep}

        # POST /tokens
        if path == "/tokens":
            team_id = body.get("team_id")
            new_token = body.get("token")
            role_type = body.get("role")
            feed_flag = body.get("feed")
            scanner_flag = body.get("scanner")

            keys_present = [k for k in ["role", "feed", "scanner"] if k in body]
            if "team_id" not in body or len(keys_present) != 1 or not isinstance(new_token, str) or not new_token:
                raise ValueError("Invalid token rotation body")

            try:
                validate_id(team_id)
            except ValueError:
                raise ValueError("Invalid team_id")

            cur.execute("SELECT 1 FROM teams WHERE team_id = ?", (team_id,))
            if not cur.fetchone():
                raise ValueError("not_found: Team not found")

            if self.is_token_known(new_token):
                raise ValueError("token_taken")

            target_role = role_type if role_type else ("feed" if feed_flag else "scanner")

            with self.conn:
                self.conn.execute("DELETE FROM tokens WHERE team_id = ? AND role = 'team'", (team_id,))
                self.conn.execute("INSERT INTO tokens (token, role, team_id) VALUES (?, ?, ?)", (new_token, target_role, team_id if target_role == "team" else None))
                self.conn.execute("INSERT INTO token_history (token) VALUES (?)", (new_token,))
                if req_day > self.get_highest_accepted_day():
                    self.set_highest_accepted_day(req_day)

            return 200, {"token": {"team_id": team_id, "day": req_day}}

        # POST /plans
        if path == "/plans":
            slots = body.get("slots")
            if not isinstance(slots, int) or not (0 <= slots <= 1000):
                raise ValueError("Invalid slots")

            cur.execute("SELECT 1 FROM plans WHERE day = ?", (req_day,))
            if cur.fetchone():
                raise ValueError("already_planned")

            # Implement Starting Policy (§14)
            # 1. List open exposures on a deployment whose windows include plan's day (d mod 7 in windows)
            # and which some released version newer than the one deployment runs would close.
            d = req_day
            mod7 = d % 7

            cur.execute("""
                SELECT e.deployment_id, e.advisory_id, e.package, e.version, e.fix_by,
                       a.severity, a.exploited_day, a.ranges, d.windows
                FROM exposures e
                JOIN advisories a ON e.advisory_id = a.advisory_id
                JOIN deployments d ON e.deployment_id = d.deployment_id
            """)
            all_exposures = cur.fetchall()

            candidate_list = []
            for exp in all_exposures:
                wins = json.loads(exp["windows"])
                if mod7 not in wins:
                    continue
                
                dep_id = exp["deployment_id"]
                pkg = exp["package"]
                running_ver = exp["version"]
                adv_id = exp["advisory_id"]
                ranges_data = json.loads(exp["ranges"])

                # Check if some released version newer than running_ver would close the exposure
                # (i.e. released version newer than running_ver and NOT in advisory ranges)
                cur.execute("SELECT version FROM releases WHERE package = ? ORDER BY version ASC", (pkg,))
                releases = cur.fetchall()

                newer_closing_version = None
                oldest_newer_outside_ranges = None

                valid_newer_releases = []
                for rel in releases:
                    rel_ver = rel["version"]
                    if compare_versions(rel_ver, running_ver) > 0:
                        valid_newer_releases.append(rel_ver)

                for rel_ver in valid_newer_releases:
                    # check if rel_ver lies outside every range of that advisory
                    in_any_range = False
                    for r_dict in ranges_data:
                        vr = VersionRange(r_dict.get("introduced"), r_dict.get("fixed"))
                        if vr.contains(rel_ver):
                            in_any_range = True
                            break
                    if not in_any_range:
                        if oldest_newer_outside_ranges is None:
                            oldest_newer_outside_ranges = rel_ver
                        newer_closing_version = rel_ver

                if newer_closing_version is not None:
                    weight = self.compute_exposure_weight(exp, d)
                    candidate_list.append({
                        "weight": weight,
                        "deployment_id": dep_id,
                        "advisory_id": adv_id,
                        "package": pkg,
                        "upgrade_version": oldest_newer_outside_ranges
                    })

            # Rank by weight highest first; on tie, lower deployment_id, then lower advisory_id
            candidate_list.sort(key=lambda x: (-x["weight"], x["deployment_id"], x["advisory_id"]))

            upgrades = []
            upgraded_pairs = set() # (deployment_id, package)

            for cand in candidate_list:
                if len(upgrades) >= slots:
                    break
                pair = (cand["deployment_id"], cand["package"])
                if pair not in upgraded_pairs:
                    upgraded_pairs.add(pair)
                    upgrades.append({
                        "deployment_id": cand["deployment_id"],
                        "package": cand["package"],
                        "version": cand["upgrade_version"]
                    })

            with self.conn:
                self.conn.execute("INSERT INTO plans (day, slots, upgrades) VALUES (?, ?, ?)",
                                  (req_day, slots, json.dumps(upgrades)))
                if req_day > self.get_highest_accepted_day():
                    self.set_highest_accepted_day(req_day)

            return 201, {
                "plan": {
                    "day": req_day,
                    "slots": slots,
                    "upgrades": upgrades
                }
            }

        raise ValueError("Not Found")
