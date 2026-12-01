#!/usr/bin/env python3
"""
mock_okta.py — a small, dependency-free stand-in for the slice of the Okta
REST API that the scripts in scripts/ actually call.

This is NOT a faithful Okta clone. It exists so Lab A (the local mock) can
be run with no Okta org, no credentials, and no risk, while still exercising
the real code paths in module/OktaLab.psm1 and the four scripts: pagination
via Link headers, 429 handling via X-Rate-Limit-Reset, partial user updates,
group rule status, and OAuth app key rotation.

Seed data (deterministic — same every run unless --seed is changed):
  * 65 users: a mix of ACTIVE / SUSPENDED / DEPROVISIONED / STAGED, with
    lastLogin values spread from "today" to "400+ days ago" and a handful
    that have never logged in. A few logins start with "svc-" so
    -ExcludeLogin 'svc-*' has something to exclude.
  * 11 groups: one empty, two with admin-sounding names, one with no
    description, one marked as rule-managed, one marked as app-imported,
    and the rest generic.
  * 3 group rules: 2 ACTIVE, 1 INVALID.
  * 4 API tokens (lab-only; real Okta does not expose a "list my SSWS
    tokens" endpoint over the public API — see /_lab/tokens below), at
    different ages, for the token-rotation-audit demo.
  * 1 OAuth service app with one registered signing key, for the
    RotateJwk demo (POST/DELETE .../credentials/keys).

Run:
    python lab/mock_okta.py
    python lab/mock_okta.py --port 8777 --rate-limit-every 9 --no-group-stats

Reset seed data without restarting the process:
    curl -X POST http://127.0.0.1:8777/_lab/reset
"""

import argparse
import json
import random
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

LOCK = threading.Lock()
STATE = {}
ARGS = None
REQUEST_COUNTER = {"n": 0}


def iso(dt):
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def now():
    return datetime.now(timezone.utc)


def seed_state(seed=1337):
    rng = random.Random(seed)
    t0 = now()

    # ---- users -------------------------------------------------------
    users = []
    statuses_cycle = (["ACTIVE"] * 5 + ["SUSPENDED"] + ["DEPROVISIONED"] + ["STAGED"])
    for i in range(1, 66):
        login = f"user{i:03d}@lab.local" if i % 13 != 0 else f"svc-bot{i:03d}@lab.local"
        status = rng.choice(statuses_cycle)

        if status == "STAGED":
            last_login = None  # staged users have never signed in
        elif i % 7 == 0:
            last_login = None  # a handful of "never logged in" active/suspended users too
        else:
            days_ago = rng.choice([1, 3, 10, 45, 89, 91, 120, 200, 400])
            last_login = t0 - timedelta(days=days_ago)

        users.append({
            "id": f"00u{i:06d}lab",
            "status": status,
            "created": iso(t0 - timedelta(days=rng.randint(30, 900))),
            "lastLogin": iso(last_login),
            "lastUpdated": iso(t0 - timedelta(days=rng.randint(0, 30))),
            "profile": {
                "login": login,
                "email": login,
                "firstName": f"Lab{i:03d}",
                "lastName": "User",
                "department": rng.choice(["IT", "Finance", "Clinical", "Operations", None]),
            },
        })
    STATE["users"] = {u["id"]: u for u in users}

    # ---- groups --------------------------------------------------------
    group_defs = [
        ("Empty-Group", "Created for a project that never started", []),
        ("Admin-Group-1", "Full admin rights for break-glass access", []),
        ("Admin-Group-2", None, []),  # no description -> flagged by audit
        ("Rule-Managed-IT", "Populated automatically by a group rule", []),
        ("App-Imported-Sales", "Imported from an app integration", []),
        ("Finance-Team", "Finance department", []),
        ("Clinical-Staff", "Clinical department", []),
        ("Operations-Team", "Operations department", []),
        ("Helpdesk-Tier1", "Tier 1 helpdesk responders", []),
        ("VPN-Users", "Users with VPN access", []),
        ("Everyone-Lab", "Everyone in the lab org", []),
    ]
    groups = {}
    user_ids = list(STATE["users"].keys())
    for idx, (name, desc, _) in enumerate(group_defs, start=1):
        gid = f"00g{idx:06d}lab"
        member_ids = [] if name == "Empty-Group" else rng.sample(user_ids, k=rng.randint(1, 8))
        groups[gid] = {
            "id": gid,
            "profile": {"name": name, "description": desc},
            "type": "APP_GROUP" if "Imported" in name else "OKTA_GROUP",
            "_memberIds": member_ids,
            "_appCount": 1 if "Imported" in name else rng.randint(0, 3),
        }
    STATE["groups"] = groups

    # ---- group rules -----------------------------------------------------
    STATE["group_rules"] = [
        {
            "id": "0gr0000001lab",
            "name": "IT department to Rule-Managed-IT",
            "status": "ACTIVE",
            "conditions": {"expression": {"value": 'user.department=="IT"'}},
        },
        {
            "id": "0gr0000002lab",
            "name": "Finance department to Finance-Team",
            "status": "ACTIVE",
            "conditions": {"expression": {"value": 'user.department=="Finance"'}},
        },
        {
            "id": "0gr0000003lab",
            "name": "Stale rule referencing a deleted group",
            "status": "INVALID",
            "conditions": {"expression": {"value": 'user.department=="DoesNotExist"'}},
        },
    ]

    # ---- API tokens (lab-only introspection) ------------------------------
    STATE["tokens"] = [
        {"id": "tok-old-ssws", "name": "legacy-ci-token", "createdDays": 410, "lastUsedDays": 2},
        {"id": "tok-mid-ssws", "name": "reporting-token", "createdDays": 120, "lastUsedDays": 1},
        {"id": "tok-new-ssws", "name": "okta-ps-lab", "createdDays": 3, "lastUsedDays": 0},
        {"id": "tok-unused-ssws", "name": "old-migration-token", "createdDays": 300, "lastUsedDays": 250},
    ]

    # ---- OAuth service app + keys ------------------------------------------
    STATE["apps"] = {
        "0oa0000001lab": {
            "id": "0oa0000001lab",
            "label": "okta-ps-lab-svc",
            "signOnMode": "OAUTH_CLIENT",
            "credentials": {"oauthClient": {"client_id": "0oa0000001lab-client"}},
            "_keys": [
                {"kid": "key-seed-001", "created": iso(t0 - timedelta(days=200)), "status": "ACTIVE"}
            ],
        }
    }

    # ---- system log (token-related events only, for Audit mode) -----------
    STATE["logs"] = [
        {"published": iso(t0 - timedelta(days=410)), "eventType": "system.api_token.create",
         "actor": {"displayName": "aaron agyapong"}, "target": [{"displayName": "legacy-ci-token"}]},
        {"published": iso(t0 - timedelta(days=5)), "eventType": "system.api_token.create",
         "actor": {"displayName": "aaron agyapong"}, "target": [{"displayName": "okta-ps-lab"}]},
    ]


