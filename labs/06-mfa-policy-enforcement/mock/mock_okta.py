#!/usr/bin/env python3
"""
A tiny, local stand-in for the pieces of the Okta API this lab touches:
users, authenticators, authenticator enrollment policies, authentication
(sign-on) policies, apps, and a lab-only sign-in simulator.

It is NOT a faithful Okta clone -- it exists so you can run every script in
this lab with zero Okta account, zero risk, before you ever touch a real
tenant. Start it, point OKTA_ORG_URL at it, and go.

Seeded with the same three lab identities used elsewhere in this portfolio
(Jason Stewart, John Peterson, Michael Fowler -- see the Group Access
Management and User Lifecycle Management labs) instead of inventing new
placeholder people, so this lab's policy enforcement is demonstrated
against users that already exist in this account.

    python3 mock_okta.py                 # listens on 127.0.0.1:8780
    python3 mock_okta.py --port 9000      # custom port

Reset all state at any time:  POST /_lab/reset
"""
from __future__ import annotations

import argparse
import itertools
from datetime import datetime, timezone

from flask import Flask, jsonify, request

app = Flask(__name__)

STATE: dict = {"users": {}, "authenticators": {}, "policies": {}, "apps": {}, "events": []}
_id_counter = itertools.count(1)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}{next(_id_counter):06d}"


def log_event(event_type: str, actor: str, target: str, detail: str = "", outcome: str = "SUCCESS") -> None:
    STATE["events"].append(
        {
            "time": now(),
            "eventType": event_type,
            "actor": actor,
            "target": target,
            "detail": detail,
            "outcome": outcome,
        }
    )


SEED_USERS = [
    {"firstName": "Jason", "lastName": "Stewart", "email": "JasonStewart@outlook.com", "department": "IT"},
    {"firstName": "John", "lastName": "Peterson", "email": "JohnPeterson@outlook.com", "department": "Finance"},
    {"firstName": "Michael", "lastName": "Fowler", "email": "michaelfowler@outlook.com", "department": "Admin"},
]


def seed() -> None:
    STATE["users"].clear()
    STATE["authenticators"].clear()
    STATE["policies"].clear()
    STATE["apps"].clear()
    STATE["events"].clear()

    for person in SEED_USERS:
        uid = new_id("00u")
        STATE["users"][uid] = {
            "id": uid,
            "status": "ACTIVE",
            "profile": {
                "firstName": person["firstName"],
                "lastName": person["lastName"],
                "email": person["email"],
                "department": person["department"],
            },
        }

    # Authenticators: Password is always on; Okta Verify and Email start
    # INACTIVE, matching a fresh org's default state until an admin enables
    # them (Step 1 of this lab).
    for aid, key, name, status in [
        ("aut1pass", "okta_password", "Password", "ACTIVE"),
        ("aut2ov", "okta_verify", "Okta Verify", "INACTIVE"),
        ("aut3email", "email", "Email Authentication", "INACTIVE"),
    ]:
        STATE["authenticators"][aid] = {
            "id": aid,
            "key": key,
            "name": name,
            "status": status,
            "settings": {"allowedFor": []},
        }

    log_event("lab.seed", "lab-harness", "-", f"{len(SEED_USERS)} users + 3 authenticators seeded")


def _find_user_by_email(email: str) -> dict | None:
    email_lower = email.lower()
    for user in STATE["users"].values():
        if user["profile"]["email"].lower() == email_lower:
            return user
    return None


# --- lab control endpoints (not part of the real Okta API) -----------------
@app.post("/_lab/reset")
def lab_reset():
    seed()
    return jsonify({"reset": True})


@app.get("/_lab/events")
def lab_events():
    event_type = request.args.get("eventType")
    events = STATE["events"]
    if event_type:
        events = [e for e in events if event_type in e["eventType"]]
    return jsonify(events)


@app.get("/_lab/state")
def lab_state():
    return jsonify({"users": STATE["users"], "authenticators": STATE["authenticators"], "policies": STATE["policies"], "apps": STATE["apps"]})


# --- Users (read-only lookups needed by this lab) ---------------------------
@app.get("/api/v1/users")
def list_users():
    search = request.args.get("search", "")
    users = list(STATE["users"].values())
    if search:
        term = search.split('"')[1].lower() if '"' in search else search.lower()
        users = [u for u in users if term in u["profile"]["email"].lower()]
    return jsonify(users)


@app.get("/api/v1/users/<uid>")
def get_user(uid):
    user = STATE["users"].get(uid)
    if not user:
        return jsonify({"errorSummary": "Not found"}), 404
    return jsonify(user)


# --- Authenticators ----------------------------------------------------
@app.get("/api/v1/authenticators")
def list_authenticators():
    return jsonify(list(STATE["authenticators"].values()))


@app.post("/api/v1/authenticators/<aid>/lifecycle/activate")
def activate_authenticator(aid):
    authenticator = STATE["authenticators"].get(aid)
    if not authenticator:
        return jsonify({"errorSummary": "Not found"}), 404
    body = request.get_json(silent=True) or {}
    authenticator["status"] = "ACTIVE"
    if "methods" in body:
        authenticator["settings"]["allowedFor"] = body["methods"]
    log_event(
        "system.authenticator.lifecycle.activate",
        "admin",
        aid,
        f"{authenticator['name']} enabled (methods: {authenticator['settings']['allowedFor']})",
    )
    return jsonify(authenticator), 200


