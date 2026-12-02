#!/usr/bin/env bash
# One-command, risk-free run of the whole lab against the local mock --
# no Okta account needed. Starts the mock, runs all four steps in order
# against this account's real seeded users (Jason Stewart, John Peterson,
# Michael Fowler), prints what happened, and cleans up on exit.
set -euo pipefail
cd "$(dirname "$0")"

MOCK_PORT=8780

cleanup() {
  [[ -n "${MOCK_PID:-}" ]] && kill "$MOCK_PID" 2>/dev/null || true
}
trap cleanup EXIT

echo "== starting mock Okta on :$MOCK_PORT =="
python3 mock/mock_okta.py --port "$MOCK_PORT" > /tmp/lab06_mock_okta.log 2>&1 &
MOCK_PID=$!

sleep 1.5

export OKTA_ORG_URL="http://127.0.0.1:$MOCK_PORT"
export OKTA_API_TOKEN="lab-mock-token"
export PYTHONPATH="$(pwd)/scripts"

echo
echo "################## 1/4  Enable authenticators ##################"
python3 scripts/configure_authenticators.py

echo
echo "################## 2/4  Authenticator Enrollment Policy ##################"
python3 scripts/setup_enrollment_policy.py

echo
echo "################## 3/4  Authentication Policy (require MFA) ##################"
SETUP_OUTPUT="$(python3 scripts/setup_mfa_policy.py)"
echo "$SETUP_OUTPUT"
APP_ID="$(echo "$SETUP_OUTPUT" | grep -oP 'APP_ID=\K\S+')"

echo
echo "################## 4/4  Test sign-in as Jason Stewart ##################"
echo "--- attempt 1: password only (no second factor yet) ---"
python3 scripts/simulate_signin.py --email JasonStewart@outlook.com --app-id "$APP_ID" || true
echo
echo "--- attempt 2: password + Okta Verify push approved ---"
python3 scripts/simulate_signin.py --email JasonStewart@outlook.com --app-id "$APP_ID" --factor-verified

echo
echo "################## Bonus: audit trail (mock /_lab/events) ##################"
curl -s "http://127.0.0.1:$MOCK_PORT/_lab/events?eventType=mfa.challenge.verify" | python3 -m json.tool

echo
echo "All four steps completed successfully against the local mock."