def paginate(items, qs):
    limit = int(qs.get("limit", ["50"])[0])
    after = qs.get("after", [None])[0]
    ids = [i["id"] for i in items]
    start = 0
    if after and after in ids:
        start = ids.index(after) + 1
    page = items[start:start + limit]
    next_after = page[-1]["id"] if (start + limit) < len(items) and page else None
    return page, next_after


class Handler(BaseHTTPRequestHandler):
    server_version = "MockOkta/1.0"

    def log_message(self, fmt, *args):
        pass  # keep test output quiet; selftest checks responses, not logs

    # -- helpers ----------------------------------------------------------
    def _send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _maybe_rate_limit(self):
        if not ARGS.rate_limit_every:
            return False
        with LOCK:
            REQUEST_COUNTER["n"] += 1
            n = REQUEST_COUNTER["n"]
        if n % ARGS.rate_limit_every == 0:
            reset = int(time.time()) + 2
            self._send_json(
                429,
                {"errorCode": "E0000047", "errorSummary": "API call exceeded rate limit (lab simulation)"},
                extra_headers={"X-Rate-Limit-Reset": str(reset), "X-Rate-Limit-Limit": "1", "X-Rate-Limit-Remaining": "0"},
            )
            return True
        return False

    # -- routing ------------------------------------------------------------
    def do_GET(self):
        if self._maybe_rate_limit():
            return
        parsed = urlparse(self.path)
        path, qs = parsed.path, parse_qs(parsed.query)

        if path == "/":
            self._send_json(200, {"status": "ok", "service": "mock-okta"})
            return

        if path == "/api/v1/users":
            with LOCK:
                items = sorted(STATE["users"].values(), key=lambda u: u["id"])
                page, next_after = paginate(items, qs)
            headers = {}
            if next_after:
                base = f"http://{self.headers.get('Host')}/api/v1/users?limit={qs.get('limit', ['50'])[0]}&after={next_after}"
                headers["Link"] = f'<{base}>; rel="next"'
            self._send_json(200, [self._public_user(u) for u in page], headers)
            return

        if path == "/api/v1/users/me":
            with LOCK:
                # Lab stand-in for "whoever the configured token belongs to" -
                # the mock has no real session, so this just returns the
                # first ACTIVE seeded user, which is enough to prove a token
                # authenticates at all (the only thing SwapSsws needs).
                me = next(u for u in STATE["users"].values() if u["status"] == "ACTIVE")
                self._send_json(200, self._public_user(me))
            return

        m = re.match(r"^/api/v1/users/([^/]+)$", path)
        if m:
            with LOCK:
                u = STATE["users"].get(m.group(1))
            if not u:
                self._send_json(404, {"errorSummary": "Not found"})
                return
            self._send_json(200, self._public_user(u))
            return

        if path == "/api/v1/groups":
            with LOCK:
                items = sorted(STATE["groups"].values(), key=lambda g: g["id"])
                page, next_after = paginate(items, qs)
            headers = {}
            if next_after:
                base = f"http://{self.headers.get('Host')}/api/v1/groups?limit={qs.get('limit', ['50'])[0]}&after={next_after}"
                headers["Link"] = f'<{base}>; rel="next"'
            expand = qs.get("expand", [""])[0]
            use_stats = ("stats" in expand) and not ARGS.no_group_stats
            self._send_json(200, [self._public_group(g, use_stats) for g in page], headers)
            return

        m = re.match(r"^/api/v1/groups/([^/]+)/users$", path)
        if m:
            with LOCK:
                g = STATE["groups"].get(m.group(1))
                if not g:
                    self._send_json(404, {"errorSummary": "Not found"})
                    return
                members = [self._public_user(STATE["users"][uid]) for uid in g["_memberIds"] if uid in STATE["users"]]
            self._send_json(200, members)
            return

        if path == "/api/v1/groups/rules":
            with LOCK:
                self._send_json(200, STATE["group_rules"])
            return

        m = re.match(r"^/api/v1/apps/([^/]+)$", path)
        if m:
            with LOCK:
                app = STATE["apps"].get(m.group(1))
            if not app:
                self._send_json(404, {"errorSummary": "Not found"})
                return
            self._send_json(200, {k: v for k, v in app.items() if not k.startswith("_")})
            return

        if path == "/api/v1/logs":
            with LOCK:
                self._send_json(200, STATE["logs"])
            return

        if path == "/_lab/tokens":
            with LOCK:
                self._send_json(200, STATE["tokens"])
            return

        self._send_json(404, {"errorSummary": f"No mock route for GET {path}"})

    def do_POST(self):
        if self._maybe_rate_limit():
            return
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/_lab/reset":
            with LOCK:
                seed_state(seed=ARGS.seed)
            self._send_json(200, {"reset": True})
            return

        if path == "/api/v1/users":
            qs = parse_qs(parsed.query)
            activate = qs.get("activate", ["true"])[0].lower() != "false"
            body = self._read_json_body()
            with LOCK:
                new_id = f"00u{uuid.uuid4().hex[:9]}lab"
                profile = body.get("profile", {})
                new_user = {
                    "id": new_id,
                    "status": "ACTIVE" if activate else "STAGED",
                    "created": iso(now()),
                    "lastLogin": None,
                    "lastUpdated": iso(now()),
                    "profile": profile,
                }
                STATE["users"][new_id] = new_user
                self._send_json(201, self._public_user(new_user))
            return

        if path == "/api/v1/groups":
            body = self._read_json_body()
            with LOCK:
                new_id = f"00g{uuid.uuid4().hex[:9]}lab"
                new_group = {
                    "id": new_id,
                    "profile": body.get("profile", {}),
                    "type": "OKTA_GROUP",
                    "_memberIds": [],
                    "_appCount": 0,
                }
                STATE["groups"][new_id] = new_group
                self._send_json(200, self._public_group(new_group, use_stats=False))
            return

        m = re.match(r"^/api/v1/users/([^/]+)$", path)
        if m:
            body = self._read_json_body()
            with LOCK:
                u = STATE["users"].get(m.group(1))
                if not u:
                    self._send_json(404, {"errorSummary": "Not found"})
                    return
                if "profile" in body:
                    u["profile"].update(body["profile"])
                u["lastUpdated"] = iso(now())
                self._send_json(200, self._public_user(u))
            return

        m = re.match(r"^/api/v1/users/([^/]+)/lifecycle/(suspend|deactivate|unsuspend|activate)$", path)
        if m:
            uid, action = m.group(1), m.group(2)
            with LOCK:
                u = STATE["users"].get(uid)
                if not u:
                    self._send_json(404, {"errorSummary": "Not found"})
                    return
                u["status"] = {
                    "suspend": "SUSPENDED", "deactivate": "DEPROVISIONED",
                    "unsuspend": "ACTIVE", "activate": "ACTIVE",
                }[action]
            self._send_json(200, {})
            return

        m = re.match(r"^/api/v1/apps/([^/]+)/credentials/keys$", path)
        if m:
            body = self._read_json_body()
            with LOCK:
                app = STATE["apps"].get(m.group(1))
                if not app:
                    self._send_json(404, {"errorSummary": "Not found"})
                    return
                kid = body.get("kid") or f"key-{uuid.uuid4().hex[:8]}"
                new_key = {"kid": kid, "created": iso(now()), "status": "ACTIVE"}
                app["_keys"].append(new_key)
            self._send_json(201, new_key)
            return

        if path == "/oauth2/v1/token":
            # Accept any well-formed client_credentials + client_assertion request
            # from the lab and mint a fake bearer token - enough for
            # Invoke-OktaTokenRotation -Mode RotateJwk to "prove" a new key works.
            self._send_json(200, {"access_token": f"lab-access-{uuid.uuid4().hex}", "token_type": "Bearer", "expires_in": 3600})
            return

        self._send_json(404, {"errorSummary": f"No mock route for POST {path}"})

    def do_DELETE(self):
        if self._maybe_rate_limit():
            return
        path = urlparse(self.path).path

        m = re.match(r"^/api/v1/users/([^/]+)$", path)
        if m:
            with LOCK:
                existed = STATE["users"].pop(m.group(1), None) is not None
            if not existed:
                self._send_json(404, {"errorSummary": "Not found"})
                return
            self._send_response_no_body(204)
            return

        m = re.match(r"^/api/v1/groups/([^/]+)$", path)
        if m:
            with LOCK:
                existed = STATE["groups"].pop(m.group(1), None) is not None
            if not existed:
                self._send_json(404, {"errorSummary": "Not found"})
                return
            self._send_response_no_body(204)
            return

        m = re.match(r"^/api/v1/apps/([^/]+)/credentials/keys/([^/]+)$", path)
        if m:
            app_id, kid = m.group(1), m.group(2)
            with LOCK:
                app = STATE["apps"].get(app_id)
                if not app:
                    self._send_json(404, {"errorSummary": "Not found"})
                    return
                before = len(app["_keys"])
                app["_keys"] = [k for k in app["_keys"] if k["kid"] != kid]
                if len(app["_keys"]) == before:
                    self._send_json(404, {"errorSummary": "Key not found"})
                    return
            self._send_response_no_body(204)
            return
        self._send_json(404, {"errorSummary": f"No mock route for DELETE {path}"})

    def _send_response_no_body(self, status):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    # -- shaping helpers ----------------------------------------------------
    @staticmethod
    def _public_user(u):
        return {k: v for k, v in u.items() if not k.startswith("_")}

    @staticmethod
    def _public_group(g, use_stats):
        out = {"id": g["id"], "profile": g["profile"], "type": g["type"]}
        if use_stats:
            out["_embedded"] = {"stats": {"usersCount": len(g["_memberIds"]), "appsCount": g["_appCount"]}}
        return out


def main():
    global ARGS
    parser = argparse.ArgumentParser(description="Mock Okta API for the local lab (Lab A).")
    parser.add_argument("--port", type=int, default=8777)
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--rate-limit-every", type=int, default=0,
                         help="Return 429 on every Nth request to rehearse rate-limit handling. 0 disables it.")
    parser.add_argument("--no-group-stats", action="store_true",
                         help="Disable ?expand=stats support on /api/v1/groups, to exercise the audit script's fallback path.")
    ARGS = parser.parse_args()

    seed_state(seed=ARGS.seed)

    server = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    print(f"mock_okta listening on http://127.0.0.1:{ARGS.port}  "
          f"(users={len(STATE['users'])}, groups={len(STATE['groups'])}, "
          f"rules={len(STATE['group_rules'])}, tokens={len(STATE['tokens'])}, "
          f"rate_limit_every={ARGS.rate_limit_every or 'off'}, "
          f"group_stats={'off' if ARGS.no_group_stats else 'on'})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