# --- Policies (shared shape for MFA_ENROLL and ACCESS_POLICY types) --------
@app.post("/api/v1/policies")
def create_policy():
    body = request.get_json(force=True)
    pid = new_id("rst")
    STATE["policies"][pid] = {
        "id": pid,
        "type": body.get("type"),
        "name": body.get("name"),
        "description": body.get("description", ""),
        "status": "INACTIVE",
        "rules": [],
    }
    log_event("policy.lifecycle.create", "admin", pid, f"{body.get('type')}: {body.get('name')}")
    return jsonify(STATE["policies"][pid]), 201


@app.get("/api/v1/policies")
def list_policies():
    policy_type = request.args.get("type")
    policies = list(STATE["policies"].values())
    if policy_type:
        policies = [p for p in policies if p["type"] == policy_type]
    return jsonify(policies)


@app.post("/api/v1/policies/<pid>/rules")
def create_policy_rule(pid):
    policy = STATE["policies"].get(pid)
    if not policy:
        return jsonify({"errorSummary": "Not found"}), 404
    body = request.get_json(force=True)
    rid = new_id("rul")
    rule = {"id": rid, "name": body.get("name"), "conditions": body.get("conditions", {}), "actions": body.get("actions", {})}
    policy["rules"].append(rule)
    log_event("policy.rule.create", "admin", pid, body.get("name", ""))
    return jsonify(rule), 201


@app.post("/api/v1/policies/<pid>/lifecycle/activate")
def activate_policy(pid):
    policy = STATE["policies"].get(pid)
    if not policy:
        return jsonify({"errorSummary": "Not found"}), 404
    policy["status"] = "ACTIVE"
    log_event("policy.lifecycle.activate", "admin", pid, policy["name"])
    return jsonify(policy), 200


# --- Apps + policy assignment ------------------------------------------
@app.post("/api/v1/apps")
def create_app():
    body = request.get_json(force=True)
    aid = new_id("0oa")
    STATE["apps"][aid] = {"id": aid, "label": body.get("label"), "accessPolicyId": None}
    log_event("application.lifecycle.create", "admin", aid, body.get("label", ""))
    return jsonify(STATE["apps"][aid]), 201


@app.put("/api/v1/apps/<app_id>/policies/<policy_id>")
def assign_policy_to_app(app_id, policy_id):
    target_app = STATE["apps"].get(app_id)
    policy = STATE["policies"].get(policy_id)
    if not target_app or not policy:
        return jsonify({"errorSummary": "Not found"}), 404
    target_app["accessPolicyId"] = policy_id
    log_event("application.policy.update", "admin", app_id, f"accessPolicy -> {policy_id}")
    return jsonify(target_app), 200


# --- Lab-only sign-in simulator ------------------------------------------
# There is no public Okta API to "perform a sign-in" on demand -- real
# authentication happens in the browser against Okta's hosted sign-in page.
# This lab-only endpoint (clearly namespaced under /_lab/, not /api/v1/) plays
# that part so the policy-enforcement decision is visible and testable,
# exactly like scim_push_demo.py plays Okta's part in the lifecycle lab.
@app.post("/_lab/signin")
def simulate_signin():
    body = request.get_json(force=True)
    email = body["email"]
    app_id = body["appId"]
    factor_verified = body.get("factorVerified", False)

    user = _find_user_by_email(email)
    if not user:
        return jsonify({"errorSummary": f"No user with email {email}"}), 404
    target_app = STATE["apps"].get(app_id)
    if not target_app:
        return jsonify({"errorSummary": "Not found"}), 404

    policy = STATE["policies"].get(target_app.get("accessPolicyId")) if target_app.get("accessPolicyId") else None
    requires_mfa = bool(policy and policy["status"] == "ACTIVE" and any(
        r["actions"].get("appSignOn", {}).get("verificationMethod", {}).get("factorMode") == "2FA" for r in policy["rules"]
    ))

    log_event("user.session.start", user["profile"]["email"], app_id, "password verified")

    if requires_mfa and not factor_verified:
        log_event("policy.evaluate_sign_on", user["profile"]["email"], app_id, f"MFA required by {policy['name']}", outcome="DENY")
        return jsonify({"status": "MFA_REQUIRED", "errorSummary": f"Password accepted, but '{policy['name']}' requires a second factor"}), 401

    if requires_mfa and factor_verified:
        log_event("mfa.challenge.verify", user["profile"]["email"], app_id, "Okta Verify push approved")

    log_event("user.authentication.sso", user["profile"]["email"], app_id, "session granted", outcome="SUCCESS")
    return jsonify({"status": "SUCCESS", "user": user["profile"]["email"], "app": target_app["label"], "mfaRequired": requires_mfa}), 200


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8780)
    args = parser.parse_args()
    seed()
    print(f"mock Okta listening on http://127.0.0.1:{args.port}")
    print("export OKTA_ORG_URL=http://127.0.0.1:%d" % args.port)
    print("export OKTA_API_TOKEN=lab-mock-token   # any value works, the mock doesn't check it")
    app.run(host="127.0.0.1", port=args.port)
