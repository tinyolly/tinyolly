#!/usr/bin/env bash
# Reset the demo between runs: demo flags off, restart the AI SRE Agent (its memory is lost on restart), reopen the console.
#   ./scripts/reset-sre.sh
#   SETTLE_SECONDS (120) wait for old errors to age out, only if a flag was still on
#   LEARN_SECONDS (180)  wait while the new agent learns what normal looks like
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/lib" && pwd)/kubectx.sh" && require_kind_context || { return 1 2>/dev/null || exit 1; }
set -euo pipefail

echo "Turning all demo flags off..."
# Runs inside the agent pod, which can reach flagd-ui; works with or without --demo.
changed=$(kubectl exec deploy/tinyolly-sre -- python -c \
  'from sre.demo import FlagdUiFlags; print(" ".join(FlagdUiFlags().reset()))')
if [ -n "$changed" ]; then
  echo "Was on: $changed. Waiting ${SETTLE_SECONDS:-120}s for old errors to age out..."
  sleep "${SETTLE_SECONDS:-120}"
fi

pkill -f "port-forward deploy/tinyolly-sre" || true
kubectl rollout restart deploy/tinyolly-sre
kubectl rollout status deploy/tinyolly-sre --timeout=300s
nohup kubectl port-forward deploy/tinyolly-sre 7173:8080 >/tmp/pf-sre.log 2>&1 &

echo "Agent restarted. Learning normal for ${LEARN_SECONDS:-180}s..."
sleep "${LEARN_SECONDS:-180}"
echo "Ready: reload http://localhost:7173, then break something."
