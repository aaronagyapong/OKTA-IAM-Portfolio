#!/usr/bin/env python3
"""
A tiny, local stand-in for the pieces of the Okta API this lab touches:
users, their lifecycle status, groups, and group rules.

It is NOT a faithful Okta clone -- it exists so you can run every script in
this lab with zero Okta account, zero risk, before you ever touch a real
tenant. Start it, point OKTA_ORG_URL at it, and go.

    python3 mock_okta.py                 # listens on 127.0.0.1:8778
    python3 mock_okta.py --port 9000      # custom port
    python3 mock_okta.py --seed-stale 5   # seed N pre-existing users

Reset all state at any time:  POST /_lab/reset
"""
from __future__ import annotations

import argparse
import itertools
import uuid
from datetime import datetime, timezone

from flask import Flask, jsonify, request

app = Flask(__name__)

STATE: dict = {"users": {}, "groups": {}, "rules": {}, "events": []}
_id_counter = itertools.count(1)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}{next(_id_counter):06d}{uuid.uuid4().hex[:4]}"


def log_event(action: str, target_id: str, detail: str = "") -> None:
    STATE["events"].append(
        {"time": now(), "action": action, "target": target_id, "detail": detail}
    )


def seed(stale_count: int) -> None:
    STATE["users"].clear()
    STATE["groups"].clear()
    STATE["rules"].clear()
    STATE["events"].clear()
    for i in range(stale_count):
        uid = new_id("00u")
        STATE["users"][uid] = {
            "id": uid,
            "status": "ACTIVE",
            "profile": {
                "firstName": "Seed",
                "lastName": f"User{i}",
                "email": f"seed.user{i}@lab.local",
                "department": "Engineering" if i % 2 == 0 else "Finance",
            },
            "created": now(),
        }
    log_event("SEED", "-", f"{stale_count} users seeded")


@app.before_request
def _log_request():
    if request.path != "/_lab/events":
        pass  # keep the mock quiet; use /_lab/events to inspect activity


# --- lab control endpoints (not part of the real Okta API) -----------------
@app.post("/_lab/reset")
def lab_reset():
    seed(int(request.args.get("seed", 0)))
    return jsonify({"reset": True})


@app.get("/_lab/events")
def lab_events():
    return jsonify(STATE["events"])


@app.get("/_lab/state")
def lab_state():
    return jsonify(
        {
            "users": STATE["users"],
            "groups": STATE["groups"],
            "rules": STATE["rules"],
        }
    )


# --- Users -------------------------------------------------------------
@app.post("/api/v1/users")
def create_user():
    body = request.get_json(force=True)
    activate = request.args.get("activate", "false") == "true"
    uid = new_id("00u")
    STATE["users"][uid] = {
        "id": uid,
        "status": "ACTIVE" if activate else "STAGED",
        "profile": body.get("profile", {}),
        "created": now(),
    }
    log_event("CREATE", uid, STATE["users"][uid]["status"])
    return jsonify(STATE["users"][uid]), 201


@app.get("/api/v1/users/<uid>")
def get_user(uid):
    user = STATE["users"].get(uid)
    if not user:
        return jsonify({"errorSummary": "Not found"}), 404
    return jsonify(user)


def _transition(uid, allowed_from, new_status, action):
    user = STATE["users"].get(uid)
    if not user:
        return jsonify({"errorSummary": "Not found"}), 404
    if user["status"] not in allowed_from:
        return (
            jsonify(
                {
                    "errorSummary": (
                        f"Cannot {action} a user in status {user['status']} "
                        f"(allowed from: {', '.join(allowed_from)})"
                    )
                }
            ),
            400,
        )
    user["status"] = new_status
    log_event(action.upper(), uid, f"{user['status']}")
    return jsonify({}), 200


@app.post("/api/v1/users/<uid>/lifecycle/suspend")
def suspend_user(uid):
    return _transition(uid, {"ACTIVE"}, "SUSPENDED", "suspend")


