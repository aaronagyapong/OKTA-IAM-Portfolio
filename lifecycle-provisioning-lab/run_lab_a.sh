#!/usr/bin/env bash
# One-command, risk-free run of the whole lab against the local mock --
# no Okta account needed. Starts both local servers, runs all three demos
# in order, prints what happened, and cleans up after itself.
set -euo pipefail
cd "$(dirname "$0")"

MOCK_PORT=8778
SCIM_PORT=8779

cleanup() {
  [[ -n "${MOCK_PID:-}" ]] && kill "$MOCK_PID" 2>/dev/null || true
  [[ -n "${SCIM_PID:-}" ]] && kill "$SCIM_PID" 2>/dev/null || true
}
trap cleanup EXIT

echo "== starting mock Okta on :$MOCK_PORT =="
python3 mock/mock_okta.py --port "$MOCK_PORT" --seed-stale 6 > /tmp/lab_mock_okta.log 2>&1 &
MOCK_PID=$!

echo "== starting downstream SCIM app on :$SCIM_PORT =="
SCIM_BEARER_TOKEN=lab-scim-secret python3 scim-app/scim_server.py --port "$SCIM_PORT" > /tmp/lab_scim_app.log 2>&1 &
SCIM_PID=$!

sleep 1.5

export OKTA_ORG_URL="http://127.0.0.1:$MOCK_PORT"
export OKTA_API_TOKEN="lab-mock-token"
export SCIM_APP_URL="http://127.0.0.1:$SCIM_PORT/scim/v2"
export SCIM_BEARER_TOKEN="lab-scim-secret"

echo
echo "################## 1/3  Dynamic group rule (entitlement assignment) ##################"
python3 scripts/setup_group_rules.py --department Engineering --group "LAB-Engineering-Apps"

echo
echo "################## 2/3  SCIM provisioning to a downstream app ########################"
python3 scripts/scim_push_demo.py

echo
echo "################## 3/3  Deprovisioning: suspend vs deactivate vs delete ##############"
python3 scripts/deprovisioning_lifecycle.py --first Jane --last Doe --department Finance

echo
echo "All three demos completed successfully against the local mock."
