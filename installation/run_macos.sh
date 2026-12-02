#!/bin/bash
set -e

REPO_URL="https://github.com/thinhparadox/tsetools.git"
REPO_BRANCH="main"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARENT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
if [ -f "$SCRIPT_DIR/fastapi_server.py" ] && [ -f "$SCRIPT_DIR/requirements.txt" ]; then
    REPO_DIR="$SCRIPT_DIR"
elif [ -f "$PARENT_DIR/fastapi_server.py" ] && [ -f "$PARENT_DIR/requirements.txt" ]; then
    REPO_DIR="$PARENT_DIR"
else
    REPO_DIR="$SCRIPT_DIR/tsetools"
    [ -d "$REPO_DIR/.git" ] || git clone --branch "$REPO_BRANCH" --single-branch "$REPO_URL" "$REPO_DIR"
fi
cd "$REPO_DIR"
if [ -d .git ]; then
    git fetch origin "$REPO_BRANCH"
    git checkout "$REPO_BRANCH" 2>/dev/null || git checkout -b "$REPO_BRANCH" "origin/$REPO_BRANCH"
    git pull --ff-only origin "$REPO_BRANCH" || echo "Warning: could not fast-forward the local checkout; continuing with its current files."
fi
[ -x venv/bin/python ] || python3 -m venv venv
# macOS 26 and pip 24.x cannot see the published pydantic-core wheels.
venv/bin/python -m pip install --upgrade "pip>=25.3"
venv/bin/python -m pip install --no-cache-dir -r requirements.txt
venv/bin/python server.py &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT
for _ in {1..30}; do curl --silent --fail http://127.0.0.1:5000/ | grep -q "TSE Tools Suite" && break; sleep 1; done
curl --silent --fail http://127.0.0.1:5000/ | grep -q "TSE Tools Suite" || { echo "The server did not become ready." >&2; exit 1; }
URL="http://127.0.0.1:5000/"
open "$URL"
wait "$SERVER_PID"
