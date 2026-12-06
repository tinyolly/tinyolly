#!/usr/bin/env bash
# Run the local test suites (nothing runs in CI).
#   ./scripts/test-all.sh            fast suites: common, UI/API, receiver, MCP, SRE, scripts, frontend JS, ruff, Go, configs, guards
#   ./scripts/test-all.sh --stack    + e2e against the RUNNING stack (~8 min)
#   ./scripts/test-all.sh --kind     + kind smoke test (throwaway cluster; needs no other kind cluster running)
set -uo pipefail
unset DOCKER_TLS_VERIFY DOCKER_HOST DOCKER_CERT_PATH
export DOCKER_CONTEXT="${DOCKER_CONTEXT:-colima-${COLIMA_PROFILE:-tinyolly}}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; cd "$ROOT"
STACK=0; KIND=0
for a in "$@"; do case $a in --stack) STACK=1;; --kind) KIND=1;; *) echo "unknown: $a"; exit 2;; esac; done
FAILED=(); PY="${PYTHON:-$(command -v python3.13 || command -v python3.12 || command -v python3.14 || command -v python3)}"   # the apps pin Python 3.13 locks
run() { local name=$1; shift; echo; echo "━━ $name"; if "$@"; then echo "   ✓ $name"; else echo "   ✗ $name"; FAILED+=("$name"); fi; }
pytest_in() { # dir: ensure a venv with the app's deps exists, then pytest
  local dir=$1 venv="$ROOT/.venv-tests/$(basename "$1")"; shift
  [ -x "$venv/bin/python" ] || { "$PY" -m venv "$venv" || return 1; }
  ( cd "$dir" && "$venv/bin/pip" install -q "$@" && "$venv/bin/python" -m pytest tests -q )
}
run "tinyolly-common (pytest)"  pytest_in docker/apps/tinyolly-common -r "$ROOT/docker/apps/tinyolly-common/requirements-test.txt" "$ROOT/docker/apps/tinyolly-common"
run "tinyolly-ui (pytest)"      pytest_in docker/apps/tinyolly-ui -r "$ROOT/docker/apps/tinyolly-ui/requirements.txt" pytest pytest-asyncio httpx "$ROOT/docker/apps/tinyolly-common"
run "otlp-receiver (pytest)"    pytest_in docker/apps/tinyolly-otlp-receiver -r "$ROOT/docker/apps/tinyolly-otlp-receiver/requirements.txt" pytest pytest-asyncio httpx "$ROOT/docker/apps/tinyolly-common"
run "tinyolly-mcp (pytest)"     docker/apps/tinyolly-mcp/run-tests.sh
run "tinyolly-sre (pytest)"     pytest_in docker/apps/tinyolly-sre -r "$ROOT/docker/apps/tinyolly-sre/requirements-test.txt"
run "scripts (seed_mesh, agent_eval)" "$ROOT/.venv-tests/tinyolly-common/bin/python" -m pytest scripts -q
run "status.sh and teardown.sh syntax" bash -c "bash -n scripts/status.sh && bash -n scripts/teardown.sh"
run "teardown.sh stays a dry run without a terminal" bash -c "scripts/teardown.sh --level vms </dev/null | grep -qE 'dry run|Nothing to tear down'"
run "doc images (clickable, small previews)" python3 scripts/make-doc-images.py --check
run "frontend JS (node --test)" bash -c 'node --test docker/apps/tinyolly-ui/tests-js/*.test.mjs'
run "ruff (lint)"               bash -c 'R="$0/.venv-tests/ruff"; [ -x "$R/bin/ruff" ] || { "$1" -m venv "$R" && "$R/bin/pip" install -q ruff==0.17.4; } && "$R/bin/ruff" check docker/apps/' "$ROOT" "$PY"
run "embedded OpAMP default config is current" cmp docker/otelcol-configs/config.yaml docker/apps/tinyolly-opamp-server/default-config.yaml
run "opamp-server (Go)"         scripts/test-go.sh
run "collector configs"         scripts/test-collector-configs.sh
run "kubectl-context guard"     scripts/test-kubectx-guard.sh
run "no stale script references" bash -c '! grep -rnE "k8s/0[0-9]-[a-z+-]+\.sh|build/dockerhub/0[0-9]-[a-z-]+\.sh" --include="*.md" --include="*.sh" --include="*.py" --include="*.yaml" --exclude-dir=release-notes --exclude-dir=site --exclude-dir=.venv-tests --exclude-dir=.git . | grep -vE "k8s/0[1-6]-(deploy-tinyolly|deploy-sre|redeploy|rebuild-ui|rebuild-mcp|cleanup)\.sh|build/dockerhub/0[1-3]-(login|build|push)\.sh"'
[ $STACK = 1 ] && run "e2e (running stack)" "$PY" scripts/e2e.py
[ $KIND = 1 ]  && run "kind smoke"          scripts/test-kind.sh
echo; if [ ${#FAILED[@]} -eq 0 ]; then echo "ALL PASSED"; else echo "FAILED: ${FAILED[*]}"; exit 1; fi
