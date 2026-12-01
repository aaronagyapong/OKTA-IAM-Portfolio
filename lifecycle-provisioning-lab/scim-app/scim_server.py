#!/usr/bin/env python3
"""
A minimal SCIM 2.0 downstream application, standing in for a "custom app"
that doesn't ship an Okta integration out of the box.

Implements just enough of RFC 7643/7644 for Okta's SCIM provisioning to:
  * create / update / deactivate users it pushes      -> /scim/v2/Users
  * read group membership pushed to it                 -> /scim/v2/Groups
  * be discovered as SCIM-capable                       -> /scim/v2/ServiceProviderConfig

Auth: a static bearer token (OAuth bearer), the simplest option Okta's
"SCIM 2.0 Test App (OAuth Bearer Token)" integration supports out of the box.

Run:
    export SCIM_BEARER_TOKEN=lab-scim-secret
    python3 scim_server.py --port 8779

Point Okta's SCIM provisioning connection at:
    Base URL:     http://<reachable-host>:8779/scim/v2
    Auth Mode:    HTTP Header (Bearer token)
    Bearer Token: the same value as SCIM_BEARER_TOKEN

(For a real Okta org to reach this, the host needs to be internet-reachable --
 see the lab README for the ngrok/tunnel note. For local testing against the
 mock Okta in this lab, scripts/deprovisioning_lifecycle.py and
 scripts/setup_scim_push.py talk to this server directly over HTTP, the same
 way Okta's provisioning engine would.)
"""
from __future__ import annotations

import argparse
import os
import uuid
from datetime import datetime, timezone

from flask import Flask, abort, jsonify, request

app = Flask(__name__)

USERS: dict = {}
GROUPS: dict = {}

SCIM_CONTENT_TYPE = "application/scim+json"


def require_bearer():
    expected = os.environ.get("SCIM_BEARER_TOKEN", "lab-scim-secret")
    auth = request.headers.get("Authorization", "")
    if auth != f"Bearer {expected}":
        abort(401, description="Invalid or missing bearer token")


def scim_user_view(record: dict) -> dict:
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "id": record["id"],
        "userName": record["userName"],
        "name": record.get("name", {}),
        "emails": record.get("emails", []),
        "active": record.get("active", True),
        "meta": {"resourceType": "User", "lastModified": record["lastModified"]},
    }


@app.before_request
def _auth_guard():
    if request.path == "/scim/v2/ServiceProviderConfig":
        return
    require_bearer()


@app.get("/scim/v2/ServiceProviderConfig")
def service_provider_config():
    return jsonify(
        {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
            "patch": {"supported": True},
            "bulk": {"supported": False},
            "authenticationSchemes": [
                {"type": "oauthbearertoken", "name": "OAuth Bearer Token"}
            ],
        }
    )


@app.get("/scim/v2/Users")
def list_users():
    filt = request.args.get("filter")
    results = list(USERS.values())
    if filt and 'userName eq "' in filt:
        target = filt.split('userName eq "')[1].rstrip('"')
        results = [u for u in results if u["userName"] == target]
    return jsonify(
        {
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
            "totalResults": len(results),
            "Resources": [scim_user_view(u) for u in results],
        }
    )


@app.post("/scim/v2/Users")
def create_user():
    body = request.get_json(force=True)
    user_name = body.get("userName")
    if not user_name:
        return jsonify({"detail": "userName is required"}), 400
    for u in USERS.values():
        if u["userName"] == user_name:
            return jsonify({"detail": "User already exists", "status": "409"}), 409
    uid = str(uuid.uuid4())
    record = {
        "id": uid,
        "userName": user_name,
        "name": body.get("name", {}),
        "emails": body.get("emails", []),
        "active": body.get("active", True),
        "lastModified": datetime.now(timezone.utc).isoformat(),
    }
    USERS[uid] = record
    return jsonify(scim_user_view(record)), 201


@app.get("/scim/v2/Users/<uid>")
def get_user(uid):
    record = USERS.get(uid)
    if not record:
        return jsonify({"detail": "Not found"}), 404
    return jsonify(scim_user_view(record))


@app.patch("/scim/v2/Users/<uid>")
def patch_user(uid):
    """Okta sends a PATCH with 'active: false' on deactivate -- this is the
    hand-off point where Okta's user lifecycle reaches a downstream app."""
    record = USERS.get(uid)
    if not record:
        return jsonify({"detail": "Not found"}), 404
    body = request.get_json(force=True)
    for op in body.get("Operations", []):
        value = op.get("value", {})
        if isinstance(value, dict) and "active" in value:
            record["active"] = value["active"]
    record["lastModified"] = datetime.now(timezone.utc).isoformat()
    return jsonify(scim_user_view(record))


@app.put("/scim/v2/Users/<uid>")
def replace_user(uid):
    record = USERS.get(uid)
    if not record:
        return jsonify({"detail": "Not found"}), 404
    body = request.get_json(force=True)
    record.update(
        {
            "name": body.get("name", record.get("name", {})),
            "emails": body.get("emails", record.get("emails", [])),
            "active": body.get("active", record.get("active", True)),
            "lastModified": datetime.now(timezone.utc).isoformat(),
        }
    )
    return jsonify(scim_user_view(record))


@app.delete("/scim/v2/Users/<uid>")
def delete_user(uid):
    if uid not in USERS:
        return jsonify({"detail": "Not found"}), 404
    del USERS[uid]
    return "", 204


@app.get("/scim/v2/Groups")
def list_groups():
    return jsonify(
        {
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
            "totalResults": len(GROUPS),
            "Resources": list(GROUPS.values()),
        }
    )


@app.post("/scim/v2/Groups")
def create_group():
    body = request.get_json(force=True)
    gid = str(uuid.uuid4())
    GROUPS[gid] = {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
        "id": gid,
        "displayName": body.get("displayName"),
        "members": body.get("members", []),
    }
    return jsonify(GROUPS[gid]), 201


@app.patch("/scim/v2/Groups/<gid>")
def patch_group(gid):
    """This is where a Group Push membership delta lands."""
    group = GROUPS.get(gid)
    if not group:
        return jsonify({"detail": "Not found"}), 404
    body = request.get_json(force=True)
    for op in body.get("Operations", []):
        if op.get("op", "").lower() == "add":
            group.setdefault("members", []).extend(op.get("value", []))
        elif op.get("op", "").lower() == "remove":
            remove_ids = {m.get("value") for m in op.get("value", [])}
            group["members"] = [m for m in group.get("members", []) if m.get("value") not in remove_ids]
    return jsonify(group)


@app.get("/_lab/dump")
def dump():
    """Not part of SCIM -- lets the lab scripts show you what landed here."""
    return jsonify({"users": USERS, "groups": GROUPS})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8779)
    args = parser.parse_args()
    print(f"SCIM downstream app listening on http://127.0.0.1:{args.port}/scim/v2")
    print(f"Bearer token: {os.environ.get('SCIM_BEARER_TOKEN', 'lab-scim-secret')}")
    app.run(host="127.0.0.1", port=args.port)
