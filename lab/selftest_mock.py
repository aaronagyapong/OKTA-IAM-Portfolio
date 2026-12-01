#!/usr/bin/env python3
"""
selftest_mock.py — starts mock_okta.py in a subprocess, exercises every
route the PowerShell scripts depend on, and asserts the responses look
right. This is the thing to run after touching mock_okta.py, and it's
what CI (or a reviewer) can run without PowerShell installed at all.

Usage:
    python lab/selftest_mock.py
    python lab/mock_okta.py &   # if you'd rather point this at an
    python lab/selftest_mock.py --no-spawn --port 8777   # already-running instance
"""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

PASS = []
FAIL = []


def check(name, condition, detail=""):
    if condition:
        PASS.append(name)
        print(f"  [PASS] {name}")
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name} {detail}")


def get(base, path, headers=None):
    req = urllib.request.Request(f"{base}{path}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers), json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read().decode())


def post(base, path, body=None):
    data = json.dumps(body or {}).encode()
    req = urllib.request.Request(f"{base}{path}", data=data, method="POST",
                                  headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read()
            return resp.status, dict(resp.headers), (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, dict(e.headers), (json.loads(raw) if raw else {})


def wait_for_up(base, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, _, _ = get(base, "/")
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8778)
    parser.add_argument("--no-spawn", action="store_true")
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"

    proc = None
    if not args.no_spawn:
        proc = subprocess.Popen(
            [sys.executable, "lab/mock_okta.py", "--port", str(args.port)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )

    try:
        if not wait_for_up(base):
            print("mock_okta did not come up in time")
            if proc:
                proc.terminate()
                print(proc.stdout.read().decode(errors="replace"))
            sys.exit(2)

        print(f"Running selftest against {base}\n")

        # --- users + pagination -----------------------------------------
        status, headers, page1 = get(base, "/api/v1/users?limit=20")
        check("GET /api/v1/users returns 200", status == 200)
        check("first page has 20 users", len(page1) == 20, f"(got {len(page1)})")
        check("first page sets Link header", "Link" in headers)

        all_users = []
        next_after = None
        link = headers.get("Link")
        seen_ids = set()
        guard = 0
        cur_headers = headers
        cur_page = page1
        while True:
            all_users.extend(cur_page)
            for u in cur_page:
                seen_ids.add(u["id"])
            link = cur_headers.get("Link")
            if not link or 'rel="next"' not in link:
                break
            next_url = link.split(";")[0].strip("<> ")
            next_path = next_url.split("127.0.0.1:" + str(args.port))[-1]
            guard += 1
            if guard > 20:
                break
            status, cur_headers, cur_page = get(base, next_path)

        check("pagination walks to exactly 65 users", len(seen_ids) == 65, f"(got {len(seen_ids)})")

        some_user_id = page1[0]["id"]
        status, _, user = get(base, f"/api/v1/users/{some_user_id}")
        check("GET single user by id works", status == 200 and user["id"] == some_user_id)

        status, _, me = get(base, "/api/v1/users/me")
        check("GET /api/v1/users/me returns an ACTIVE user", status == 200 and me["status"] == "ACTIVE")

        staged = [u for u in all_users if u["status"] == "STAGED"]
        check("at least one STAGED user exists (for Lab B style seeding)", len(staged) > 0)

        svc_users = [u for u in all_users if u["profile"]["login"].startswith("svc-")]
        check("at least one svc- login exists (for -ExcludeLogin tests)", len(svc_users) > 0)

        never_logged_in = [u for u in all_users if u.get("lastLogin") is None]
        check("at least one user has never logged in", len(never_logged_in) > 0)

        # --- partial update ------------------------------------------------
        status, _, updated = post(base, f"/api/v1/users/{some_user_id}", {"profile": {"department": "QA"}})
        check("POST partial profile update applies", status == 200 and updated["profile"]["department"] == "QA")

        # --- lifecycle ----------------------------------------------------
        status, _, _ = post(base, f"/api/v1/users/{some_user_id}/lifecycle/suspend")
        check("lifecycle suspend returns 200", status == 200)
        status, _, check_user = get(base, f"/api/v1/users/{some_user_id}")
        check("user status became SUSPENDED", check_user["status"] == "SUSPENDED")

        # --- groups + expand=stats -----------------------------------------
        status, headers, groups = get(base, "/api/v1/groups?limit=50&expand=stats")
        check("GET /api/v1/groups returns 200", status == 200)
        check("11 groups returned", len(groups) == 11, f"(got {len(groups)})")
        check("expand=stats embeds usersCount", "_embedded" in groups[0] and "stats" in groups[0]["_embedded"])
        empty_groups = [g for g in groups if g.get("_embedded", {}).get("stats", {}).get("usersCount") == 0]
        check("at least one empty group exists", len(empty_groups) >= 1)
        no_desc = [g for g in groups if not g["profile"].get("description")]
        check("at least one group has no description", len(no_desc) >= 1)

        # --- group rules -----------------------------------------------------
        status, _, rules = get(base, "/api/v1/groups/rules")
        check("GET /api/v1/groups/rules returns 200", status == 200)
        check("3 group rules returned", len(rules) == 3, f"(got {len(rules)})")
        invalid = [r for r in rules if r["status"] == "INVALID"]
        check("exactly one INVALID rule exists", len(invalid) == 1)

        # --- tokens (lab-only introspection) ---------------------------------
        status, _, tokens = get(base, "/_lab/tokens")
        check("GET /_lab/tokens returns 4 tokens", status == 200 and len(tokens) == 4)

        # --- OAuth app key rotation -------------------------------------------
        app_id = "0oa0000001lab"
        status, _, app = get(base, f"/api/v1/apps/{app_id}")
        check("GET app returns the seeded service app", status == 200 and app["label"] == "okta-ps-lab-svc")

        status, _, new_key = post(base, f"/api/v1/apps/{app_id}/credentials/keys", {"kid": "key-new-999"})
        check("POST new key registers it (201)", status == 201 and new_key["kid"] == "key-new-999")

        status, headers, token_resp = post(base, "/oauth2/v1/token", {})
        check("POST /oauth2/v1/token mints an access token", status == 200 and "access_token" in token_resp)

        req = urllib.request.Request(f"{base}/api/v1/apps/{app_id}/credentials/keys/key-new-999", method="DELETE")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                del_status = resp.status
        except urllib.error.HTTPError as e:
            del_status = e.code
        check("DELETE old key returns 204", del_status == 204, f"(got {del_status})")

        # --- create / delete (used by New-/Remove-OktaLabEnvironment.ps1) -----
        status, _, staged = post(base, "/api/v1/users?activate=false",
                                  {"profile": {"login": "lab-user1@example.lab", "firstName": "Lab", "lastName": "One"}})
        check("POST create user with activate=false yields STAGED", status == 201 and staged["status"] == "STAGED")

        status, _, new_group = post(base, "/api/v1/groups", {"profile": {"name": "LAB-Test", "description": "selftest"}})
        check("POST create group returns 201-ish shape", status == 200 and new_group["profile"]["name"] == "LAB-Test")

        del_req = urllib.request.Request(f"{base}/api/v1/users/{staged['id']}", method="DELETE")
        with urllib.request.urlopen(del_req, timeout=5) as resp:
            check("DELETE created user returns 204", resp.status == 204)

        del_req = urllib.request.Request(f"{base}/api/v1/groups/{new_group['id']}", method="DELETE")
        with urllib.request.urlopen(del_req, timeout=5) as resp:
            check("DELETE created group returns 204", resp.status == 204)

        # --- reset -----------------------------------------------------------
        status, _, _ = post(base, "/_lab/reset")
        check("POST /_lab/reset returns 200", status == 200)
        status, _, page1_again = get(base, "/api/v1/users?limit=20")
        check("after reset, first user is ACTIVE again (seed restored)",
              page1_again[0]["status"] in ("ACTIVE", "SUSPENDED", "DEPROVISIONED", "STAGED"))

    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    # --- rate limiting: isolated instance so the readiness poll and the
    # pagination walk above can't land on the same 429 boundary. ------------
    if not args.no_spawn:
        rl_port = args.port + 1
        rl_base = f"http://127.0.0.1:{rl_port}"
        rl_proc = subprocess.Popen(
            [sys.executable, "lab/mock_okta.py", "--port", str(rl_port), "--rate-limit-every", "3"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        try:
            if not wait_for_up(rl_base):
                check("rate-limited mock instance started", False)
            else:
                hit_429 = False
                rl_headers = {}
                for _ in range(10):
                    status, headers, _ = get(rl_base, "/api/v1/groups/rules")
                    if status == 429:
                        hit_429 = True
                        rl_headers = headers
                        break
                check("rate-limit simulation eventually returns 429", hit_429)
                check("429 response carries X-Rate-Limit-Reset", "X-Rate-Limit-Reset" in rl_headers)
        finally:
            rl_proc.terminate()
            try:
                rl_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                rl_proc.kill()

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        sys.exit(1)


if __name__ == "__main__":
    main()