@app.post("/api/v1/users/<uid>/lifecycle/unsuspend")
def unsuspend_user(uid):
    return _transition(uid, {"SUSPENDED"}, "ACTIVE", "unsuspend")


@app.post("/api/v1/users/<uid>/lifecycle/deactivate")
def deactivate_user(uid):
    return _transition(uid, {"ACTIVE", "SUSPENDED", "STAGED", "PROVISIONED"}, "DEACTIVATED", "deactivate")


@app.delete("/api/v1/users/<uid>")
def delete_user(uid):
    user = STATE["users"].get(uid)
    if not user:
        return jsonify({"errorSummary": "Not found"}), 404
    if user["status"] != "DEACTIVATED":
        return (
            jsonify(
                {
                    "errorSummary": (
                        "Okta requires a user to be DEACTIVATED before it can be deleted "
                        f"(current status: {user['status']})"
                    )
                }
            ),
            400,
        )
    del STATE["users"][uid]
    log_event("DELETE", uid, "permanently removed")
    return "", 204


# --- Groups & dynamic group rules ---------------------------------------
@app.post("/api/v1/groups")
def create_group():
    body = request.get_json(force=True)
    gid = new_id("00g")
    STATE["groups"][gid] = {
        "id": gid,
        "profile": body.get("profile", {}),
        "members": [],
    }
    log_event("CREATE_GROUP", gid, body.get("profile", {}).get("name", ""))
    return jsonify(STATE["groups"][gid]), 201


@app.post("/api/v1/groups/rules")
def create_group_rule():
    body = request.get_json(force=True)
    rid = new_id("0pr")
    STATE["rules"][rid] = {
        "id": rid,
        "status": "INACTIVE",
        "name": body.get("name"),
        "conditions": body.get("conditions"),
        "actions": body.get("actions"),
    }
    log_event("CREATE_RULE", rid, body.get("name", ""))
    return jsonify(STATE["rules"][rid]), 201


def _expr_matches(expression: str, profile: dict) -> bool:
    """Evaluate a tiny subset of Okta expression language: user.profile.X=="Y" """
    try:
        left, right = expression.split("==")
        attr = left.strip().split(".")[-1]
        value = right.strip().strip('"')
        return str(profile.get(attr, "")) == value
    except Exception:
        return False


@app.post("/api/v1/groups/rules/<rid>/lifecycle/activate")
def activate_group_rule(rid):
    rule = STATE["rules"].get(rid)
    if not rule:
        return jsonify({"errorSummary": "Not found"}), 404
    rule["status"] = "ACTIVE"
    expr = rule["conditions"]["expression"]["value"]
    target_groups = rule["actions"]["assignUserToGroups"]["groupIds"]
    matched = []
    for uid, user in STATE["users"].items():
        if _expr_matches(expr, user["profile"]):
            for gid in target_groups:
                group = STATE["groups"].get(gid)
                if group and uid not in group["members"]:
                    group["members"].append(uid)
            matched.append(uid)
    log_event("ACTIVATE_RULE", rid, f"matched {len(matched)} users -> {target_groups}")
    return jsonify({"status": "ACTIVE", "matched_users": matched}), 200


@app.get("/api/v1/groups/<gid>")
def get_group(gid):
    group = STATE["groups"].get(gid)
    if not group:
        return jsonify({"errorSummary": "Not found"}), 404
    return jsonify(group)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8778)
    parser.add_argument("--seed-stale", type=int, default=0)
    args = parser.parse_args()
    seed(args.seed_stale)
    print(f"mock Okta listening on http://127.0.0.1:{args.port}")
    print("export OKTA_ORG_URL=http://127.0.0.1:%d" % args.port)
    print("export OKTA_API_TOKEN=lab-mock-token   # any value works, the mock doesn't check it")
    app.run(host="127.0.0.1", port=args.port)
